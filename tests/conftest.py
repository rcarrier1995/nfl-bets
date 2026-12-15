"""Test setup: every test runs on a throwaway copy of the saved data, with the internet switched off.

- state/, docs/data/ and config.json are copied to a temp folder and the engine is pointed there
  (NFL_STATE_DIR / NFL_DOCS_DATA / NFL_CONFIG), so a test run never changes the real files.
- Network calls fail at once, so tests are fast and give the same answer every time; the engine's
  normal "use the last good copy" fallbacks are what get exercised.
"""
import os
import shutil
import socket
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_TMP = tempfile.mkdtemp(prefix="nfl-bets-test-")
shutil.copytree(os.path.join(ROOT, "state"), os.path.join(_TMP, "state"))
shutil.copytree(os.path.join(ROOT, "docs", "data"), os.path.join(_TMP, "data"))
shutil.copy(os.path.join(ROOT, "config.json"), os.path.join(_TMP, "config.json"))
os.environ["NFL_STATE_DIR"] = os.path.join(_TMP, "state")
os.environ["NFL_DOCS_DATA"] = os.path.join(_TMP, "data")
os.environ["NFL_CONFIG"] = os.path.join(_TMP, "config.json")
os.environ.pop("NFL_PUSH", None)       # never send a phone alert from a test


class _NoNetwork(OSError):
    pass


def _blocked(*a, **k):
    raise _NoNetwork("network is off in tests")


socket.socket.connect = _blocked
socket.create_connection = _blocked

# feed retries wait between tries; with no network there is nothing to wait for
import time  # noqa: E402
time.sleep = lambda s: None


def pytest_sessionfinish(session, exitstatus):
    shutil.rmtree(_TMP, ignore_errors=True)
