"""Shared device access guidance; robot facts and contracts belong to RoboEnv."""

from roboenv.devices.documentation import robot_description

DEVICE_ACCESS = """Work in `/workspace`. The RoboEnv Python SDK and CLI are installed, and
`ROBOENV_ENDPOINT` identifies the running service. Read `harness.md` before issuing
commands: RoboEnv supplies the connection procedure, device APIs, each vector
dimension, units, limits, frames, geometry, and sensor formats there.

```python
import os
import roboenv
env = roboenv.connect(os.environ['ROBOENV_ENDPOINT'])
print(env.devices())
print(env.status())
```

Use `env.device(name).read()` and the documented write arguments. Infer scene
geometry from camera observations. An accepted command is not proof of arrival;
inspect measured feedback. Update reusable tools, skills, and memos in place.
"""

SAVED_RESOURCES = """Maintain reusable code in `tools/`, skills in `skills/`, and concise working notes
in `memos/`. Improve existing files in place as you learn, replacing outdated
content. Create a new file only when no existing resource fits; do not create
per-attempt reflections or numbered copies. These files persist across fresh
conversations. Update them before finishing your response."""


def environment_description(robot, devices):
    return robot_description(robot, devices) + "\n\n" + DEVICE_ACCESS
