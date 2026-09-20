"""Stage the LIBERO multi-subtask campaign as Dataset and compact Static Space."""

import argparse
import copy
import csv
import hashlib
import importlib.util
import io
import json
import re
import shutil
import tarfile
from pathlib import Path

import media

BENCH = Path(__file__).resolve().parents[3]
HELPER = BENCH / ".agents/skills/publish-rlebench-eval/scripts/hf_publication.py"
spec = importlib.util.spec_from_file_location("hf_publication", HELPER)
hf = importlib.util.module_from_spec(spec)
spec.loader.exec_module(hf)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("campaign", type=Path)
    parser.add_argument("destination", type=Path)
    parser.add_argument("--repo", required=True)
    args = parser.parse_args()
    root = args.campaign.resolve()
    destination = args.destination.resolve()
    destination.mkdir(parents=True, exist_ok=True)
    dataset, space = destination / "dataset", destination / "space"
    dataset.mkdir(exist_ok=False)
    space.mkdir(exist_ok=False)
    hub = "https://huggingface.co/datasets/" + args.repo
    space_url = "https://huggingface.co/spaces/" + args.repo
    resolve = hub + "/resolve/main/"
    changes = []

    def sanitize(blob):
        try:
            text = blob.decode("utf-8")
        except UnicodeDecodeError:
            return blob
        text = text.replace(str(root), "/evaluation")
        text = re.sub(r"/net/csefiles/[^/\s\"']+/[^/\s\"']+", "/shared", text)
        text = re.sub(r"/nethome/[^/\s\"']+", "/home/evaluator", text)
        text = re.sub(r"[A-Za-z0-9._%+-]+@(?:gmail\.com|gatech\.edu)", "[REDACTED_ACCOUNT]", text)
        return text.encode("utf-8")

    def public_copy(source, target):
        if source.is_symlink():
            raise ValueError(f"Source symlink: {source.name}")
        target.parent.mkdir(parents=True, exist_ok=True)
        before = source.read_bytes()
        if source.name.endswith(".tar.gz"):
            with tarfile.open(source) as src, tarfile.open(target, "w:gz") as dst:
                for original in src:
                    if original.name.startswith("/") or ".." in Path(original.name).parts or not (original.isfile() or original.isdir()):
                        raise ValueError("Unsafe archive member")
                    member = copy.copy(original)
                    member.uid = member.gid = 0
                    member.uname = member.gname = ""
                    if member.isfile():
                        payload = sanitize(src.extractfile(original).read())
                        hf.check_bytes(member.name, payload)
                        member.size = len(payload)
                        dst.addfile(member, io.BytesIO(payload))
                    else:
                        dst.addfile(member)
        else:
            target.write_bytes(sanitize(before))
        if hashlib.sha256(before).hexdigest() != hf.digest(target):
            changes.append({"path": target.relative_to(dataset).as_posix(),
                            "source_sha256": hashlib.sha256(before).hexdigest(),
                            "published_sha256": hf.digest(target), "kind": "path-redaction-or-archive-neutralization"})

    for source in sorted((root / "web").rglob("*")):
        if source.is_file() and source.name not in {"manifest.json", "status.json"}:
            public_copy(source, dataset / source.relative_to(root / "web"))
    data = media.read(dataset / "data.json")
    assert data["complete"] and len(data["episodes"]) == 18
    interrupted = [r for r in data["episodes"] if r["execution"]["status"] == "interrupted"]
    assert len(interrupted) == 1 and interrupted[0]["execution"]["reason"] == "usage_limit_reached"
    data["publication"] = {"dataset": hub, "space": space_url,
        "harness_display_names": {"kinex": "Kinex(v0.4.0)", "codex": "Codex"}}
    analyses, episode_index, image_checks = [], [], []
    for row in data["episodes"]:
        prefix = Path("episodes") / f"t{row['task_id']:02d}" / row["harness"] / row["episode"]
        folder = dataset / prefix
        native = root / "review" / row["id"]
        row.update(directory=prefix.as_posix(), display_name="Kinex(v0.4.0)" if row["harness"] == "kinex" else "Codex",
                   harness_version="0.4.0" if row["harness"] == "kinex" else "0.155.0")
        # Keep owner observations, native journal and XML; omit binary state/model and raw video.
        evidence = native / "owner/episode/evidence"
        for subdir in ["captures", "journal"]:
            for p in sorted((evidence / subdir).rglob("*")):
                if p.is_file() and p.suffix in {".png", ".pgm", ".json", ".jsonl"}:
                    public_copy(p, folder / "owner/evidence" / subdir / p.relative_to(evidence / subdir))
        for name in ["model.xml", "video-frames.json"]:
            public_copy(evidence / "recording" / name, folder / "owner/evidence/recording" / name)
        calls = []
        if row["harness"] == "kinex":
            trace = media.read(folder / "agent/trace.json")
            attachments = []
            for message in trace["messages"]:
                for part in message.get("parts", []):
                    if part.get("type") == "tool":
                        calls.append({"message_id": message["id"], **{k: part[k] for k in
                            ("id", "callID", "name", "input", "status", "isError") if k in part}})
                    attachments.extend(a["path"] for a in part.get("attachments", []) if a.get("mime", "").startswith("image/"))
            captured = media.read(folder / "interaction-assets/index.json", {"files": {}})["files"].values()
            missing = sorted(set(attachments) - {a["source"] for a in captured})
            image_checks.append({"id": row["id"], "referenced_images": len(attachments), "missing": missing})
            if missing:
                raise ValueError(f"Missing referenced images in {row['id']}: {len(missing)}")
        else:
            for p in sorted((folder / "agent/sessions").rglob("*.jsonl")):
                for number, line in enumerate(p.read_text().splitlines(), 1):
                    event = json.loads(line)
                    payload = event.get("payload", {})
                    if event.get("type") == "response_item" and payload.get("type") in {"function_call", "custom_tool_call"}:
                        calls.append({"session": p.relative_to(folder).as_posix(), "line": number, **payload})
        hf.write(folder / "tool-activity.json", {"schema": "rlebench/tool-activity/1", "calls": calls,
                 "scope": "Call-input index; full inputs, outputs and order are retained in native sessions."})
        analysis = {"id": row["id"], "task_id": row["task_id"], "harness": row["harness"], "seed": row["seed"],
                    "native_verdict": row["verdict"], "execution": row["execution"],
                    "interpretation": "Quota-interrupted execution; finalized native state is unsuccessful. Do not classify as normal agent completion."
                    if row["execution"]["status"] == "interrupted" else "Execution finished; success is determined only by the native predicate.",
                    "causal_failure_analysis": "Not performed; videos and agent narrative alone do not establish physical root cause."}
        hf.write(folder / "analysis.json", analysis)
        hf.write(folder / "execution.json", row["execution"])
        (folder / "analysis.md").write_text(f"# Task {row['task_id']} / {row['display_name']} / seed {row['seed']}\n\n"
            f"Native success: {row['verdict']['success']}; evidence valid: {row['verdict']['valid']}; "
            f"steps: {row['verdict']['steps']}/5000; native termination: {row['verdict']['reason']}.\n\n"
            + analysis["interpretation"] + "\n\n" + analysis["causal_failure_analysis"] + "\n")
        row["links"].update(analysis=(prefix / "analysis.md").as_posix(),
            tool_activity=(prefix / "tool-activity.json").as_posix(), execution=(prefix / "execution.json").as_posix())
        assert media.read(folder / "replay.json")["passed"]
        assert media.read(folder / "camera-alignment.json")["passed"]
        assert row["verdict"]["valid"]
        outcome = "QUOTA INTERRUPTED" if row["execution"]["status"] == "interrupted" else (
            "SUCCESS" if row["verdict"]["success"] else "UNSUCCESSFUL")
        if row["harness"] == "kinex":
            print("Versioning video", row["id"], flush=True)
            source_hash = hf.digest(folder / "edited.mp4")
            row["media"] = media.edit(native / "replay", folder / "edited.mp4",
                f"LIBERO Long {row['task_id']} | Kinex(v0.4.0) | seed {row['seed']} | {outcome}\n"
                "GPT-6 Astra / low | Native 768px views | 4x simulation speed")
            hf.write(folder / "media-check.json", row["media"])
            assert media.read(folder / "edited.frames.json") == media.read(native / "edited.frames.json")
            changes.append({"path": (prefix / "edited.mp4").as_posix(), "kind": "versioned-caption-same-HD-states-and-frame-map",
                            "source_sha256": source_hash, "published_sha256": hf.digest(folder / "edited.mp4")})
        analyses.append(analysis)
        episode_index.append({"id": row["id"], "task_id": row["task_id"], "harness": row["harness"],
            "display_name": row["display_name"], "seed": row["seed"], "episode": row["episode"],
            "success": row["verdict"]["success"], "valid": row["verdict"]["valid"], "steps": row["verdict"]["steps"],
            "execution_status": row["execution"]["status"], "execution_reason": row["execution"].get("reason"),
            "directory": prefix.as_posix(), "links": row["links"]})
    hf.write(dataset / "data.json", data)
    hf.write(dataset / "episodes.json", episode_index)
    hf.write(dataset / "analysis.json", analyses)
    with (dataset / "episodes.csv").open("w") as stream:
        writer = csv.DictWriter(stream, fieldnames=[k for k in episode_index[0] if k != "links"], extrasaction="ignore")
        writer.writeheader()
        writer.writerows(episode_index)
    campaign = media.read(root / "campaign.json")
    for job in campaign["jobs"]:
        trial = next((root / "jobs" / job["name"]).glob("*/result.json"))
        public_copy(trial, dataset / "formal-reports" / f"t{job['task_id']:02d}" / job["agent"] / "result.json")
    for agent in ["kinex", "codex"]:
        public_copy(root / "configs" / f"{agent}-low.json", dataset / "provenance" / f"{agent}-low.json")
    hf.write(dataset / "provenance/source-identities/identities.json", campaign["identities"])
    shutil.copy2(dataset / "protocol.json", dataset / "campaign.json")
    (dataset / "tools").mkdir(exist_ok=True)
    shutil.copy2(HELPER, dataset / "tools/hf_publication.py")
    summary = '''# LIBERO Long: Kinex(v0.4.0) and Codex

18 recorded episodes, native task IDs 5, 6 and 9, seeds 0–2 per harness and subtask.
GPT-6 Astra / low, standard service tier, fast mode disabled. Kinex source is labeled
Kinex(v0.4.0); source identities include local changes, not merely a clean release tag.

| Native task | Kinex(v0.4.0) native success | Codex native success |
|---|---:|---:|
| 5: book in caddy | 1/3 (seed 0) | 1/3 (seed 2) |
| 6: mug and pudding | 0/3 | 0/3 |
| 9: mug in microwave | 0/3; seed 2 quota-interrupted | 2/3 (seeds 1, 2) |
| Total recorded attempts | 1/9 | 3/9 |

**17 executions finished normally; one was interrupted.** Task 9 / Kinex(v0.4.0) /
seed 2 ended with HTTP 429 `usage_limit_reached` and Kinex exit 1 after 4,736/5,000
control frames. The owner finalized and preserved a valid unsuccessful native state.
This is not normal agent completion. The all-attempt native count includes that
interrupted attempt; do not use it as an unqualified clean-completion comparison.
Seed 1 ended normally after an explicit stop at 4,752 frames. All 18 native evidence
records are valid. No evaluation was retried or continued for this publication.

The per-episode limits are 5,000 native control frames (including five initialization
frames) and eight hours, synchronous simulation at 20 Hz. No extra model-loop cap is
configured. Conversations and native worlds reset between seeds; the workspace is
retained within each subtask/harness. Tools, skills and memos are the intended learning
resources, but other workspace files are not strictly cleared. There is no automatic
previous-episode verdict injected into the next prompt. Agents can record the result
returned by their own stop call. These are sequential learning episodes, not independent
zero-shot repetitions. This joint-device protocol is not the official LIBERO OSC benchmark.

Native outcomes and process exceptions are audited separately. No state-based physical
root-cause analysis is claimed. Native evidence validity and a parent job's zero exit
code do not prove that every agent episode completed normally.

All 18 videos use native state playback, two 768×768 views in a 1536×896 frame, 4×
simulation speed, one-second initial and two-second final holds. Model waiting is
omitted; all native states remain in private HD sources. Playback verifies state
restoration and sampled camera alignment. This is not command resimulation. Kinex
video captions are versioned; timing/frame maps are unchanged. Native session content
is retained apart from documented host-path/account redactions.
'''
    for name in ["REPORT.md", "ANALYSIS.md"]:
        (dataset / name).write_text(summary)
    (dataset / "README.md").write_text("---\npretty_name: LIBERO Long Kinex(v0.4.0) and Codex Evaluation\n"
        "tags: [robotics, evaluation, libero, agent-traces]\nlanguage: [en, zh]\n---\n\n"
        f"[**Evaluation website**]({space_url}) · [Data format](DATA_FORMAT.md) · [Episode CSV](episodes.csv)\n\n"
        + summary + "\nFull lightweight outputs are under `episodes/t05/`, `episodes/t06/`, and `episodes/t09/`, "
        "then `kinex|codex/episode_01..03/`. Raw `model.mjb`, `states.f64`, unedited camera streams and duplicate "
        "evidence archives remain private.\n\nDownload with `hf download " + args.repo + " --repo-type dataset --local-dir libero-eval`. "
        "Run `python3 tools/hf_publication.py validate .` in the downloaded directory to verify public hashes and links. "
        "Serve locally with `python3 -m http.server 8000`.\n")
    (dataset / "DATA_FORMAT.md").write_text('''# Data format

The layout extends the RoboCasa publication with a native-task grouping:
`episodes/tNN/{kinex,codex}/episode_01..03/`. Episode number is seed + 1.

- `data.json`, `episodes.json`, `episodes.csv`: all task/agent/seed rows, native success,
  evidence validity, execution status and explicit evidence links.
- `formal-reports/tNN/agent/result.json`: Harbor report, including **step_results[].exception_info**.
- `agent/`: complete available native sessions, tool inputs/outputs, model/configuration evidence and logs.
- `session.txt`, `tool-activity.json`: readable history and indexed call inputs. Native sessions are authoritative.
- `verifier/`: native verdict, artifact receipt, protocol-scoped workspace archive and historical hashes.
- `workspace-diff.txt`, `resource-*.txt`: retained resource versions and changes within this task/agent sequence.
- `owner/evidence/`: terminal native state metadata, action journal, original observations, recording XML,
  commands and state timeline. Omitted state/model binaries are required for independent native rerendering.
- `interaction-assets/`, `images.html`: captured agent images and source-path mapping. Presence does not
  prove that an agent used a particular image. Known Kinex trace attachments are checked against this index.
- `edited.mp4`, `edited.frames.json`, `replay.json`, `camera-alignment.json`: edited video, frame mapping,
  private-state playback verification and sampled original/HD camera alignment.
- `analysis.json`, `execution.json`: native outcome versus process interruption; no fabricated cause analysis.

The compact Space keeps edited videos, readable sessions, interaction images and resource previews.
Full native sessions, workspace archives and owner evidence links lead to the Dataset. The Dataset
also has a locally browsable index. Display labels use Kinex(v0.4.0); machine IDs remain `kinex`.

`publication-manifest.json` hashes the actual published bytes. Nested historical receipts refer to
original bytes and may include omitted files. Path/account redactions and archive ownership
neutralization are listed in `publication-transformations.json`. Encrypted native reasoning fields
remain verbatim and are not presented as readable reasoning. Full local recordings are unchanged.
''')
    (dataset / "THIRD_PARTY_NOTICES.md").write_text('''# Third-party notices

These are evaluation artifacts from LIBERO (https://github.com/Lifelong-Robot-Learning/LIBERO),
robosuite (https://github.com/ARISE-Initiative/robosuite), MuJoCo, and the RoboEnv/RLE-Bench
integration. Rendered scenes, original observations and model XML may contain third-party asset
representations. Upstream code and asset licenses continue to apply; no blanket license for all
simulator assets or generated traces is asserted here. Native assets and simulator datasets are
not redistributed wholesale. See the pinned source identities and upstream license notices.
''')
    (dataset / ".gitattributes").write_text("*.mp4 filter=lfs diff=lfs merge=lfs -text\n*.png filter=lfs diff=lfs merge=lfs -text\n*.pgm filter=lfs diff=lfs merge=lfs -text\n*.gz filter=lfs diff=lfs merge=lfs -text\n")
    hf.write(dataset / "acceptance.json", {"passed": True, "native_evidence_valid": 18, "normal_executions": 17,
        "interrupted_executions": 1, "videos": 18, "kinex_image_references": image_checks,
        "scope": "Completed native receipts and recorded replay/media checks; browser and remote integrity checked separately."})
    hf.write(dataset / "publication-transformations.json", {"source_evidence_unchanged": True, "changes": changes,
        "excluded": sorted(hf.FORBIDDEN | {"raw camera videos", "HD source replays"}),
        "policy": "Retain native event sequences and tool I/O. Redact host paths/account emails, neutralize archive owners, version presentation captions."})
    page = (dataset / "index.html").read_text()
    page = page.replace("session:'完整 session'", "analysis:'结果说明',tool_activity:'工具调用索引',execution:'执行状态',session:'完整 session'")
    page = page.replace("<footer>", f'<footer><a href="{hub}">完整 Dataset</a> · <a href="DATA_FORMAT.md">数据格式</a> · ')
    (dataset / "index.html").write_text(page)
    for name in ["index.html", "DATA_FORMAT.md", "THIRD_PARTY_NOTICES.md", "REPORT.md", "ANALYSIS.md", "acceptance.json",
                 "campaign.json", "protocol.json", "episodes.csv", "episodes.json", "publication-transformations.json", ".gitattributes"]:
        shutil.copy2(dataset / name, space / name)
    space_data = copy.deepcopy(data)
    keep = {"video", "session", "diff", "analysis", "tool_activity", "execution", "images"}
    for row in space_data["episodes"]:
        for key, value in list(row["links"].items()):
            if key in keep:
                target = space / value
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(dataset / value, target)
            else:
                row["links"][key] = [resolve + p for p in value] if isinstance(value, list) else resolve + value
        for resource in row["resources"]:
            target = space / resource["file"]
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(dataset / resource["file"], target)
        assets = Path(row["directory"]) / "interaction-assets"
        if (dataset / assets).exists():
            shutil.copytree(dataset / assets, space / assets)
    hf.write(space / "data.json", space_data)
    (space / "README.md").write_text("---\ntitle: LIBERO Long · Kinex(v0.4.0) vs Codex\nemoji: 🦾\n"
        "colorFrom: blue\ncolorTo: green\nsdk: static\napp_file: index.html\npinned: false\n"
        "tags: [robotics, evaluation, libero]\n---\n\n"
        f"[**Complete lightweight evidence dataset**]({hub})\n\n" + summary)
    for folder in [dataset, space]:
        hf.manifest(folder)
        print(folder.name, json.dumps(hf.validate(folder)), flush=True)
    hf.write(destination / "staging.json", {"repo": args.repo, "dataset": str(dataset), "space": str(space), "passed": True})


if __name__ == "__main__":
    main()
