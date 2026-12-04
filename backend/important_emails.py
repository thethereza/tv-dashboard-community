"""Read the publisher's actionable-email feed only when its file identity changes."""

import copy
from datetime import datetime, timedelta, timezone
import hashlib
import json
import os
from pathlib import Path
import threading
try:
    from .integrations import require
except ImportError:
    from integrations import require

DEFAULT_PATH = ".runtime/email.json"
MAX_BYTES = 10 * 1024 * 1024
FIELDS = (
    "message_id",
    "thread_id",
    "date",
    "subject",
    "sender",
    "brief_summary",
    "detailed_summary",
)


def signature(stat):
    """Include inode identity to detect atomic replacements with equal size/time."""
    return stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns


def received_at(value):
    try:
        date = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except (AttributeError, ValueError):
        return None
    return date if date.tzinfo is not None else date.replace(tzinfo=timezone.utc)


def recent_email_keys(rows, now=None):
    now = now or datetime.now(timezone.utc)
    cutoff = now - timedelta(days=7)
    return {row['key'] for row in rows
            if (date := received_at(row.get('date'))) is not None and cutoff <= date <= now}


def normalize(raw):
    if not isinstance(raw, list):
        raise ValueError("Email feed must contain a list")
    unique = {}
    for entry in raw:
        if (
            not isinstance(entry, dict)
            or not isinstance(entry.get("message_id"), str)
            or not entry["message_id"]
        ):
            raise ValueError("Email entry has no message ID")
        row = {field: str(entry.get(field) or "") for field in FIELDS}
        date = received_at(row["date"])
        timestamp = date.timestamp() if date is not None else float("-inf")
        row.update(
            key=hashlib.sha256(row["message_id"].encode()).hexdigest()[:16],
            timestamp=timestamp,
        )
        # Deliberately omit fields outside the published display contract.
        row["extra"] = {}
        previous = unique.get(row["message_id"])
        if previous is None or row["timestamp"] >= previous["timestamp"]:
            unique[row["message_id"]] = row
    rows = sorted(
        unique.values(), key=lambda x: (x["timestamp"], x["message_id"]), reverse=True
    )
    for row in rows:
        row.pop("timestamp")
    return rows


class EmailFeed:
    """Stat unchanged feeds cheaply and parse each new file identity once."""

    def __init__(self):
        self.lock = threading.Lock()
        self.identity = None
        self.result = None

    def read(self, path=DEFAULT_PATH):
        path = Path(path)
        with self.lock:
            current = signature(path.stat())
            identity = str(path), current
            if identity == self.identity and self.result is not None:
                return copy.deepcopy(self.result)
            with path.open("rb") as f:
                before = signature(os.fstat(f.fileno()))
                raw = f.read(MAX_BYTES + 1)
                after = signature(os.fstat(f.fileno()))
            if before != after or len(raw) > MAX_BYTES:
                raise ValueError(
                    "Email feed changed while reading or exceeded size limit"
                )
            rows = normalize(json.loads(raw))
            value = dict(
                items=rows,
                count=len(rows),
                file_updated=datetime.fromtimestamp(
                    after[3] / 1e9, timezone.utc
                ).isoformat(),
            )
            self.identity = str(path), after
            self.result = value
            return copy.deepcopy(value)


feed = EmailFeed()


def emails(config):
    return feed.read(require(config, "important_email").get("path", DEFAULT_PATH))
