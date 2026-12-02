import json
import os
from time import monotonic
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import HTTPRedirectHandler, Request, build_opener

HUB = "https://touch-tournament-hub.dkw0405.chatgpt.site/api/alerts/refresh"


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def run(call):
    deadline = monotonic() + 480
    failures = 0
    attempted = 0
    pending = 0
    divisions_checked = 0
    indexing = False

    def drain(count):
        nonlocal attempted, pending
        pending = count
        while pending and monotonic() < deadline:
            result = call("drain")
            attempted += result["attempted"]
            pending = result["pending"]

    work = call("prepare")
    drain(work["pending"])

    indexing = work["importing"]
    for _ in range(4):
        if not indexing or monotonic() >= deadline:
            break
        indexing = call("index")["more"]
    if work["importing"] and not indexing:
        work = call("prepare")
        drain(work["pending"])

    for event, division in work["divisions"]:
        if monotonic() >= deadline:
            break
        try:
            pending = call("division", event=event, division=division)["pending"]
        except (OSError, ValueError, KeyError) as error:
            failures += 1
            print(f"Division {event}/{division} failed ({type(error).__name__})")
        divisions_checked += 1
    drain(pending)

    # This also refreshes divisions followed by users who only use in-app alerts.
    if monotonic() < deadline:
        refreshed = call()
        failures += refreshed["failed"]
        print(f"In-app refresh checked {refreshed['checked']} divisions")
    print(
        f"Push checked {divisions_checked}/{len(work['divisions'])} divisions, "
        f"attempted {attempted} deliveries, pending={pending}, "
        f"indexing={indexing}, failures={failures}"
    )
    return int(bool(failures or pending or divisions_checked != len(work["divisions"])))


def main():
    token = os.environ["TOUCHHUB_SCHEDULER_TOKEN"]
    if not token:
        raise ValueError("Empty scheduler token")
    opener = build_opener(NoRedirect())

    def call(task=None, **params):
        url = f"{HUB}?{urlencode(dict(dispatch=task, **params))}" if task else HUB
        headers = {"Authorization": f"Bearer {token}", "User-Agent": "TouchHubScheduler/1.0"}
        request = Request(url, method="POST", headers=headers)
        try:
            with opener.open(request, timeout=60) as response:
                return json.load(response)
        except HTTPError as error:
            raise OSError(f"Touch Hub {task or 'refresh'} returned HTTP {error.code}") from None

    return run(call)


if __name__ == "__main__":
    raise SystemExit(main())
