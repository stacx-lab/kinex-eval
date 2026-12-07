"""The request policy the Kinex adapter implements: native same-session retries, never task replays."""

MAX_REQUEST_RETRIES = 50
USAGE_ACCOUNTING = "reported-responses"


def request_policy():
    return {"max_request_retries": MAX_REQUEST_RETRIES,
            "usage_accounting": USAGE_ACCOUNTING}
