"""Kinex model endpoints matching kinex-eval's -m/-e interface."""

import os
import re
from dataclasses import dataclass, field
from urllib.parse import urlsplit

AGENT = "kinex_eval.agent_adapters.kinex.adapter:KinexAgent"
# Endpoint recipes for Kinex's native providers; -e selects the transport and credentials.
ENDPOINTS = ("openai/api", "openai/codex", "anthropic/api", "kimi/api", "kimi/api-cn")
# The hosts an endpoint's requests go to unless an API base URL replaces them: a closed-book run's whole egress.
# openai/codex also refreshes its login.
HOSTS = {"openai/api": ("api.openai.com",), "openai/codex": ("chatgpt.com", "auth.openai.com"),
         "anthropic/api": ("api.anthropic.com",), "kimi/api": ("api.moonshot.ai",), "kimi/api-cn": ("api.moonshot.cn",)}


@dataclass
class Resolved:
    model: str
    endpoint: str | None = None
    env: dict[str, str] = field(default_factory=dict)
    kwargs: dict[str, object] = field(default_factory=dict)
    unsets: list[str] = field(default_factory=list)
    base_url: str | None = None


def validate_url(value):
    try:
        url = urlsplit(value)
        if (url.scheme in {"http", "https"} and url.hostname
                and (url.port is None or url.port > 0) and url.username is None
                and url.password is None and not url.query and not url.fragment
                and not any(c.isspace() for c in value)):
            return value
    except ValueError:
        pass
    raise ValueError("API base URL must be http(s), without credentials, query, or fragment")


def egress_hosts(resolved):
    """The host[:port] entries a closed-book run of this resolution tunnels to: its API base URL's, else its
    endpoint's own."""
    if resolved.base_url:
        url = urlsplit(resolved.base_url)
        if url.scheme != "https":
            raise ValueError("A closed-book run reaches its model over HTTPS; the API base URL is not")
        return [url.hostname + (f":{url.port}" if url.port else "")]
    if resolved.endpoint not in HOSTS:
        raise ValueError("A closed-book run needs an endpoint whose hosts kinex-eval knows: " + ", ".join(HOSTS))
    return list(HOSTS[resolved.endpoint])


def kinex_key(provider):
    """The environment variable that holds a Pi provider's API key."""
    return {"moonshotai": "MOONSHOT_API_KEY", "moonshotai-cn": "MOONSHOT_API_KEY"}.get(
        provider, provider.upper().replace("-", "_") + "_API_KEY")


def resolve(model, endpoint=None, *, environ=None):
    env = os.environ if environ is None else environ
    if not model:
        raise ValueError("-m/--model is required")
    if endpoint is None:
        endpoint = {"openai": "openai/api", "anthropic": "anthropic/api",
                    "moonshotai": "kimi/api", "moonshotai-cn": "kimi/api-cn",
                    "openai-codex": "openai/codex",
                    "kimi": "kimi/api"}.get(model.split("/", 1)[0])
    result = Resolved(model, endpoint)
    if endpoint is None:
        # Any other provider is Pi's to run: Kinex takes provider/model as it is, with the provider's key,
        # <PROVIDER>_API_KEY as Pi names it.
        if not re.fullmatch(r"[a-z0-9][a-z0-9-]*/[^\s]+", model):
            raise ValueError("Kinex requires a provider/model that Pi knows")
        key = kinex_key(model.split("/", 1)[0])
        if not env.get(key):
            raise ValueError(f"Set {key}")
        result.env[key] = "${" + key + "}"
        return result
    if endpoint not in ENDPOINTS:
        raise ValueError(f"Unsupported endpoint {endpoint!r}; choices: " + ", ".join(ENDPOINTS))

    def credential(target, *names):
        source = next((key for key in names if env.get(key)), None)
        if source is None:
            raise ValueError("Set one of: " + ", ".join(names))
        result.env[target] = "${" + source + "}"
        return source

    def base(target, *names):
        value = next((env[key] for key in names if env.get(key)), None)
        if value:
            result.env[target] = result.base_url = validate_url(value)
        return value

    bare_allowed = ((endpoint == "openai/api" and (env.get("OPENAI_BASE_URL") or env.get("OPENAI_API_BASE")))
                    or (endpoint == "anthropic/api" and env.get("ANTHROPIC_BASE_URL")))
    if not re.fullmatch(r"[^/\s]+/[^\s]+", model) and not (
        bare_allowed and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.:-]*", model)
    ):
        raise ValueError("Use provider/model, or a served-model alias with a custom API base URL")

    # Kinex's native providers; endpoint selection also chooses the transport.
    provider = {"openai/api": "openai", "openai/codex": "openai-codex", "anthropic/api": "anthropic",
                "kimi/api": "moonshotai", "kimi/api-cn": "moonshotai-cn"}[endpoint]
    result.model = provider + "/" + model.split("/", 1)[-1]
    if endpoint == "openai/codex":
        result.kwargs["subscription"] = True
        for variable in ("KINEX_AUTH_JSON_PATH", "KINEX_DATA_DIR", "XDG_DATA_HOME"):
            if env.get(variable):
                result.env[variable] = env[variable]
        result.unsets = ["OPENAI_API_KEY", "OPENAI_BASE_URL", "OPENAI_API_BASE"]
        return result
    key = {"openai": "OPENAI_API_KEY", "anthropic": "ANTHROPIC_API_KEY",
           "moonshotai": "MOONSHOT_API_KEY", "moonshotai-cn": "MOONSHOT_API_KEY"}[provider]
    keys = ("MOONSHOT_CN_API_KEY", key) if provider == "moonshotai-cn" else (key,)
    credential(key, *keys)
    if provider == "openai":
        base("OPENAI_BASE_URL", "OPENAI_BASE_URL", "OPENAI_API_BASE")
    elif provider == "anthropic":
        base("ANTHROPIC_BASE_URL", "ANTHROPIC_BASE_URL")
    else:
        variable = "MOONSHOT_CN_BASE_URL" if provider == "moonshotai-cn" else "MOONSHOT_BASE_URL"
        base(variable, variable)
    return result
