"""Scheduled off-site backup for a single FieldProof process."""

import asyncio
import json
import logging
import os
import tempfile
from datetime import datetime, timezone
from pathlib import Path

from scripts.backup_offsite import run_backup

log = logging.getLogger("fieldproof.backups")


def _quarantine(path: Path, reason: str) -> Path:
    """Move an unusable state file aside so a fresh backup can run.

    The corrupt file is preserved (never deleted) for inspection; the
    timestamped name avoids clobbering earlier quarantined files.
    """
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    quarantined = path.with_name(
        f"{path.name}.corrupt-{stamp}")
    try:
        path.replace(quarantined)
    except OSError as exc:
        # A corrupt state file that cannot be moved aside must stop the
        # scheduler: returning the original path would let read_state()
        # report {} and silently schedule a fresh backup cycle.
        log.exception(
            "Could not quarantine corrupt backup state %s",
            path,
        )
        raise RuntimeError(
            "Cannot safely quarantine corrupt backup state"
        ) from exc
    log.warning(
        "Quarantined corrupt backup state %s -> %s (%s)",
        path, quarantined, reason)
    return quarantined


def read_state(path: Path) -> dict:
    """Read scheduler state; {} when absent or unusable.

    Malformed JSON or a non-object payload is quarantined and treated as
    'no valid successful state' so the loop schedules a fresh verified
    backup. I/O errors propagate — they must never be mistaken for a
    successful backup.
    """
    if not path.exists():
        return {}

    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        if isinstance(exc, OSError):
            raise
        _quarantine(path, f"invalid JSON: {exc}")
        return {}

    if not isinstance(data, dict):
        _quarantine(path, "state is not a JSON object")
        return {}

    last_success = data.get("last_success_at")
    if last_success:
        try:
            datetime.fromisoformat(
                str(last_success).replace("Z", "+00:00"))
        except ValueError:
            _quarantine(path, "unparseable last_success_at")
            return {}

    return data


def write_state(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)

    fd, temp = tempfile.mkstemp(
        prefix=".backup-state-",
        dir=path.parent,
    )

    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(data, fh, indent=2)
            fh.flush()
            os.fsync(fh.fileno())

        os.replace(temp, path)

    except Exception:
        try:
            os.unlink(temp)
        except OSError:
            pass
        raise


async def backup_loop(
    interval_seconds: int,
    retry_seconds: int,
    state_file: Path,
):
    if interval_seconds < 3600:
        raise ValueError(
            "Automatic backup interval must be at least one hour."
        )

    while True:
        try:
            state = read_state(state_file)

            last_success = state.get("last_success_at")

            due = True

            if last_success:
                previous = datetime.fromisoformat(
                    last_success.replace("Z", "+00:00")
                )

                elapsed = (
                    datetime.now(timezone.utc) - previous
                ).total_seconds()

                due = elapsed >= interval_seconds

            if not due:
                await asyncio.sleep(
                    min(300, interval_seconds)
                )
                continue

            result = await asyncio.to_thread(run_backup)

            write_state(
                state_file,
                {
                    "last_success_at": datetime.now(
                        timezone.utc
                    ).isoformat(),
                    "last_backup": result,
                    "status": "success",
                },
            )

            log.info(
                "Off-site backup verified: %s",
                result.get("key"),
            )

        except asyncio.CancelledError:
            raise

        except Exception:
            log.exception("Scheduled backup failed")

            # Preserve the previous successful backup state.
            await asyncio.sleep(retry_seconds)
