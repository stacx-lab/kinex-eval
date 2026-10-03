"""The backend differences required by the shared episode protocol."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Backend:
    metadata_keys: tuple[str, ...]
    recording: str
    selector: str | None = None
    task_selector: str | None = None
    match_instruction: bool = True

    @property
    def step_unit(self):
        return "native control steps" if self.recording == "mujoco" else "native action frames"


BACKENDS = {
    "robocasa": Backend(("task_name",), "mujoco", match_instruction=False),
    # RLE's reviewed instructions clarify completion; native identity still must match.
    "libero": Backend(("suite_name", "task_id"), "mujoco", "initial_state_indices", "init_state_index",
                      match_instruction=False),
    "robotwin": Backend(("task_name", "embodiment"), "native", match_instruction=False),
    "robodojo": Backend(("task_name", "env_cfg_type"), "native", match_instruction=False),
    "behavior": Backend(("activity_name", "scene_model"), "native", "activity_instance_ids", "activity_instance_id",
                        match_instruction=False),
}
