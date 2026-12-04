import json, os
from pathlib import Path

try:
    from . import important_emails
except ImportError:
    import important_emails


def entry(id, date, subject="Subject"):
    return dict(
        message_id=id,
        thread_id="thread-" + id,
        date=date,
        subject=subject,
        sender="Sender <test@example.org>",
        brief_summary="Action needed",
        detailed_summary="Full detail",
    )


def test_feed_sorts_absolute_dates_and_deduplicates(tmp_path):
    p = tmp_path / "emails.json"
    p.write_text(
        json.dumps(
            [
                entry("old", "2026-11-13T10:00:00+00:00"),
                entry("new", "2026-11-13T08:00:00-08:00"),
                entry("old", "2026-11-13T11:00:00+00:00", "Updated"),
            ]
        )
    )
    rows = important_emails.EmailFeed().read(p)["items"]
    assert [r["message_id"] for r in rows] == ["new", "old"]
    assert rows[1]["subject"] == "Updated"


def test_unchanged_feed_is_not_read_or_parsed_again(monkeypatch, tmp_path):
    p = tmp_path / "emails.json"
    p.write_text(json.dumps([entry("one", "2026-11-13T10:00:00Z")]))
    feed = important_emails.EmailFeed()
    feed.read(p)

    def fail(*a, **kw):
        raise AssertionError("Unchanged feed was read again")

    monkeypatch.setattr(Path, "open", fail)
    assert feed.read(p)["count"] == 1


def test_atomic_replace_with_same_mtime_and_size_is_detected(tmp_path):
    p = tmp_path / "emails.json"
    p.write_text(json.dumps([entry("one", "2026-11-13T10:00:00Z", "First")]))
    feed = important_emails.EmailFeed()
    feed.read(p)
    old = p.stat()
    replacement = tmp_path / "replacement"
    replacement.write_text(json.dumps([entry("one", "2026-11-13T10:00:00Z", "Other")]))
    os.utime(replacement, ns=(old.st_atime_ns, old.st_mtime_ns))
    replacement.replace(p)
    assert p.stat().st_size == old.st_size
    assert feed.read(p)["items"][0]["subject"] == "Other"


def test_invalid_replacement_does_not_poison_parse_cache(tmp_path):
    import pytest

    p = tmp_path / "emails.json"
    p.write_text(json.dumps([entry("one", "2026-11-13T10:00:00Z")]))
    feed = important_emails.EmailFeed()
    feed.read(p)
    p.write_text("[")
    with pytest.raises(ValueError):
        feed.read(p)
    p.write_text("[]")
    assert feed.read(p)["items"] == []


def test_email_detail_preserves_allowlisted_fields(monkeypatch):
    try:
        from . import live_screen
    except ImportError:
        import live_screen
    row = important_emails.normalize(
        [dict(entry("one", "2026-11-13T10:00:00Z"), deadline="Tomorrow")]
    )[0]
    monkeypatch.setattr(
        live_screen.content, "get", lambda name: {"data": {"items": [row]}}
    )
    from protocol import Screen, Theme

    base = Screen(id="email", title="Email", theme=Theme(), panels=[])
    doc = live_screen.item_screen(base, "email", row["key"])
    fields = {f["label"]: f["value"] for f in doc.panels[0].data["fields"]}
    assert fields["Details"] == "Full detail" and fields["Message ID"] == "one"
    assert fields["Thread ID"] == "thread-one" and "deadline" not in fields
    assert doc.panels[0].type == "email_detail"
