"""DDS permissions for public devices; owner parameters and spectators stay private.

ROS 2 maps topics to rt/ and service request/reply topics to rq/ and rr/.
See https://design.ros2.org/articles/ros2_dds_security.html.
"""

import shutil
import subprocess
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from pathlib import Path

DOMAIN = 83  # Each Harbor task has its own isolated Compose network and CA.


def environment(keystore, enclave):
    return {"ROS_DOMAIN_ID": str(DOMAIN), "RMW_IMPLEMENTATION": "rmw_cyclonedds_cpp",
            "ROS_SECURITY_ENABLE": "true", "ROS_SECURITY_STRATEGY": "Enforce",
            "ROS_SECURITY_KEYSTORE": str(keystore), "ROS_SECURITY_ENCLAVE_OVERRIDE": enclave}


def device_permissions(profiles):
    publish = {"ros_discovery_info", "rt/tf", "rt/tf_static", "rt/rosout", "rt/parameter_events"}
    # Kinex subscribes to the domain clock whenever a world device is loaded.
    subscribe = {"ros_discovery_info", "rt/tf", "rt/tf_static", "rt/clock"}
    # Kinex's owned frame and communication nodes may expose their own services.
    for names in (publish, subscribe):
        names.update({"rq/kinex/*", "rr/kinex/*", "rq/kinex_*", "rr/kinex_*"})
    for profile in profiles:
        for name, operation in profile["operations"].items():
            if name == "reset":
                continue
            endpoint = operation["endpoint"].lstrip("/")
            if operation["transport"] == "service":
                publish.add(f"rq/{endpoint}Request")
                subscribe.add(f"rr/{endpoint}Reply")
            elif operation["transport"] == "action":
                action = f"{endpoint}/_action"
                for service in ("send_goal", "get_result", "cancel_goal"):
                    publish.add(f"rq/{action}/{service}Request")
                    subscribe.add(f"rr/{action}/{service}Reply")
                subscribe.update({f"rt/{action}/feedback", f"rt/{action}/status"})
            else:
                target = subscribe if operation["direction"] == "output" else publish
                target.add(f"rt/{endpoint}")
    return publish, subscribe


def permissions(subject, publish, subscribe):
    root = ET.Element("dds")
    grant = ET.SubElement(ET.SubElement(root, "permissions"), "grant", name=subject)
    ET.SubElement(grant, "subject_name").text = f"CN={subject}"
    now = datetime.now(timezone.utc)
    validity = ET.SubElement(grant, "validity")
    for name, value in (("not_before", now - timedelta(days=1)),
                        ("not_after", now + timedelta(days=30))):
        ET.SubElement(validity, name).text = value.strftime("%Y-%m-%dT%H:%M:%S")
    rule = ET.SubElement(grant, "allow_rule")
    ET.SubElement(ET.SubElement(rule, "domains"), "id").text = str(DOMAIN)
    for action, names in (("publish", publish), ("subscribe", subscribe)):
        node = ET.SubElement(rule, action)
        topics = ET.SubElement(node, "topics")
        for name in sorted(names):
            ET.SubElement(topics, "topic").text = name
        ET.SubElement(ET.SubElement(node, "partitions"), "partition").text = "*"
    ET.SubElement(grant, "default").text = "DENY"
    return ET.tostring(root, encoding="unicode")


def create(private, public, profiles):
    private, public = Path(private), Path(public)
    private.mkdir(parents=True, mode=0o700)

    def openssl(*args):
        subprocess.run(["openssl", *map(str, args)], cwd=private, check=True,
                       stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)

    openssl("req", "-x509", "-newkey", "ec", "-pkeyopt", "ec_paramgen_curve:prime256v1",
            "-nodes", "-keyout", "ca.key", "-out", "ca.pem", "-days", "30", "-sha256",
            "-subj", "/CN=kinex-eval", "-addext", "basicConstraints=critical,CA:TRUE",
            "-addext", "keyUsage=critical,keyCertSign,cRLSign,digitalSignature")
    governance = f'''<dds><domain_access_rules><domain_rule><domains><id>{DOMAIN}</id></domains>
<allow_unauthenticated_participants>false</allow_unauthenticated_participants>
<enable_join_access_control>true</enable_join_access_control>
<discovery_protection_kind>ENCRYPT</discovery_protection_kind>
<liveliness_protection_kind>ENCRYPT</liveliness_protection_kind>
<rtps_protection_kind>SIGN</rtps_protection_kind><topic_access_rules><topic_rule>
<topic_expression>*</topic_expression><enable_discovery_protection>true</enable_discovery_protection>
<enable_liveliness_protection>true</enable_liveliness_protection>
<enable_read_access_control>true</enable_read_access_control>
<enable_write_access_control>true</enable_write_access_control>
<metadata_protection_kind>ENCRYPT</metadata_protection_kind>
<data_protection_kind>ENCRYPT</data_protection_kind>
</topic_rule></topic_access_rules></domain_rule></domain_access_rules></dds>'''
    (private / "governance.xml").write_text(governance)
    (private / "leaf.cnf").write_text(
        "basicConstraints=critical,CA:FALSE\nkeyUsage=critical,digitalSignature,keyAgreement\n")
    for subject, rules in (("owner", ({"*"}, {"*"})), ("agent", device_permissions(profiles))):
        enclave = private / "enclaves" / subject
        enclave.mkdir(parents=True)
        openssl("req", "-new", "-newkey", "ec", "-pkeyopt", "ec_paramgen_curve:prime256v1",
                "-nodes", "-keyout", enclave / "key.pem", "-out", enclave / "request.csr",
                "-subj", f"/CN={subject}")
        openssl("x509", "-req", "-in", enclave / "request.csr", "-CA", "ca.pem",
                "-CAkey", "ca.key", "-CAcreateserial", "-days", "30", "-sha256",
                "-extfile", "leaf.cnf", "-out", enclave / "cert.pem")
        (enclave / "permissions.xml").write_text(permissions(subject, *rules))
        for source, target in ((private / "governance.xml", enclave / "governance.p7s"),
                               (enclave / "permissions.xml", enclave / "permissions.p7s")):
            openssl("smime", "-sign", "-text", "-in", source, "-out", target,
                    "-signer", "ca.pem", "-inkey", "ca.key", "-md", "sha256")
        for name in ("identity_ca.cert.pem", "permissions_ca.cert.pem"):
            shutil.copy2(private / "ca.pem", enclave / name)
    if public.exists():
        shutil.rmtree(public)
    exported = public / "enclaves/agent"
    exported.mkdir(parents=True)
    for name in ("key.pem", "cert.pem", "identity_ca.cert.pem", "permissions_ca.cert.pem",
                 "governance.p7s", "permissions.p7s"):
        shutil.copy2(private / "enclaves/agent" / name, exported / name)
        (exported / name).chmod(0o644)
    return environment(private, "/owner")
