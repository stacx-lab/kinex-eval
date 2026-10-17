"""Agent aliases and endpoint recipes matching RLE-Bench's -a/-m/-e interface."""

import os
import re
from dataclasses import dataclass, field
from urllib.parse import urlsplit

from .agent_adapters import vertex

ALIASES = {"cc": "claude-code", "codex-cli": "codex", "agy": "antigravity-cli",
           "grok": "grok-build"}
DEFAULTS = {"claude-code": "anthropic/api", "codex": "openai/api",
            "antigravity-cli": "gemini/api", "grok-build": "xai/api"}
COMPAT = {
    "zai/api": ("https://api.z.ai/api/anthropic", ("ZAI_API_KEY", "GLM_API_KEY"), "ANTHROPIC_AUTH_TOKEN"),
    "zai/api-cn": ("https://open.bigmodel.cn/api/anthropic", ("ZAI_API_KEY", "GLM_API_KEY"), "ANTHROPIC_AUTH_TOKEN"),
    "kimi/kimi-code": ("https://api.kimi.com/coding/", ("KIMI_API_KEY",), "ANTHROPIC_API_KEY"),
    "kimi/api": ("https://api.moonshot.ai/anthropic", ("MOONSHOT_API_KEY",), "ANTHROPIC_AUTH_TOKEN"),
    "kimi/api-cn": ("https://api.moonshot.cn/anthropic", ("MOONSHOT_API_KEY",), "ANTHROPIC_AUTH_TOKEN"),
    "deepseek/api": ("https://api.deepseek.com/anthropic", ("DEEPSEEK_API_KEY",), "ANTHROPIC_AUTH_TOKEN"),
}
ENDPOINTS = {
    "claude-code": ("anthropic/api", "anthropic/claude-code", "google/vertex", *COMPAT),
    "codex": ("openai/api", "openai/codex"),
    "antigravity-cli": ("gemini/api", "google/vertex"),
    "grok-build": ("xai/api", "xai/grok-build"),
    "kinex": ("openai/api", "openai/codex", "anthropic/api", "google/vertex", "kimi/api",
              "kimi/api-cn"),
}
CLAUDE_AUTH = ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "CLAUDE_FORCE_OAUTH",
               "CLAUDE_CODE_OAUTH_TOKEN", "CLAUDE_CODE_USE_BEDROCK", "AWS_BEARER_TOKEN_BEDROCK")
VERTEX_MODEL = re.compile(r"anthropic/[A-Za-z0-9][A-Za-z0-9_.@-]*(\[1m\])?")
VERTEX_GEMINI_MODEL = re.compile(r"google/gemini-[A-Za-z0-9][A-Za-z0-9_.-]*")


@dataclass
class Resolved:
    agent: str
    model: str | None
    endpoint: str | None = None
    env: dict[str, str] = field(default_factory=dict)
    host_env: dict[str, str] = field(default_factory=dict)
    kwargs: dict[str, object] = field(default_factory=dict)
    unsets: list[str] = field(default_factory=list)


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


