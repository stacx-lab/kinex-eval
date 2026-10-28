"""Explicit optional runtime integrations; native protocols stay provider-owned."""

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
