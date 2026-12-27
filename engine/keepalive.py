"""Keeps the cloud jobs running (audit 2026-12-27). GitHub's own schedule is hours late on this repo: the "every 15 minutes"
watchdog really ran every 3-7 hours, so a stopped app could have gone unnoticed most of a day. The two long jobs now start
each other, and the schedule is only the last resort:

  loop.yml      when it ends:  python -m engine.keepalive next     next loop (with retries), the watchdog if it isn't
                                                                    running, the weekly re-test if it is due
  watchdog.yml  every check:   python -m engine.keepalive loop     a loop, if none is running or waiting
                stuck app:     python -m engine.keepalive restart  stop the stuck loop, start a new one
                when it ends:  python -m engine.keepalive watchdog  the next watchdog
"""
import json
import os
import subprocess
import sys
import time
from datetime import datetime, timedelta, timezone

from . import config as C
from .fetch import load_json

LOOP, WATCH, RETEST = "loop.yml", "watchdog.yml", "weekly-retest.yml"
ACTIVE = ("in_progress", "queued", "pending", "waiting", "requested")
RETEST_LOG = os.path.join(C.STATE, "retest_log.json")
RETEST_GAP_H = 6      # after a try, failed or not


def gh(*a):
    return subprocess.run(["gh", *a, "-R", os.environ["GITHUB_REPOSITORY"]], check=True, capture_output=True, text=True, timeout=60).stdout


def runs(wf):
    return json.loads(gh("run", "list", "--workflow", wf, "--limit", "20", "--json", "databaseId,status,createdAt"))


def active(rs, but=None):
    return [r for r in rs if r["status"] in ACTIVE and str(r["databaseId"]) != str(but)]


def start(wf, tries=5):
    for i in range(tries):
        try:
            gh("workflow", "run", wf, "--ref", "main")
            print("started", wf)
            return True
        except Exception as e:
            print(f"start {wf} failed (try {i + 1}):", e, getattr(e, "stderr", ""))
            time.sleep(10 * (i + 1))
    return False


def ensure(wf):
    """Start wf unless a run is going or waiting. This run itself doesn't count."""
    try:
        if active(runs(wf), os.environ.get("GITHUB_RUN_ID")):
            return True
    except Exception as e:      # can't tell: one extra copy only waits in line
        print("run list failed:", wf, e)
    return start(wf)


def _t(s):
    return datetime.fromisoformat(s.replace("Z", "+00:00"))


def retest_due(now, last, tries=()):
    """Weekly re-test: once a week from Tuesday 5 AM Central, after Monday night's plays are posted."""
    t = now.astimezone(C.CT)
    tue = (t - timedelta(days=(t.weekday() - 1) % 7)).replace(hour=5, minute=0, second=0, microsecond=0)
    if t < tue:
        tue -= timedelta(days=7)
    if last and _t(last) >= tue:
        return False
    return not any(now - _t(x) < timedelta(hours=RETEST_GAP_H) for x in tries)


def main(cmd):
    if cmd == "next":
        ok = start(LOOP)
        ensure(WATCH)
        try:
            rs = runs(RETEST)
            if not active(rs) and retest_due(datetime.now(timezone.utc), (load_json(RETEST_LOG, {}) or {}).get("at"), [r["createdAt"] for r in rs]):
                start(RETEST)
        except Exception as e:
            print("re-test check failed:", e)
        return 0 if ok else 1
    if cmd == "loop":
        return 0 if ensure(LOOP) else 1
    if cmd == "watchdog":
        return 0 if start(WATCH) else 1
    if cmd == "restart":
        for r in active(runs(LOOP)):
            if r["status"] == "in_progress":
                print("cancelling stuck loop", r["databaseId"])
                try:
                    gh("run", "cancel", str(r["databaseId"]))
                except Exception as e:
                    print("cancel failed:", e)
        time.sleep(30)
        return 0 if ensure(LOOP) else 1
    if cmd == "retest-due":      # the weekly workflow's own late schedule: skip when the loop already started it
        print("yes" if retest_due(datetime.now(timezone.utc), (load_json(RETEST_LOG, {}) or {}).get("at")) else "no")
        return 0
    print("unknown:", cmd)
    return 2


if __name__ == "__main__":
    sys.exit(main((sys.argv[1:] or [""])[0]))
