"""The kinex-sim simulator differences required by the shared episode protocol."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Backend:
    period_s: float  # The native control period that owner outcomes must report.
    spectator_width: int  # Per-view recording width at the shared 720-pixel height.
    isaac_sim: bool = False  # Isaac Sim needs a CUDA image and a larger build reserve.
    licenses: tuple[str, ...] = ()  # Variables an operator sets to YES before preparation.
    healthcheck_retries: int = 180
    assets: str | None = None  # The kinex-sim asset store namespace it shares with another simulator.


BACKENDS = {
    "robocasa": Backend(1 / 20, 960),
    "libero": Backend(1 / 20, 720),
    "robotwin": Backend(1 / 25, 960),
    "robotwin-plus": Backend(1 / 25, 960, assets="robotwin"),
    "handson": Backend(1 / 30, 960, isaac_sim=True, healthcheck_retries=420),
    "robodojo": Backend(1 / 25, 960, isaac_sim=True),
    # Complete scenes can exceed 15 minutes during concurrent cold starts.
    "behavior": Backend(1 / 30, 960, isaac_sim=True, licenses=("KINEX_SIM_BEHAVIOR_ACCEPT_LICENSE",),
                        healthcheck_retries=420),
}
