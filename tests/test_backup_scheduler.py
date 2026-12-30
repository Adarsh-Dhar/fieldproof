"""Scheduled off-site backup loop: timing, retry, restart behaviour."""
import asyncio
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from fieldproof import config
from scripts import backup_scheduler as bs


@pytest.fixture()
def sched_env(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "BACKUP_INTERVAL_SECONDS", 3600 * 6)
    monkeypatch.setattr(config, "BACKUP_RETRY_SECONDS", 900)
    monkeypatch.setattr(config, "BACKUP_STATE_FILE",
                        tmp_path / "backup_state.json")
    return tmp_path


def _run_loop(state_file, interval=3600 * 6, retry=900,
              backups=None, sleeps=None):
    """Drive backup_loop with a patched sleep that cancels the loop."""
    real_sleep = asyncio.sleep

    async def fake_sleep(seconds):
        if sleeps is not None:
            sleeps.append(seconds)
        # The not-due wait is min(300, interval); cancel on it (or after
        # three sleeps) so the infinite loop terminates.
        if seconds <= 300 or (sleeps is not None and len(sleeps) >= 3):
            raise asyncio.CancelledError
        await real_sleep(0)

    import scripts.backup_scheduler as mod
    monkeypatch_sleep = pytest.MonkeyPatch()
    monkeypatch_sleep.setattr(asyncio, "sleep", fake_sleep)
    try:
        asyncio.run(bs.backup_loop(interval, retry, state_file))
    except asyncio.CancelledError:
        pass
    finally:
        monkeypatch_sleep.undo()


def _iso(seconds_ago: float) -> str:
    return (datetime.now(timezone.utc)
            - timedelta(seconds=seconds_ago)).isoformat()


def test_first_startup_runs_backup_immediately(sched_env, monkeypatch):
    calls = []
    monkeypatch.setattr(bs, "run_backup",
                        lambda *a, **k: calls.append(1) or {"key": "k1"})
    sleeps = []
    _run_loop(config.BACKUP_STATE_FILE, backups=None, sleeps=sleeps)
    assert calls == [1]
    state = json.loads(config.BACKUP_STATE_FILE.read_text())
    assert state["status"] == "success"
    assert state["last_backup"] == {"key": "k1"}
    assert state["last_success_at"]


def test_no_backup_before_interval(sched_env, monkeypatch):
    calls = []
    monkeypatch.setattr(bs, "run_backup",
                        lambda *a, **k: calls.append(1) or {"key": "k"})
    config.BACKUP_STATE_FILE.write_text(json.dumps(
        {"last_success_at": _iso(60), "status": "success"}))
    sleeps = []
    _run_loop(config.BACKUP_STATE_FILE, sleeps=sleeps)
    assert calls == []
    assert sleeps == [300]


def test_backup_runs_after_interval(sched_env, monkeypatch):
    calls = []
    monkeypatch.setattr(bs, "run_backup",
                        lambda *a, **k: calls.append(1) or {"key": "k2"})
    config.BACKUP_STATE_FILE.write_text(json.dumps(
        {"last_success_at": _iso(3600 * 6 + 10), "status": "success"}))
    _run_loop(config.BACKUP_STATE_FILE)
    assert calls == [1]


def test_failure_retries_and_preserves_state(sched_env, monkeypatch):
    attempts = []

    def flaky(*a, **k):
        attempts.append(1)
        if len(attempts) == 1:
            raise RuntimeError("s3 down")
        return {"key": "k3"}

    monkeypatch.setattr(bs, "run_backup", flaky)
    sleeps = []
    _run_loop(config.BACKUP_STATE_FILE, sleeps=sleeps)
    assert len(attempts) == 2
    # First sleep was the retry delay; state only records the success.
    assert sleeps[0] == 900
    state = json.loads(config.BACKUP_STATE_FILE.read_text())
    assert state["status"] == "success"
    assert state["last_backup"] == {"key": "k3"}


def test_state_survives_restart(sched_env, monkeypatch):
    calls = []
    monkeypatch.setattr(bs, "run_backup",
                        lambda *a, **k: calls.append(1) or {"key": "k4"})
    _run_loop(config.BACKUP_STATE_FILE)
    assert calls == [1]
    # Simulate a process restart: a fresh loop sees the recorded success
    # and does not back up again inside the interval.
    _run_loop(config.BACKUP_STATE_FILE)
    assert calls == [1]


def test_corrupt_state_json_is_quarantined_and_backups_run(
        sched_env, monkeypatch):
    """Malformed state must not crash or fake success: it is moved aside
    and a fresh verified backup is triggered."""
    calls = []
    monkeypatch.setattr(bs, "run_backup",
                        lambda *a, **k: calls.append(1) or {"key": "kq"})
    config.BACKUP_STATE_FILE.write_text("{not valid json")
    _run_loop(config.BACKUP_STATE_FILE)
    assert calls == [1]
    quarantined = list(config.BACKUP_STATE_FILE.parent.glob(
        "backup_state.json.corrupt-*"))
    assert len(quarantined) == 1
    # The corrupt bytes are preserved for inspection, not deleted.
    assert "not valid json" in quarantined[0].read_text()
    state = json.loads(config.BACKUP_STATE_FILE.read_text())
    assert state["status"] == "success"


