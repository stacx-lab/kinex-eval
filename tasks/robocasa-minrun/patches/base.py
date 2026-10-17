"""Body-frame conversion for the pinned native mobile-base velocity controllers."""

import numpy as np


def controller_rotation(controller):
    """Sign of the yaw rotation the native controller applies to its input.

    Robosuite's MobileBaseJointVelocityController rotates input by -theta into
    its initial joint frame. RoboCasa kitchens replace it on PandaOmron with
    LegacyMobileBaseJointVelocityController, which, for a forward joint along
    x, rotates by +theta: already the body-frame conversion.
    """
    from robosuite.controllers.parts.mobile_base.joint_vel import (
        LegacyMobileBaseJointVelocityController,
        MobileBaseJointVelocityController,
    )

    if isinstance(controller, LegacyMobileBaseJointVelocityController):
        if controller._check_forward_joint_reversed():
            raise ValueError("unsupported legacy mobile base with a reversed forward joint")
        return 1
    if isinstance(controller, MobileBaseJointVelocityController):
        return -1
    raise ValueError(f"unsupported native mobile-base controller {type(controller).__name__}")


def native_command(controller, target):
    # Body-frame translation requires +theta in the controller's initial joint
    # frame. Pre-rotate by what the controller lacks: 2*theta for one that
    # rotates by -theta, nothing for one that rotates by +theta. Apply on every
    # interval so a retained command follows the turning body.
    value = np.array(target, dtype=float, copy=True)
    if controller_rotation(controller) > 0:
        return value
    _, current = controller.get_base_pose()
    initial = controller.init_ori
    theta = np.arctan2(current[1, 0], current[0, 0]) - np.arctan2(initial[1, 0], initial[0, 0])
    c, s = np.cos(2 * theta), np.sin(2 * theta)
    value[:2] = np.array([[c, -s], [s, c]]) @ value[:2]
    return value
