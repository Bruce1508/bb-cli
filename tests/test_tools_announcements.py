from datetime import datetime, timezone
from unittest.mock import patch

from bb.adapters.base import Announcement
from bb.db import Database
from bb.tools.queries import get_announcements


def test_get_announcements_includes_body(tmp_path):
    db = Database(tmp_path / "bb.db")
    db.setup()
    db.upsert_announcement(Announcement(
        id="a1", course="BTP200", title="Midterm moved",
        body="The midterm is now on Friday in room A1001.",
        posted_at=datetime(2026, 11, 10, tzinfo=timezone.utc), read_at=None,
    ))
    db.close()
    with patch("bb.config.BB_DIR", tmp_path):
        out = get_announcements()
    assert out[0]["body"] == "The midterm is now on Friday in room A1001."
    assert out[0]["read"] is False


def _seed(tmp_path, n, read_first=False):
    db = Database(tmp_path / "bb.db")
    db.setup()
    for i in range(n):
        db.upsert_announcement(Announcement(
            id=f"a{i}", course="BTP200", title=f"T{i}", body="b",
            posted_at=datetime(2026, 11, 10 + i, tzinfo=timezone.utc),
            read_at=datetime(2026, 11, 20, tzinfo=timezone.utc) if read_first and i == 0 else None,
        ))
    db.close()


def test_get_announcements_limit_is_clamped(tmp_path):
    _seed(tmp_path, 3)
    with patch("bb.config.BB_DIR", tmp_path):
        assert len(get_announcements(limit=-1)) == 1
        assert len(get_announcements(limit=1000)) == 3


def test_get_announcements_unread_passthrough(tmp_path):
    _seed(tmp_path, 2, read_first=True)
    with patch("bb.config.BB_DIR", tmp_path):
        out = get_announcements(unread=True, limit=5)
    assert [a["title"] for a in out] == ["T1"]


def test_html_to_text_decodes_entities_and_collapses_whitespace():
    from bb.adapters.base import html_to_text
    assert html_to_text("<p>coming up this week.&nbsp;This means</p>\n  <b>Q&amp;A</b>") == (
        "coming up this week. This means Q&A"
    )


def test_bodies_already_stored_with_entities_read_back_clean(tmp_path):
    db = Database(tmp_path / "bb.db")
    db.setup()
    db.upsert_announcement(Announcement(
        id="a1", course="BTP200", title="Week 3",
        body="coming up this week.&nbsp;This means &amp; more",
        posted_at=datetime(2026, 11, 10, tzinfo=timezone.utc), read_at=None,
    ))
    db.close()
    with patch("bb.config.BB_DIR", tmp_path):
        out = get_announcements()
    assert out[0]["body"] == "coming up this week. This means & more"


def test_decoded_angle_brackets_survive_read_back(tmp_path):
    db = Database(tmp_path / "bb.db")
    db.setup()
    db.upsert_announcement(Announcement(
        id="a1", course="BTP200", title="Generics", body="Use List<T> here",
        posted_at=datetime(2026, 11, 10, tzinfo=timezone.utc), read_at=None,
    ))
    db.close()
    with patch("bb.config.BB_DIR", tmp_path):
        assert get_announcements()[0]["body"] == "Use List<T> here"


def _seed_rows(tmp_path, rows):
    db = Database(tmp_path / "bb.db")
    db.setup()
    for i, (title, body, day, read) in enumerate(rows):
        db.upsert_announcement(Announcement(
            id=f"q{i}", course="BTP200", title=title, body=body,
            posted_at=datetime(2026, 3, day, tzinfo=timezone.utc),
            read_at=datetime(2026, 3, 30, tzinfo=timezone.utc) if read else None,
        ))
    db.close()


def test_search_tokens_split_letters_from_digits():
    from bb.db import search_tokens
    assert search_tokens("Quiz#5") == ["quiz", "5"]
    assert search_tokens("quiz5 coverage") == ["quiz", "5", "coverage"]
    assert search_tokens("100% _ ' --") == ["100"]
    assert search_tokens(None) == []


def test_query_finds_older_read_announcement_by_topic(tmp_path):
    _seed_rows(tmp_path, [
        ("Quiz#5 - Reminder and Coverage", "Quiz 5 is on Tuesday.", 27, True),
        ("Project Release", "Milestone 5 is out.", 29, False),
        ("Lab arrangement", "Bring laptops.", 30, False),
    ])
    with patch("bb.config.BB_DIR", tmp_path):
        out = get_announcements(query="quiz 5", limit=1)
        assert [a["title"] for a in out] == ["Quiz#5 - Reminder and Coverage"]
        assert get_announcements(query="quiz5")[0]["title"].startswith("Quiz#5")
        assert get_announcements(query="midterm") == []


def test_query_requires_every_word_and_ranks_title_hits_first(tmp_path):
    _seed_rows(tmp_path, [
        ("Week 9 notes", "The midterm covers chapters 1-4.", 20, False),
        ("Midterm room change", "Now in A1001.", 10, False),
        ("Midterm", "Moved to Friday.", 5, False),
    ])
    with patch("bb.config.BB_DIR", tmp_path):
        titles = [a["title"] for a in get_announcements(query="midterm")]
        assert titles == ["Midterm room change", "Midterm", "Week 9 notes"]
        assert [a["title"] for a in get_announcements(query="midterm room")] == [
            "Midterm room change"
        ]


def test_query_combines_with_unread_and_blank_query_is_no_filter(tmp_path):
    _seed_rows(tmp_path, [("Quiz 5", "b", 27, True), ("Quiz 6", "b", 28, False)])
    with patch("bb.config.BB_DIR", tmp_path):
        assert [a["title"] for a in get_announcements(query="quiz", unread=True)] == ["Quiz 6"]
        assert len(get_announcements(query="  #! ")) == 2