def resolve(agent, model=None, endpoint=None, *, environ=None):
    env = os.environ if environ is None else environ
    agent = ALIASES.get(agent, agent)
    if agent == "oracle":
        if endpoint:
            raise ValueError("oracle takes no -e endpoint")
        return Resolved(agent, model)
    if not model:
        raise ValueError(f"-m/--model is required for {agent}")
    if agent == "kinex" and endpoint is None:
        endpoint = {"openai": "openai/api", "anthropic": "anthropic/api",
                    "moonshotai": "kimi/api", "moonshotai-cn": "kimi/api-cn",
                    "openai-codex": "openai/codex",
                    "kimi": "kimi/api"}.get(model.split("/", 1)[0])
    endpoint = endpoint or DEFAULTS.get(agent)
    result = Resolved(agent, model, endpoint)
    if endpoint is None:
        if agent == "kinex":
            raise ValueError("Kinex requires an openai, openai-codex, anthropic, moonshotai, or moonshotai-cn model")
        return result  # Other Harbor names and module:Class adapters pass through.
    if endpoint not in ENDPOINTS.get(agent, ()):
        raise ValueError(f"Unsupported endpoint {endpoint!r} for {agent}; choices: "
                         + ", ".join(ENDPOINTS.get(agent, ())))

    def credential(target, *names):
        source = next((key for key in names if env.get(key)), None)
        if source is None:
            raise ValueError("Set one of: " + ", ".join(names))
        result.env[target] = "${" + source + "}"
        return source

    def base(target, *names):
        value = next((env[key] for key in names if env.get(key)), None)
        if value:
            result.env[target] = validate_url(value)
        return value

    bare_allowed = (agent == "antigravity-cli" or
                    (endpoint == "openai/api" and (env.get("OPENAI_BASE_URL") or env.get("OPENAI_API_BASE"))) or
                    (endpoint == "anthropic/api" and env.get("ANTHROPIC_BASE_URL")))
    if not re.fullmatch(r"[^/\s]+/[^\s]+", model) and not (
        bare_allowed and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.:-]*", model)
    ):
        raise ValueError("Use provider/model, or a served-model alias with a custom API base URL")

    if agent == "claude-code":
        if endpoint == "anthropic/claude-code":
            credential("CLAUDE_CODE_OAUTH_TOKEN", "CLAUDE_CODE_OAUTH_TOKEN")
            # This controls Harbor authentication, not the container. Harbor
            # treats AUTH keys as secrets and would replace every digit 1 in
            # result/session files if the switch were in AgentConfig.env.
            result.host_env["CLAUDE_FORCE_OAUTH"] = "1"
            result.unsets = [key for key in CLAUDE_AUTH if key not in result.env] + ["ANTHROPIC_BASE_URL"]
        elif endpoint == "google/vertex":
            # Claude on Vertex AI with Application Default Credentials; `[1m]` is
            # Claude Code's own selector for the 1M-token context window.
            if not VERTEX_MODEL.fullmatch(model):
                raise ValueError("Vertex AI Claude models are anthropic/MODEL or anthropic/MODEL[1m]")
            result.agent = "rlebench2.agent_adapters.claude_code:VertexClaudeCodeAgent"
            result.kwargs["vertex"] = vertex.settings(env.get)
            result.unsets = [*CLAUDE_AUTH, "ANTHROPIC_BASE_URL"]
        elif endpoint == "anthropic/api":
            key = credential("ANTHROPIC_API_KEY", "ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN")
            base("ANTHROPIC_BASE_URL", "ANTHROPIC_BASE_URL")
            if key == "ANTHROPIC_AUTH_TOKEN":
                result.env["ANTHROPIC_AUTH_TOKEN"] = result.env.pop("ANTHROPIC_API_KEY")
            result.unsets = [key for key in CLAUDE_AUTH if key not in result.env]
        else:
            url, keys, target = COMPAT[endpoint]
            credential(target, *keys)
            result.model = model.removeprefix(endpoint.split("/", 1)[0] + "/")
            result.env.update(ANTHROPIC_BASE_URL=url, ANTHROPIC_DEFAULT_FABLE_MODEL=result.model)
            result.unsets = [key for key in CLAUDE_AUTH if key != target]
    elif agent == "codex":
        if endpoint == "openai/codex":
            if not env.get("CODEX_FORCE_AUTH_JSON"):
                raise ValueError("Set CODEX_FORCE_AUTH_JSON")
            # Harbor treats agent AUTH variables as secrets and scrubs their values
            # from every output. A boolean '1' would corrupt numbers and JSON.
            # Codex also reads host env, so keep these selectors out of extra_env.
            result.host_env["CODEX_FORCE_AUTH_JSON"] = env["CODEX_FORCE_AUTH_JSON"]
            if env.get("CODEX_AUTH_JSON_PATH"):
                result.host_env["CODEX_AUTH_JSON_PATH"] = env["CODEX_AUTH_JSON_PATH"]
            result.unsets = ["OPENAI_API_KEY", "OPENAI_BASE_URL", "OPENAI_API_BASE"]
        else:
            credential("OPENAI_API_KEY", "OPENAI_API_KEY")
            base("OPENAI_BASE_URL", "OPENAI_BASE_URL", "OPENAI_API_BASE")
            result.unsets = ["CODEX_FORCE_AUTH_JSON", "CODEX_AUTH_JSON_PATH"]
    elif agent == "antigravity-cli" and endpoint == "google/vertex":
        # agy's enterprise ADC path calls Gemini on Vertex AI; effort is part of agy's model slug.
        if not VERTEX_GEMINI_MODEL.fullmatch(model if "/" in model else "google/" + model):
            raise ValueError("Antigravity on Vertex AI takes google/gemini-MODEL")
        result.agent = "rlebench2.agent_adapters.antigravity:VertexAntigravityAgent"
        result.model = model if "/" in model else "google/" + model
        result.kwargs["vertex"] = vertex.settings(env.get)
        result.unsets = ["GEMINI_API_KEY", "GOOGLE_API_KEY", "GOOGLE_GEMINI_BASE_URL", "GOOGLE_GENAI_USE_VERTEXAI"]
    elif agent == "antigravity-cli":
        credential("GEMINI_API_KEY", "GEMINI_API_KEY")
        result.model = model if "/" in model else "google/" + model
        base("GOOGLE_GEMINI_BASE_URL", "GOOGLE_GEMINI_BASE_URL")
        result.unsets = ["AGY_ADC_AUTH", "AGY_AUTH_JSON_PATH", "AGY_FORCE_AUTH_JSON", "GOOGLE_API_KEY",
                         "GOOGLE_GENAI_USE_VERTEXAI", "GOOGLE_APPLICATION_CREDENTIALS"]
    elif agent == "grok-build":
        result.agent = "rlebench2.agent_adapters.grok:GrokAgent"
        if endpoint == "xai/grok-build":
            credential("GROK_AUTH_JSON_PATH" if env.get("GROK_AUTH_JSON_PATH") else "GROK_FORCE_AUTH_JSON",
                       "GROK_AUTH_JSON_PATH", "GROK_FORCE_AUTH_JSON")
            result.agent = "rlebench2.agent_adapters.grok:SubscriptionGrokAgent"
            result.unsets = ["XAI_API_KEY"]
        else:
            credential("XAI_API_KEY", "XAI_API_KEY")
    else:  # Kinex's native providers; endpoint selection also chooses the transport.
        result.agent = "rlebench2.agent_adapters.kinex.adapter:KinexAgent"
        provider = {"openai/api": "openai", "openai/codex": "openai-codex", "anthropic/api": "anthropic",
                    "google/vertex": "anthropic", "kimi/api": "moonshotai",
                    "kimi/api-cn": "moonshotai-cn"}[endpoint]
        result.model = provider + "/" + model.split("/", 1)[-1]
        if endpoint == "google/vertex" and VERTEX_GEMINI_MODEL.fullmatch(model):
            # Gemini on Vertex AI through Pi's native google-vertex provider (Application Default Credentials).
            result.model = "google-vertex/" + model.split("/", 1)[1]
            result.kwargs["vertex"] = vertex.settings(env.get)
            result.unsets = ["GOOGLE_API_KEY", "GEMINI_API_KEY", "GOOGLE_CLOUD_API_KEY"]
            return result
        if endpoint == "google/vertex":
            if not VERTEX_MODEL.fullmatch(model):
                raise ValueError("Vertex AI models are anthropic/MODEL, anthropic/MODEL[1m] or google/gemini-MODEL")
            # Pi's catalog declares each Claude model's context window; `[1m]` is Claude Code's selector.
            result.model = result.model.removesuffix("[1m]")
            result.kwargs["vertex"] = vertex.settings(env.get)
            result.unsets = ["ANTHROPIC_API_KEY", "ANTHROPIC_BASE_URL"]
            return result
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
