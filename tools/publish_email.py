"""Read a validated summary array from stdin and atomically publish a private feed."""

import argparse
from datetime import datetime
import json
import os
from pathlib import Path
import re
import sys
import tempfile

LIMITS = {
    "message_id": 96, "thread_id": 96, "date": 40, "subject": 120,
    "sender": 80, "brief_summary": 180, "detailed_summary": 450,
}
MAX_BYTES = 262144
PRIVATE_TEXT = re.compile(r"https?://|www\.|\b\S+@\S+\.\S+\b|[<>]", re.I)
OPAQUE_ID = re.compile(r"[a-zA-Z0-9_-]+")


def validate(value):
    if not isinstance(value, list) or len(value) > 50:
        raise ValueError("Expected at most 50 records")
    ids = set()
    for row in value:
        if not isinstance(row, dict) or row.keys() != LIMITS.keys():
            raise ValueError("Unexpected email fields")
        for field, limit in LIMITS.items():
            text = row[field]
            if not isinstance(text, str) or len(text) > limit or any(ord(c) < 32 for c in text):
                raise ValueError("Invalid field length or text")
            if field in {"message_id", "thread_id"}:
                if not OPAQUE_ID.fullmatch(text):
                    raise ValueError("IDs must be opaque")
            elif field != "date" and PRIVATE_TEXT.search(text):
                raise ValueError("Email addresses, links and markup are not allowed")
        when = datetime.fromisoformat(row["date"].replace("Z", "+00:00"))
        if when.tzinfo is None or row["message_id"] in ids:
            raise ValueError("Records need a time zone and a unique message ID")
        ids.add(row["message_id"])
    return value


def publish(raw, destination):
    if len(raw) > MAX_BYTES:
        raise ValueError("Input exceeds size limit")
    rows = validate(json.loads(raw))
    destination.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    fd, pending = tempfile.mkstemp(prefix=".email-", dir=destination.parent)
    try:
        with os.fdopen(fd, "w") as stream:
            json.dump(rows, stream, ensure_ascii=False)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(pending, destination)
    finally:
        Path(pending).unlink(missing_ok=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination", type=Path)
    args = parser.parse_args()
    try:
        publish(sys.stdin.buffer.read(MAX_BYTES + 1), args.destination)
    except (ValueError, OSError):
        parser.exit(1, "Email export rejected or unavailable; existing feed retained.\n")
