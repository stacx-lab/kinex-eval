"""The request policy every model-backed benchmark adapter must implement."""

import copy
import importlib
import tomllib
from pathlib import Path

MAX_REQUEST_RETRIES = 50
USAGE_ACCOUNTING = "reported-responses"


def request_policy():
    return {"max_request_retries": MAX_REQUEST_RETRIES,
            "usage_accounting": USAGE_ACCOUNTING}


def configure(agent, options, *, base_url=None):
    """Configure native retries, never an outer loop that repeats robot actions.

    Custom adapters implement the same hook as Kinex. Unverified Harbor agents
    cannot silently start with different limits; adding an agent requires a
    native implementation and an offline recovery/exhaustion check.
    """
    options = copy.deepcopy(options)
    if agent == "oracle":
        return options
    if agent == "codex":
        native = options.get("config", {})
        if isinstance(native, (str, Path)):
            native = tomllib.loads(Path(native).read_text())
        if not isinstance(native, dict):
            raise ValueError("Codex config must be an object or TOML path")
        options["config"] = native
        provider = native.get("model_provider", "openai")
        providers = native.setdefault("model_providers", {})
        if not isinstance(providers, dict):
            raise ValueError("Codex model_providers must be an object")
        if provider == "openai":
            # Current Codex reserves built-in provider IDs. This is the native
            # OpenAI Responses transport with benchmark retry settings, not a
            # replacement harness or a proxy.
            provider = "kinex-eval-openai"
            native["model_provider"] = provider
            providers.setdefault(provider, {"name": "OpenAI", "wire_api": "responses",
                                             "requires_openai_auth": True})
        selected = providers.setdefault(provider, {})
        if not isinstance(selected, dict):
            raise ValueError("Codex provider configuration must be an object")
        if provider == "kinex-eval-openai" and (url := base_url or native.get("openai_base_url")):
            selected["base_url"] = url
        # One native stream-recovery loop owns the budget. HTTP retries must
        # not multiply it. SSE also avoids a second WebSocket fallback budget.
        selected.update(request_max_retries=0, stream_max_retries=MAX_REQUEST_RETRIES,
                        supports_websockets=False)
        return options
    if ":" in agent and not agent.startswith("acp:"):
        module, name = agent.rsplit(":", 1)
        adapter = getattr(importlib.import_module(module), name)
        hook = getattr(adapter, "configure_request_policy", None)
        if hook is not None:
            configured = hook(options, request_policy())
            if not isinstance(configured, dict):
                raise ValueError("configure_request_policy must return agent kwargs")
            return configured
    raise ValueError(
        f"{agent} has no verified native request-policy adapter: require 50 same-session "
        "retries and reported-responses usage. Implement configure_request_policy "
        "on a module:Class adapter before running this agent; whole-task retries "
        "are not a substitute."
    )
