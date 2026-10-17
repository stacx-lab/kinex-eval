"""Antigravity CLI against Gemini on Vertex AI, with owner-resolved episode instructions.

Harbor's AntigravityCli supplies the agent; this adapter adds what the benchmark needs around it:
the episode instruction is resolved from the owner export before agy starts, and agy authenticates
with the host's Application Default Credentials (agy's enterprise ADC path, which calls Vertex AI in
the credentials' quota project). The credentials file is copied into the container, readable only by
the agent user; the host path itself is never forwarded.
"""

from pathlib import PurePosixPath

from harbor.agents.installed.antigravity_cli import AntigravityCli

from rlebench2.agent_adapters.instructions import agent_instruction
from rlebench2.agent_adapters.request_policy import request_policy
from rlebench2.io import write_json

from . import vertex as vertex_ai


class VertexAntigravityAgent(AntigravityCli):
    """agy with enterprise ADC on Vertex AI. Effort is part of agy's model slug (e.g. gemini-4-argon-medium)."""

    _REMOTE_CREDENTIALS = PurePosixPath("/tmp/agy-vertex/credentials.json")

    @staticmethod
    def configure_request_policy(options, policy):
        # agy owns its request retries and exposes no setting for them; the benchmark records that
        # instead of wrapping whole-task retries around it.
        if policy != request_policy():
            raise ValueError("Unsupported benchmark request policy")
        return options

    def __init__(self, *args, vertex=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.vertex = vertex_ai.validate(vertex)
        # Resolve the host credentials before pointing the agent's environment at the container copy.
        self._host_credentials = str(vertex_ai.credentials_path(self._get_env))
        # AGY_ADC_AUTH stays out of extra_env: Harbor scrubs the values of *AUTH* variables from every trial file,
        # and "true" would corrupt the JSON records. _use_adc_auth() makes run() set it on agy's own exec instead.
        self._extra_env.pop("AGY_ADC_AUTH", None)
        self._extra_env.update(GOOGLE_APPLICATION_CREDENTIALS=self._REMOTE_CREDENTIALS.as_posix(),
                               GOOGLE_CLOUD_PROJECT=self.vertex["project"],
                               GOOGLE_CLOUD_LOCATION=self.vertex["region"])
        for name in ("GEMINI_API_KEY", "GOOGLE_API_KEY", "GOOGLE_GEMINI_BASE_URL"):
            self._extra_env.pop(name, None)

    def _use_adc_auth(self):
        return True

    async def run(self, instruction, environment, context):
        instruction = await agent_instruction(instruction, environment)
        self.logs_dir.mkdir(parents=True, exist_ok=True)
        write_json(self.logs_dir / "effective-model.json", {
            "harness": "antigravity-cli", "model": self.model_name, "endpoint": "google/vertex (enterprise ADC)",
            "vertex": self.vertex, "reasoning_effort": "encoded in the agy model slug",
            "request_policy": {"max_request_retries": None,
                               "note": "agy's native request retries; not configurable",
                               "usage_accounting": request_policy()["usage_accounting"]}})
        host = {"GOOGLE_APPLICATION_CREDENTIALS": self._host_credentials}
        await vertex_ai.upload_credentials(environment, lambda name: host.get(name) or self._get_env(name),
                                           self._REMOTE_CREDENTIALS.as_posix())
        await super().run(instruction, environment, context)
