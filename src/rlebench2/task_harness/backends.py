"""The backend differences required by the shared episode protocol."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Backend:
    metadata_keys: tuple[str, ...]
    evidence: str
    selector: str | None = None
    task_selector: str | None = None
    startup_timeout_s: int = 900
    healthcheck_retries: int = 180

    @property
    def step_unit(self):
        return "native control steps" if self.evidence == "mujoco" else "native action frames"


BACKENDS = {
    "isaaclab": Backend(("task_name", "task_spec"), "t2", startup_timeout_s=1800,
                        healthcheck_retries=420),
    "simple": Backend(("env_id", "sim_mode", "dr_level", "arm_gravity_compensation"), "simple"),
    "robocasa": Backend(("task_name",), "mujoco"),
    "libero": Backend(("suite_name", "task_id"), "mujoco", "initial_state_indices", "init_state_index"),
    "robotwin-plus": Backend(("task_name", "embodiment", "task_config"), "native"),
    "robotwin": Backend(("task_name", "embodiment"), "native"),
    "robodojo": Backend(("task_name", "env_cfg_type"), "native"),
    # Complete scenes can exceed 15 minutes during concurrent cold starts.
    # Health checks also allow time for coordinator evidence and device export.
    "behavior": Backend(("activity_name", "scene_model"), "native", "activity_instance_ids", "activity_instance_id",
                        startup_timeout_s=1800, healthcheck_retries=420),
}
