"""Hold the robot as the agent left it and advance the world to its episode's end: the step limit, or the evaluator's
earlier end (a success, under native stop-on-success). The owner runs this source with `python -c` in the run's ROS
environment, as its own enclave, after the agent's processes have stopped; argv[1] is the run's episode record
(episode-results.jsonl), which the world writes when the episode ends. It imports nothing from kinex_eval."""

import math
import sys
import time
from pathlib import Path

import rclpy
from custom_interfaces.srv import Now, Wait
from std_srvs.srv import Trigger

DEADLINE_S = 2700.
# Waits in a row that end at once without the world advancing: a refusal or a goal's end ends one, never three.
STALLED = 3


def main(journal, deadline_s=DEADLINE_S):
    journal = Path(journal)
    rclpy.init()
    node = rclpy.create_node("kinex_eval_hold")
    clients = {"now": node.create_client(Now, "/world/now"), "wait": node.create_client(Wait, "/world/wait"),
               "stop": node.create_client(Trigger, "/world/stop")}
    deadline = time.monotonic() + deadline_s

    def call(name, request):
        if not clients[name].wait_for_service(timeout_sec=60.):
            raise SystemExit(f"/world/{name} is unavailable")
        future = clients[name].call_async(request)
        rclpy.spin_until_future_complete(node, future, timeout_sec=max(deadline - time.monotonic(), 0.))
        if not future.done():
            raise SystemExit(f"/world/{name} did not answer within {deadline_s:.0f} s")
        return future.result()

    call("stop", Trigger.Request())  # a wait the agent left pending would refuse this one
    stalled = 0
    while not (journal.is_file() and journal.read_text().strip()):
        budget = call("now", Now.Request())
        left = budget.max_s - budget.used_s
        if not math.isfinite(left) or left <= 0:
            raise SystemExit(f"the episode has no time left yet has not ended (used_s {budget.used_s}, "
                             f"max_s {budget.max_s})")
        reply = call("wait", Wait.Request(seconds=left))
        stalled = stalled + 1 if reply.time_s <= budget.time_s else 0
        if stalled == STALLED:
            raise SystemExit(f"the world does not advance: {reply.message}")
    node.destroy_node()
    rclpy.shutdown()


if __name__ == "__main__":
    main(sys.argv[1], float(sys.argv[2]) if len(sys.argv) > 2 else DEADLINE_S)