def test_non_object_state_is_quarantined(sched_env, monkeypatch):
    calls = []
    monkeypatch.setattr(bs, "run_backup",
                        lambda *a, **k: calls.append(1) or {"key": "kq2"})
    config.BACKUP_STATE_FILE.write_text('["a", "list"]')
    _run_loop(config.BACKUP_STATE_FILE)
    assert calls == [1]
    assert list(config.BACKUP_STATE_FILE.parent.glob(
        "backup_state.json.corrupt-*"))


def test_state_with_bad_timestamp_is_quarantined(sched_env, monkeypatch):
    calls = []
    monkeypatch.setattr(bs, "run_backup",
                        lambda *a, **k: calls.append(1) or {"key": "kq3"})
    config.BACKUP_STATE_FILE.write_text(json.dumps(
        {"last_success_at": "not-a-timestamp", "status": "success"}))
    _run_loop(config.BACKUP_STATE_FILE)
    assert calls == [1]
    assert list(config.BACKUP_STATE_FILE.parent.glob(
        "backup_state.json.corrupt-*"))


def test_failed_quarantine_raises_instead_of_empty_state(
        sched_env, monkeypatch):
    """A corrupt state file that cannot be renamed aside must stop the
    scheduler with an error — read_state must never return {} and let a
    fresh backup cycle proceed as if no state existed."""
    config.BACKUP_STATE_FILE.write_text("{not valid json")

    def boom(self, target):
        raise OSError("rename denied")

    monkeypatch.setattr(Path, "replace", boom)
    with pytest.raises(RuntimeError, match="quarantine"):
        bs.read_state(config.BACKUP_STATE_FILE)
    # The corrupt file is left in place for operator inspection.
    assert config.BACKUP_STATE_FILE.read_text() == "{not valid json"


def test_state_read_io_error_is_not_treated_as_success(
        sched_env, monkeypatch):
    """An unreadable state file must surface as a failure (retry), never
    silently schedule-or-skip as if a backup had succeeded."""
    attempts = []

    def flaky(*a, **k):
        attempts.append(1)
        raise RuntimeError("should not be reached while state unreadable")

    monkeypatch.setattr(bs, "run_backup", flaky)

    real_read = bs.read_state

    def boom(path):
        raise PermissionError("disk gone")

    monkeypatch.setattr(bs, "read_state", boom)
    sleeps = []
    _run_loop(config.BACKUP_STATE_FILE, sleeps=sleeps)
    monkeypatch.setattr(bs, "read_state", real_read)
    assert attempts == []
    assert sleeps and sleeps[0] == 900  # retried as a failure
    assert not config.BACKUP_STATE_FILE.exists()


def test_interval_under_one_hour_rejected(sched_env):
    with pytest.raises(ValueError, match="at least one hour"):
        asyncio.run(bs.backup_loop(60, 900, config.BACKUP_STATE_FILE))


def test_missing_credentials_prevents_scheduling(
        sched_env, monkeypatch):
    """Lifespan must refuse to start the scheduler without S3 config."""
    from fastapi.testclient import TestClient

    from fieldproof import api

    monkeypatch.setattr(config, "BACKUP_INTERVAL_SECONDS", 3600 * 6)
    monkeypatch.delenv("FIELDPROOF_BACKUP_S3_BUCKET", raising=False)
    monkeypatch.delenv("FIELDPROOF_BACKUP_PASSPHRASE", raising=False)
    monkeypatch.setattr(api, "API_KEY", "")
    with pytest.raises(RuntimeError, match="Scheduled backups"):
        with TestClient(api.app):
            pass


def test_scheduling_with_credentials_starts(sched_env, monkeypatch):
    from fastapi.testclient import TestClient

    from fieldproof import api

    monkeypatch.setenv("FIELDPROOF_BACKUP_S3_BUCKET", "bkt")
    monkeypatch.setenv("FIELDPROOF_BACKUP_PASSPHRASE", "pw")
    monkeypatch.setattr(api, "API_KEY", "")
    # backup_loop would run forever; stub it so lifespan just schedules.
    started = []

    async def fake_loop(interval, retry, state_file):
        started.append((interval, retry, state_file))
        await asyncio.sleep(3600)

    monkeypatch.setattr(
        "scripts.backup_scheduler.backup_loop", fake_loop)
    # api.py imports backup_loop lazily inside _lifespan from
    # scripts.backup_scheduler — patching the module attribute works.
    with TestClient(api.app):
        pass
    assert started and started[0][0] == 3600 * 6
