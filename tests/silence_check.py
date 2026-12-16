"""Used by CI against the real Alertmanager of the stack (docker compose up -d alertmanager):
"Mute" stops the notifications of one alert, only that one, and "Show again" starts them again."""
import os
import sys
import time
from pathlib import Path

os.environ.setdefault("ALERTMANAGER_URL", "http://127.0.0.1:9093")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "cockpit" / "app"))
import sources as SRC  # noqa: E402


def labels(severity):
    return {"alertname": "CheckSilence", "node": "ip:192.0.2.10", "name": 'a "quoted" \\ name', "severity": severity}


def seen(own=()):
    return sorted(a["labels"]["severity"] for a in SRC.alertmanager_alerts(own) if a["labels"]["alertname"] == "CheckSilence")


def wait(want, own=()):
    for _ in range(20):
        got = seen(own)
        if got == want:
            return
        time.sleep(0.5)
    sys.exit(f"expected {want}, got {got}")


def main():
    assert SRC.alertmanager_post([{"labels": labels("warning"), "annotations": {}}]), "Alertmanager does not answer"
    wait(["warning"])
    sid = SRC.silence(labels("warning"), time.time() + 3600, "CI")
    assert sid, "no silence created"
    wait([])                                    # nothing left to notify
    wait(["warning"], {sid})                    # the cockpit still lists it as muted
    assert SRC.unsilence(sid)
    wait(["warning"])                           # shown again: notified again
    assert SRC.silence(labels("warning"), None, "CI"), "no silence without an end date"
    wait([])
    SRC.alertmanager_post([{"labels": labels("critical"), "annotations": {}}])
    wait(["critical"])                          # it got worse: that one is notified
    print("ok: one alert silenced, its worse version not, and back")


if __name__ == "__main__":
    main()
