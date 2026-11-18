"""The backend differences required by the shared episode protocol."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Backend:
    healthcheck_retries: int = 180
    step_unit: str = "native action frames"


BACKENDS = {"robotwin": Backend(), "robotwin-plus": Backend()}
