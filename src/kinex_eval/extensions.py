"""Optional runtime extensions: an installed adapter adds model devices and images to a family's
episodes; the native protocol, seeds, step limits and grading stay kinex-sim's.

An adapter is a class constructed with the manifest's options. Hooks used here:

- ``prepare_images(directory, *, deployment, agent_image, wheel, kinex, tag, labels)``: build images
  that add the frozen extension wheel and return ``deployment`` and ``agent_image`` replacements;
- ``configure_task(compose)``: adjust the generated Compose services (e.g. GPU, read-only mounts);
- ``configure_public(public, *, domain_id)``: export device profiles into an episode's public
  workspace after kinex-sim's setup and before the episode's DDS permissions are signed.
"""

import importlib
import re


def load(spec):
    if spec is None:
        return None
    if (not isinstance(spec, dict) or set(spec) != {"adapter", "options"}
            or not isinstance(spec["options"], dict)
            or not isinstance(spec["adapter"], str)
            or not re.fullmatch(r"[a-zA-Z_]\w*(?:\.[a-zA-Z_]\w*)*:[a-zA-Z_]\w*", spec["adapter"])):
        raise ValueError("An extension requires an installed module:Class adapter and options")
    module, name = spec["adapter"].split(":")
    return getattr(importlib.import_module(module), name)(spec["options"])
