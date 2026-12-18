"""The widget tree of the Activities page in each of its states (types, texts, CSS classes,
order), against a pattern the page drew before the activity journal existed
(tests/data/activities_page_tree.json). Not answered and after a no, the journal adds its card
or its line and nothing else: nothing of the page as it was may change. After the yes the page
shows what is new since the connection before this one, against a pattern of its own
(tests/data/activities_since_tree.json), and Show All pushes the page as it was. Drawn a second
time in the window it was drawn in (plugged in again, Try Again, the answer changed, another
device, more rows shown, the journal's reading done, new activities), the page is the page a
fresh window draws.
Made-up files only; a folder stands for the device. To draw a pattern again (only on the
commit it comes from, e.g. after an update of libadwaita changed its inner widgets):
OPENEXPRESS_WRITE_PAGE_TREE=1 python3 -m pytest -q -p no:cacheprovider tests/test_activities_page_tree.py
(the page as it was), OPENEXPRESS_WRITE_SINCE_TREE=1 the same (what is new).
"""

import json
import math
import os
import time
import types
from datetime import datetime
from pathlib import Path

import pytest
from conftest import DEVICE_XML
from fakes import (
    FIT_EPOCH,
    FitData,
    FitDefinition,
    descendants,
    fit_activity,
    fit_file,
    in_language,
    journal_activity,
    journal_connection,
    page_window,
    widget_tree,
    window_methods,
)

pytestmark = [pytest.mark.needs_display, pytest.mark.journal_answer]

PATTERN = Path(__file__).parent / "data" / "activities_page_tree.json"
WRITE = "OPENEXPRESS_WRITE_PAGE_TREE"
SINCE_PATTERN = Path(__file__).parent / "data" / "activities_since_tree.json"
WRITE_SINCE = "OPENEXPRESS_WRITE_SINCE_TREE"
PAGE_METHODS = ["load_activities", "show_activities"]
WARSAW = (624_000_000, 250_000_000)  # a made-up position, in semicircles
UNIT_ID = 1234567890  # the made-up watch of DEVICE_XML
EDGE_ID = 2345678901  # a made-up bike computer
NB = "\u00a0"
STATES = ("loading", "error", "keeps-none", "none", "rows", "more", "only-in-backups",
          "drive", "other-account", "logged-out")


SEEN = datetime(2026, 10, 30, 12, 0)  # the made-up clock: a Friday after A_WEEK
BEFORE = datetime(2026, 10, 27, 9, 0)  # the connection before this one: the 29th is new


def unix(*when) -> int:
    return int(datetime(*when).timestamp())


@pytest.fixture(autouse=True)
def on_a_friday(clock):
    """The window's clock (the words "Since …" and the times told against now) at SEEN."""
    clock.current = SEEN
    return clock


def keep_journal(session, before: datetime | None = BEFORE) -> None:
    """The session's device read into its journal as the window reads it at this connection,
    the reading done; a journal that is not there yet starts with a connection before this one
    at `before` (None: none, the journal's first reading)."""
    from openexpress import activity_journal, history, paths

    where = activity_journal.path(session.device.unit_id)
    if not where.exists() and before is not None:
        where.parent.mkdir(parents=True, exist_ok=True)
        line = activity_journal.connection(before, 0, None, None, "the connection before")
        where.write_text(json.dumps(line) + "\n")
        where.chmod(0o600)
    activity_journal.add(session.device, session.storage, paths.default_backup_dir(), now=SEEN,
                         conn=history.connection_key(session.device, session.storage))
    session.journal_done = True


def kept() -> bool:
    from openexpress import activity_journal

    return activity_journal.answered() is True


def page_tree(section) -> dict:
    """What the page shows: which of its views, the banner, and the groups of its content (the
    status page instead, when it shows one)."""
    shown = section.stack.get_visible_child_name()
    tree = {"shown": shown, "banner": section.banner.get_revealed()}
    if shown == "content":
        tree["groups"] = [widget_tree(g) for g in section.groups]
    else:
        tree["status"] = widget_tree(section.stack.get_visible_child())
    return tree


def write_device(folder: Path, files: dict[str, bytes], xml: str = DEVICE_XML):
    """A folder as a device with these activity files, the newest last: its session."""
    activity = folder / "GARMIN" / "Activity"
    activity.mkdir(parents=True)
    (folder / "GARMIN" / "GarminDevice.xml").write_text(xml)
    for n, (name, data) in enumerate(files.items()):
        (activity / name).write_bytes(data)
        os.utime(activity / name, (1_000 + n, 1_000 + n))
    return session_of(folder)


def session_of(folder: Path):
    """The session of a folder written as a device (write_device)."""
    from openexpress.device.storage import LocalStorage
    from openexpress.device.xmldevice import parse

    storage = LocalStorage(folder)
    return types.SimpleNamespace(device=parse(storage.read("GARMIN/GarminDevice.xml")),
                                 storage=storage, logged_in=True, ownership_error=None,
                                 mass_storage=False, journal_read=False,
                                 unit_info_answer=None)


def write_backup(backups: Path, files: dict[str, bytes]) -> None:
    """A backup of the made-up watch with these activity files."""
    from openexpress.backup import STAMP
    from openexpress.sync import ACTIVITY_TYPE

    folder = backups / str(UNIT_ID) / datetime(2025, 10, 2, 10, 0).strftime(STAMP) / ACTIVITY_TYPE
    folder.mkdir(parents=True)
    for name, data in files.items():
        (folder / name).write_bytes(data)


def run(day: int, **options) -> bytes:
    return fit_activity(unix(2026, 10, day, 7, 0) - FIT_EPOCH, records=2, position=WARSAW,
                        **options)


A_WEEK = {
    "2026-10-24-07-00-00.fit": run(24),
    "2026-10-25-07-00-00.fit": fit_activity(unix(2026, 10, 25, 18, 0) - FIT_EPOCH, sport=10,
                                            distance_cm=None, ascent=None),
    "2026-10-26-07-00-00.fit": run(26, bad_crc=True),
    "notes.fit": b"no FIT file",
    "2026-10-28-07-00-00.fit": run(28, cut=40),
    "2026-10-29-07-00-00.fit": run(29),
}
MORE = {f"2026-09-{n:02}-07-00-00.fit": run(1) for n in range(1, 32)}  # a page and one more
IN_A_BACKUP = {"2025-09-14-09-00-00.fit": fit_activity(unix(2025, 9, 14, 9, 0) - FIT_EPOCH,
                                                       sport=2, records=2, position=WARSAW),
               "2026-10-24-07-00-00.fit": run(24)}


def draw(state: str, folder: Path, backups: Path, monkeypatch):
    """The page in `state`, drawn as the window draws it: the stand-in and the page."""
    from openexpress.device.storage import DeviceError

    win, section = page_window("activities")
    window_methods(win, PAGE_METHODS)
    win.progress = lambda _step: None
    if state == "loading":
        win.session = write_device(folder, A_WEEK)
        section.show("loading")
        return win, section
    files = {"none": {}, "only-in-backups": {}, "more": MORE}
    xml = (DEVICE_XML.replace("<Name>FIT_TYPE_4</Name>", "<Name>FIT_TYPE_999</Name>")
           if state == "keeps-none" else DEVICE_XML)
    win.session = write_device(folder, files.get(state, A_WEEK), xml)
    if state in ("rows", "only-in-backups"):
        write_backup(backups, IN_A_BACKUP)
    if state == "drive":
        win.session.mass_storage = True
    if state == "other-account":
        from openexpress.connect import NotAccountDevice

        win.session.ownership_error = NotAccountDevice("made up: on another account")
    if state == "logged-out":
        win.session.logged_in = False
    if kept():
        from openexpress import activity_journal

        activity_journal.path(UNIT_ID).unlink(missing_ok=True)  # another device's state
        keep_journal(win.session)
    if state == "error":
        def broken(*args, **kwargs):
            raise DeviceError("made up: the device stopped answering")
        monkeypatch.setattr(win.session.storage, "walk_files", broken)
    win.load_activities()
    return win, section


@pytest.fixture
def in_warsaw(monkeypatch):
    """The page's times in one zone wherever the tests run."""
    monkeypatch.setenv("TZ", "Europe/Warsaw")
    time.tzset()
    yield
    monkeypatch.undo()
    time.tzset()


def answer(value) -> None:
    """The answer to the activity journal as settings.json keeps it (None: not answered)."""
    from openexpress.settings import Settings

    s = Settings.load()
    s.activity_journal = value
    s.save()


def draw_all(folder: Path, backups: Path, monkeypatch) -> dict:
    """Every state of the page drawn: {state: its tree}."""
    import shutil

    found = {}
    for state in STATES:
        _win, section = draw(state, folder / state, backups, monkeypatch)
        found[state] = page_tree(section)
        if state in ("rows", "only-in-backups"):
            shutil.rmtree(backups)
    return found


def test_each_state_of_the_page_is_the_pattern(tmp_path, backups, monkeypatch, in_warsaw):
    """The page as it was, drawn as before the journal existed (not answered and after a no it
    is checked against this pattern below)."""
    if os.environ.get(WRITE):
        # Drawn after a no, without the journal's line at the very bottom: the page as the
        # tests below compare it (test_the_journal_adds_its_card_or_its_line_and_nothing_else).
        answer(False)
        drawn = draw_all(tmp_path, backups, monkeypatch)
        for state in STATES:
            if state not in SHOWN_AS_BEFORE:
                *groups, line = drawn[state]["groups"]
                assert texts(line) == LINE, state
                drawn[state]["groups"] = groups
        PATTERN.write_text(json.dumps(drawn, indent=1, ensure_ascii=False) + "\n",
                           encoding="utf-8")
        pytest.fail(f"pattern written ({WRITE}), nothing compared")
    pattern = json.loads(PATTERN.read_text(encoding="utf-8"))
    assert sorted(pattern) == sorted(STATES)


# --- the page of what is new: its own states ---------------------------------------------------

# A record with a position, the elevation, the distance; a session with its sport and sub sport,
# times, distance and ascent; the device's units (user profile: distance, elevation, speed).
RECORD = FitDefinition(1, 20, ((253, 0x86), (0, 0x85), (1, 0x85), (5, 0x86)))
SESSION = FitDefinition(2, 18, ((2, 0x86), (5, 0x00), (6, 0x00), (7, 0x86), (8, 0x86),
                                (9, 0x86), (22, 0x84)))
PROFILE = FitDefinition(3, 3, ((6, 0x00), (13, 0x00), (14, 0x00)))
LOOP = [(math.cos(n / 20 * math.tau) * 1.6, math.sin(n / 20 * math.tau)) for n in range(21)]
ZIGZAG = [(n * 0.4, (n % 2) * 0.6 + n * 0.05) for n in range(12)]
CURVE = [(n * 0.25, math.sin(n / 3) * 0.5) for n in range(24)]


def track(when: datetime, sport: int, sub_sport: int, shape, *, km: float, minutes: int,
          ascent: int | None, statute: bool = False) -> bytes:
    """A made-up activity whose track has `shape` (points in kilometres east and north of
    52°N 21°E), or none for an empty `shape`."""
    start = int(when.timestamp()) - FIT_EPOCH
    def semi(degrees):
        return round(degrees * 2**31 / 180)
    records = [FitData(1, (start + n * 60, semi(52 + y / 111), semi(21 + x / 68), n * 100))
               for n, (x, y) in enumerate(shape)] or [FitData(1, (start, 0x7FFFFFFF,
                                                                  0x7FFFFFFF, 0))]
    units = 1 if statute else 0
    return fit_file(FitDefinition(0, 0, ((0, 0x00), (4, 0x86))), FitData(0, (4, start)),
                    RECORD, *records, SESSION,
                    FitData(2, (start, sport, sub_sport, minutes * 60_000, minutes * 60_000,
                                round(km * 100_000), 0xFFFF if ascent is None else ascent)),
                    PROFILE, FitData(3, (units, units, units)))


SHAPES = {
    "2026-10-28-07-00-00.fit": track(datetime(2026, 10, 28, 7, 0), 1, 3, ZIGZAG, km=21.3,
                                     minutes=171, ascent=640),
    "2026-10-29-07-00-00.fit": track(datetime(2026, 10, 29, 7, 0), 2, 7, CURVE, km=24.8,
                                     minutes=55, ascent=212),
    "2026-10-29-17-00-00.fit": track(datetime(2026, 10, 29, 17, 0), 1, None, LOOP, km=6.9,
                                     minutes=38, ascent=41),
    "2026-10-30-06-00-00.fit": track(datetime(2026, 10, 30, 6, 0), 5, 17, [], km=1.5,
                                     minutes=40, ascent=None),
    "2026-10-30-07-00-00.fit": track(datetime(2026, 10, 30, 7, 0), 10, 20, [], km=0,
                                     minutes=45, ascent=None),
}
MANY = {f"2026-10-{d:02}-{h:02}-00-00.fit": track(datetime(2026, 10, d, h, 0), 1, None, LOOP,
                                                  km=5.0, minutes=30, ascent=20)
        for d in (28, 29) for h in (6, 8, 10, 12)}
SINCE_STATES = ("reading", "started", "many", "shapes", "uploads", "sync-error", "imperial",
                "gap", "year", "year-since", "year-none", "year-statute")


def in_year(name: str, *when: int, **fields) -> dict:
    """A journal's line of a ride of 75 km in 5.5 hours, 900 m up."""
    return journal_activity(f"{name}.fit", datetime(*when), **{
        "sport": 2, "timer_time": 19_800.0, "distance": 75_000.0, "ascent": 900, **fields})


LAST_YEAR = [in_year("last-year", 2025, 11, 2, 8, 0), in_year("new-year-s-eve", 2025, 12, 31, 8)]
# Twelve days in a row in May, eight rides apart and a run; with a ride and the five of SHAPES,
# which the device still holds, 27 in the year.
THIS_YEAR = [*[in_year(f"may-{day}", 2026, 5, day, 8, 0) for day in range(1, 13)],
             *[in_year(f"month-{month}", 2026, month, 20, 8, 0) for month in range(1, 9)],
             in_year("run", 2026, 9, 2, 18, 0, sport=1, distance=3200.0, timer_time=1200.0,
                     ascent=0)]
SEPTEMBER = {"2026-09-20-08-00-00.fit": track(datetime(2026, 9, 20, 8, 0), 2, 7, [], km=75,
                                              minutes=330, ascent=900)}


def keep_year(state: str) -> None:
    """The journal of the made-up watch before this connection, with a year: the line of the
    connection before and its activities."""
    from openexpress import activity_journal

    statute = {"units": {"distance": "statute", "elevation": "statute", "speed": "statute"}}
    lines = {"year": [*LAST_YEAR, *THIS_YEAR], "year-none": LAST_YEAR,
             "year-statute": [{**line, **statute} for line in [*LAST_YEAR, *THIS_YEAR]],
             "year-since": [a for a in THIS_YEAR if a["start"] >= unix(2026, 3, 1)]}[state]
    starts = [line["start"] for line in lines]
    where = activity_journal.path(UNIT_ID)
    where.parent.mkdir(parents=True, exist_ok=True)
    lines = [*lines, journal_connection(BEFORE, "the connection before", min(starts),
                                        max(*starts, unix(2026, 9, 20, 8, 0)))]
    where.write_text("".join(json.dumps(line) + "\n" for line in lines))


def last_sync(errors: list[str]) -> None:
    """The made-up last sync of the watch, after the connection before this one: two uploaded."""
    from openexpress import service

    record = {"time": datetime(2026, 10, 29, 20, 0).timestamp(), "unit_id": UNIT_ID,
              "uploaded": 2, "downloaded": 0, "skipped_known": 0, "rejected": 0,
              "errors": errors, "lines": []}
    where = service.device_last_sync_path(UNIT_ID)
    where.parent.mkdir(parents=True, exist_ok=True)
    where.write_text(json.dumps(record))


def draw_since(state: str, folder: Path):
    """The page of what is new in one of its own states."""
    import shutil

    from openexpress import activity_journal, paths, sync

    win, section = page_window("activities")
    window_methods(win, PAGE_METHODS)
    win.progress = lambda _step: None
    shutil.rmtree(paths.device_dir(UNIT_ID), ignore_errors=True)  # another state's records
    files = {"many": MANY, "reading": A_WEEK, "started": A_WEEK, "gap": A_WEEK}.get(state, SHAPES)
    if state == "imperial":
        files = {name: track(datetime(2026, 10, 29, 7, 0), 1, 3, ZIGZAG, km=21.3, minutes=171,
                             ascent=640, statute=True) for name in list(SHAPES)[:1]}
    if state.startswith("year"):
        files = {} if state in ("year-none", "year-statute") else {**SEPTEMBER, **SHAPES}
    win.session = write_device(folder, files)
    if state == "reading":
        win.session.journal_progress = (3, 10)
    elif state.startswith("year"):
        keep_year(state)
        keep_journal(win.session)
    elif state == "gap":
        where = activity_journal.path(UNIT_ID)
        where.parent.mkdir(parents=True, exist_ok=True)
        line = activity_journal.connection(BEFORE, 9, unix(2026, 9, 1), unix(2026, 10, 1),
                                           "the connection before")
        where.write_text(json.dumps(line) + "\n")
        keep_journal(win.session)
    else:
        keep_journal(win.session, None if state == "started" else BEFORE)
    if state in ("uploads", "sync-error"):
        state_ = sync.SyncState(UNIT_ID)
        state_.mark_completed(sync.ACTIVITY_TYPE, "2026-10-28-07-00-00.fit")
        state_.keep_pending(sync.ACTIVITY_TYPE, "2026-10-29-07-00-00.fit", b"made up")
        state_.save()
        last_sync(["made up: Garmin Connect did not answer"] if state == "sync-error" else [])
    win.load_activities()
    return win, section


def draw_all_since(folder: Path) -> dict:
    return {state: page_tree(draw_since(state, folder / state)[1]) for state in SINCE_STATES}


def test_after_the_yes_each_state_is_its_pattern(tmp_path, backups, monkeypatch, in_warsaw):
    """After the yes, what is new in each state of the device, and in the states of its own
    (tests/data/activities_since_tree.json)."""
    answer(True)
    drawn = {**draw_all(tmp_path, backups, monkeypatch), **draw_all_since(tmp_path / "since")}
    if os.environ.get(WRITE_SINCE):
        SINCE_PATTERN.write_text(json.dumps(drawn, indent=1, ensure_ascii=False) + "\n",
                                 encoding="utf-8")
        pytest.fail(f"pattern written ({WRITE_SINCE}), nothing compared")
    pattern = json.loads(SINCE_PATTERN.read_text(encoding="utf-8"))
    assert sorted(pattern) == sorted((*STATES, *SINCE_STATES))
    for state in (*STATES, *SINCE_STATES):
        assert drawn[state] == pattern[state], state


def texts(tree: dict) -> list[str]:
    """Every text of a tree, in order."""
    found = [tree[k] for k in ("title", "description", "label", "subtitle")
             if isinstance(tree.get(k), str) and tree[k]]
    if tree["type"] == "GtkButton" and tree.get("label"):
        return found  # its label once, not again as the label inside it
    for child in tree.get("children", ()):
        found += texts(child)
    return found


CARD = ["Keep an Activity Journal?",
        ("openExpress can keep a summary and the shape of each activity on this computer, so "
         "that the Activities page shows what is new since the device's last connection and "
         "keeps your activities after the device deletes old files. Nothing is sent anywhere. "
         "You can turn it off or delete it in Preferences."), "Not Now", "Keep a Journal"]
LINE = ["An activity journal shows what is new since the last connection", "Preferences"]
OTHER_ACCOUNT = [("The activity journal is not kept for a device on another Garmin Connect "
                  "account")]
SHOWN_AS_BEFORE = ("loading", "error", "keeps-none")  # no content: nothing added


@pytest.mark.parametrize("value", [None, False])
def test_the_journal_adds_its_card_or_its_line_and_nothing_else(tmp_path, backups, monkeypatch,
                                                                in_warsaw, value):
    """Not answered: the card on top of the page (not for a device that keeps no activities
    nor one on another account); no: the line at the very bottom. Each state's page is
    otherwise the pattern: types, texts, CSS classes and order."""
    answer(value)
    drawn = draw_all(tmp_path, backups, monkeypatch)
    pattern = json.loads(PATTERN.read_text(encoding="utf-8"))
    for state in STATES:
        tree, before = drawn[state], pattern[state]
        if state in SHOWN_AS_BEFORE or (state == "other-account" and value is None):
            assert tree == before, state
            continue
        groups = tree["groups"]
        rest = {k: v for k, v in tree.items() if k != "groups"}
        assert rest == {k: v for k, v in before.items() if k != "groups"}, state
        if value is None:
            assert texts(groups[0]) == CARD, state
            assert groups[1:] == before["groups"], state
        else:
            assert groups[:-1] == before["groups"], state
            assert texts(groups[-1]) == LINE, state


def test_after_the_yes_what_is_new_and_the_page_as_it_was_where_nothing_is(tmp_path, backups,
                                                                           monkeypatch,
                                                                           in_warsaw):
    """After the yes the page shows what is new in each state with activities (their numbers,
    tiles, the earlier ones and Show All); the reading, the page of a device that keeps none
    and the error stay what they were; a device on another account has the page as it was with
    its own line at the very bottom; one without any activity says it has none."""
    answer(True)
    drawn = draw_all(tmp_path, backups, monkeypatch)
    pattern = json.loads(PATTERN.read_text(encoding="utf-8"))
    for state in ("loading", "keeps-none", "none"):
        assert drawn[state] == pattern[state], state
    other = drawn["other-account"]
    assert other["groups"][:-1] == pattern["other-account"]["groups"]
    assert texts(other["groups"][-1]) == OTHER_ACCOUNT
    for state in ("rows", "drive", "logged-out", "error"):
        said = texts({"type": "page", "children": drawn[state]["groups"]})
        assert "1 new activity" in said and "Running" in said, state
    more = texts({"type": "page", "children": drawn["more"]["groups"]})
    assert "No new activities" in more and "30 earlier activities on this device" in more
    assert "Show All" in texts({"type": "page", "children": drawn["rows"]["groups"]})
    error = texts({"type": "page", "children": drawn["error"]["groups"]})
    assert error[:2] == ["made up: the device stopped answering", "Try Again"]
    assert "Show All" not in error
    backup = texts({"type": "page", "children": drawn["only-in-backups"]["groups"]})
    assert "No new activities" in backup and "Latest" in backup


def test_the_pattern_shows_what_each_state_is():
    """The pattern is the page it says: rows, the reading, the error, the page of a device
    that keeps no activities."""
    pattern = json.loads(PATTERN.read_text(encoding="utf-8"))
    assert pattern["loading"]["shown"] == "loading"
    assert pattern["error"]["shown"] == "error"
    assert pattern["keeps-none"]["shown"] == "info"
    for state in ("none", "rows", "more", "only-in-backups", "drive", "other-account",
                  "logged-out"):
        assert pattern[state]["shown"] == "content", state
    rows = json.dumps(pattern["rows"], ensure_ascii=False)
    assert "Unreadable File" in rows and "Backup of" in rows and "Export as GPX…" in rows
    assert "Show 1 More" in json.dumps(pattern["more"], ensure_ascii=False)
    assert "No Activities" in json.dumps(pattern["none"], ensure_ascii=False)
    # The page is the same over USB as a drive, off the account and logged out (no backups).
    assert pattern["drive"] == pattern["other-account"] == pattern["logged-out"]


# --- drawn again in one window ---------------------------------------------------------------

def page_of(session):
    """A fresh window with the Activities page of `session`, drawn: the stand-in and the page."""
    win, section = page_window("activities")
    window_methods(win, [*PAGE_METHODS, "_clear_device_pages"])
    win.progress = lambda _step: None
    win._update_banner = win._update_actions = lambda: None
    win.session = session
    if kept():
        keep_journal(session)
    win.load_activities()
    return win, section


def click(section, words: str) -> None:
    from gi.repository import Gtk

    (found,) = [w for g in section.groups for w in descendants(g)
                if isinstance(w, Gtk.Button) and w.get_label() == words]
    found.emit("clicked")


def says(section, words: str) -> bool:
    return words in json.dumps(page_tree(section), ensure_ascii=False)


@pytest.mark.parametrize("value", [None, False, True])
def test_each_state_drawn_again_in_its_window_is_the_same(tmp_path, backups, monkeypatch,
                                                         in_warsaw, value):
    """Each state drawn a second time in the same window (plugged in again, Try Again, the page
    chosen again): the same tree. The reading itself ("loading") is never drawn twice."""
    import shutil

    answer(value)
    for state in STATES:
        win, section = draw(state, tmp_path / state, backups, monkeypatch)
        first = page_tree(section)
        if state != "loading":
            win.load_activities()
        assert page_tree(section) == first, state
        if state in ("rows", "only-in-backups"):
            shutil.rmtree(backups)


@pytest.mark.parametrize("value", [None, False, True])
def test_a_short_list_then_more_than_a_page(tmp_path, monkeypatch, in_warsaw, value):
    """A week of activities, then more than a page of them on the same device (Refresh): the
    page a fresh window draws, with its Show N More."""
    answer(value)
    folder = tmp_path / "device"
    win, section = page_of(write_device(folder, A_WEEK))
    for n, (name, data) in enumerate(MORE.items()):
        (folder / "GARMIN" / "Activity" / name).write_bytes(data)
        os.utime(folder / "GARMIN" / "Activity" / name, (2_000 + n, 2_000 + n))
    if kept():
        keep_journal(win.session)  # Refresh: the journal reads them too
    win.load_activities()
    _fresh, fresh = page_of(session_of(folder))
    assert page_tree(section) == page_tree(fresh)
    assert says(section, "36 earlier activities on this device" if value else "Show 7 More")


@pytest.mark.parametrize("value", [None, False, True])
def test_one_device_then_another_in_one_window(tmp_path, monkeypatch, in_warsaw, value):
    """A watch with more than a page of activities, unplugged, then a bike computer that is a
    USB drive, also with more than a page: its page is the one a fresh window draws."""
    answer(value)
    win, section = page_of(write_device(tmp_path / "watch", MORE))
    edge = write_device(tmp_path / "edge", {**A_WEEK, **MORE},
                        DEVICE_XML.replace(str(UNIT_ID), str(EDGE_ID)))
    edge.mass_storage = True
    win.session = edge
    win._clear_device_pages()  # what the window does for the device plugged in now
    if kept():
        keep_journal(edge)
    win.load_activities()
    again = session_of(tmp_path / "edge")
    again.mass_storage = True
    _fresh, fresh = page_of(again)
    assert page_tree(section) == page_tree(fresh)
    assert says(section, "36 earlier activities on this device" if value else "Show 7 More")


@pytest.mark.parametrize("first", [False, True])
def test_the_answer_changed_with_the_page_shown(tmp_path, backups, monkeypatch, in_warsaw,
                                                first):
    """No, yes, no, or yes, no, yes, with the page of each state shown (the preferences' switch
    and the card draw it again so; after the yes the journal's reading done draws it again):
    after each the page a fresh window draws."""
    import shutil

    from openexpress.gui.activities_journal import journal_changed

    for state in STATES:
        answer(first)
        shutil.rmtree(backups, ignore_errors=True)
        folder = tmp_path / state / "first"
        win, section = draw(state, folder, backups, monkeypatch)
        for n, value in enumerate((not first, first)):
            answer(value)
            journal_changed(win)
            if value and state != "loading":
                # The reading the yes starts, done (it reads the device's files; the page's
                # listing may fail all the same).
                from openexpress import activity_journal

                activity_journal.path(UNIT_ID).unlink(missing_ok=True)  # another state's
                keep_journal(session_of(folder))
                win.session.journal_done = True
                journal_changed(win)
            shutil.rmtree(backups, ignore_errors=True)
            _fresh, fresh = draw(state, tmp_path / state / str(n), backups, monkeypatch)
            assert page_tree(section) == page_tree(fresh), (state, value)


@pytest.mark.parametrize("value", [None, False])
def test_show_more_clicked_then_drawn_again(tmp_path, monkeypatch, in_warsaw, value):
    """Show N More clicked, then the page drawn again (plugged in again, Try Again): as many
    rows as were shown, the button for the rest and the line where they were."""
    answer(value)
    many = {f"2026-08-{n % 28 + 1:02}-{n // 28:02}-00-00.fit": run(1) for n in range(61)}
    win, section = page_of(write_device(tmp_path / "device", many))
    click(section, "Show 30 More")
    shown = page_tree(section)
    assert says(section, "Show 1 More")
    win.load_activities()
    assert page_tree(section) == shown


# --- the page of what is new, drawn again in one window ------------------------------------------

def test_each_state_of_what_is_new_drawn_again_is_the_same(tmp_path):
    """Each state of its own drawn a second time in the same window (plugged in again, the page
    chosen again): the same tree."""
    answer(True)
    for state in SINCE_STATES:
        win, section = draw_since(state, tmp_path / state)
        first = page_tree(section)
        win.load_activities()
        assert page_tree(section) == first, state


def test_the_reading_tells_its_progress_then_the_page_comes(tmp_path):
    """The journal's first reading: its progress on the page as it goes; once done, the page a
    fresh window draws."""
    from gi.repository import Gtk

    from openexpress.gui import activities_since
    from openexpress.gui.activities_journal import journal_changed

    answer(True)
    win, section = draw_since("reading", tmp_path / "device")
    (bar,) = [w for g in section.groups for w in descendants(g)
              if isinstance(w, Gtk.ProgressBar)]
    assert bar.get_fraction() == pytest.approx(0.3)
    activities_since.progress(win, 7, 10)
    assert bar.get_fraction() == pytest.approx(0.7)
    keep_journal(win.session)  # the reading done
    journal_changed(win)
    assert win.activities_progress is None
    _fresh, fresh = page_of(session_of(tmp_path / "device"))
    assert page_tree(section) == page_tree(fresh)
    assert says(section, "1 new activity")


def test_none_new_then_new_at_the_next_connection(tmp_path, monkeypatch):
    """No new activity since the connection before; at the next connection one more on the
    device, read into the journal: the page a fresh window draws, with it."""
    from openexpress import history

    answer(True)
    folder = tmp_path / "device"
    session = write_device(folder, A_WEEK)
    keep_journal(session, before=datetime(2026, 10, 29, 20, 0))
    win, section = page_of(session)
    assert says(section, "No new activities")
    monkeypatch.setattr(history, "connection_key", lambda device, storage: "the next one")
    (folder / "GARMIN" / "Activity" / "2026-10-30-13-00-00.fit").write_bytes(
        track(datetime(2026, 10, 30, 13, 0), 1, 3, ZIGZAG, km=12.0, minutes=70, ascent=300))
    again = session_of(folder)
    win.session = again
    win._clear_device_pages()
    keep_journal(again)
    win.load_activities()
    _fresh, fresh = page_of(session_of(folder))
    assert page_tree(section) == page_tree(fresh)
    assert says(section, "1 new activity") and says(section, "Trail running")


def navigation(win):
    """The window's navigation with the device view at its root, as the window has it."""
    from gi.repository import Adw, Gtk

    win.navigation = Adw.NavigationView()
    win.device_view = Adw.NavigationPage(title="device", child=Gtk.Box())
    win.navigation.add(win.device_view)
    win.toast = lambda *args, **kwargs: None


def test_show_all_pushes_the_page_as_it_was_and_back(tmp_path, backups, monkeypatch,
                                                      in_warsaw):
    """Show All: the page as it was (its pattern), above the page of what is new; back, the
    page of what is new as it was; drawn again, the same."""
    pattern = json.loads(PATTERN.read_text(encoding="utf-8"))
    answer(True)
    win, section = draw("rows", tmp_path / "rows", backups, monkeypatch)
    navigation(win)
    before = page_tree(section)
    click(section, "Show All")
    page = win.navigation.get_visible_page()
    assert page.get_tag() == "activities-all" and page.get_title() == "Activities"
    assert [widget_tree(g) for g in win.activities_sheet.groups] == pattern["rows"]["groups"]
    win.navigation.pop()
    assert win.navigation.get_visible_page() is win.device_view
    assert page_tree(section) == before
    win.load_activities()
    assert page_tree(section) == before


def test_show_more_on_the_page_of_show_all(tmp_path):
    """More than two pages of activities: Show 30 More on the page Show All pushed adds them
    there; the page of what is new beneath it stays as it was, also drawn again."""
    from gi.repository import Gtk

    answer(True)
    many = {f"2026-08-{n % 28 + 1:02}-{n // 28:02}-00-00.fit": run(1) for n in range(61)}
    win, section = page_of(write_device(tmp_path / "device", many))
    navigation(win)
    before = page_tree(section)
    click(section, "Show All")
    sheet = win.activities_sheet
    (more,) = [w for g in sheet.groups for w in descendants(g)
               if isinstance(w, Gtk.Button) and w.get_label() == "Show 30 More"]
    more.emit("clicked")
    labels = [w.get_label() for g in sheet.groups for w in descendants(g)
              if isinstance(w, Gtk.Button) and w.get_label()]
    assert "Show 1 More" in labels
    assert page_tree(section) == before
    win.load_activities()
    assert page_tree(section) == before


def test_the_page_of_show_all_goes_with_the_device_view(tmp_path, backups, monkeypatch,
                                                       in_warsaw):
    """The device gone or its pages drawn anew: the page Show All pushed goes, as the page of
    an activity does."""
    from openexpress.gui import activity_page

    answer(True)
    win, section = draw("rows", tmp_path / "rows", backups, monkeypatch)
    navigation(win)
    click(section, "Show All")
    activity_page.leave(win)
    assert win.navigation.get_visible_page() is win.device_view


@pytest.mark.parametrize("value", [None, False, True])
def test_after_a_sync_only_the_page_of_what_is_new_is_drawn_again(tmp_path, value):
    """A sync done (the window's, or one seen in last_sync.json): the page of what is new is
    drawn again (what was uploaded); the page as it was is left as it is (its scroll, its rows
    shown)."""
    from openexpress.gui.activities_journal import synced

    answer(value)
    win, section = page_of(write_device(tmp_path / "device", A_WEEK))
    before = list(section.groups)
    synced(win)
    assert (list(section.groups) == before) is (value is not True)


def test_a_listing_that_fails_with_an_empty_journal_says_only_why(tmp_path, monkeypatch):
    """The device's files not listed and nothing in the journal yet: why, and Try Again; no
    heading without numbers."""
    from openexpress.device.storage import DeviceError

    answer(True)
    win, section = page_window("activities")
    window_methods(win, PAGE_METHODS)
    win.progress = lambda _step: None
    win.session = write_device(tmp_path / "device", A_WEEK)
    win.session.journal_done = True

    def broken(*args, **kwargs):
        raise DeviceError("made up: the device stopped answering")
    monkeypatch.setattr(win.session.storage, "walk_files", broken)
    win.load_activities()
    said = texts({"type": "page", "children": page_tree(section)["groups"]})
    assert said == ["made up: the device stopped answering", "Try Again"]


# --- the year ------------------------------------------------------------------------------------

def said(group) -> list[str]:
    """What the labels of a group show, in order, hard spaces as plain ones."""
    from gi.repository import Gtk

    return [w.get_text().replace(NB, " ") for w in descendants(group)
            if isinstance(w, Gtk.Label) and w.get_text()]


def year_shown(section) -> list[list[str]]:
    """What each group of the year's part shows: those between the tiles and the bottom of the
    page, its heading first."""
    shown = [said(g) for g in section.groups]
    first = next((n for n, texts_ in enumerate(shown)
                  if any(" 2026" in t or " since 2026" in t for t in texts_[:1])), None)
    return [] if first is None else [g for g in shown[first:] if "Show All" not in g]


LEGEND = ["Less", "More"]  # of the calendar, without days not known
BOTH = ["2025", "2026"]  # the switch, when the year before has an activity the journal knows
# The records of a year, as their rows show them: the title, the kind and the day, whether it is
# new, the value.
RUN_2026 = ["Longest Run", "Trail running · 2026-10-28", "New", "21.3 km"]
ASCENT_2026 = ["Most Ascent in a Day", "Cycling · 2026-01-20", "900 m"]
RIDE_2026 = ["Longest Ride", "Cycling · 2026-01-20", "75.0 km"]
YEAR_SHOWN = {
    "year": [["27 activities in 2026", *BOTH],
             ["1633 km", "Distance", "121 h", "Time", "19,793 m", "Total Ascent", "12 days",
              "Longest Streak"], LEGEND,
             ["Records in 2026", *RUN_2026, *RIDE_2026, *ASCENT_2026]],
    "year-since": [["25 activities since 2026-03-20",
                    "The activity journal covers this device from 2026-03-20"],
                   ["1483 km", "Distance", "110 h", "Time", "17,993 m", "Total Ascent",
                    "12 days", "Longest Streak"], LEGEND,
                   ["Records in 2026", *RUN_2026,
                    "Longest Ride", "Cycling · 2026-03-20", "75.0 km",
                    "Most Ascent in a Day", "Cycling · 2026-03-20", "900 m"]],
    "year-none": [["No activities in 2026 yet", *BOTH], LEGEND],
    "year-statute": [["21 activities in 2026", *BOTH],
                     ["934.0 mi", "Distance", "110 h", "Time", "59,055 ft", "Total Ascent",
                      "12 days", "Longest Streak"], LEGEND,
                     ["Records in 2026", "Longest Run", "Running · 2026-09-02", "2.0 mi",
                      "Longest Ride", "Cycling · 2026-01-20", "46.6 mi",
                      "Most Ascent in a Day", "Cycling · 2026-01-20", "2953 ft"]],
}


@pytest.mark.parametrize("state", list(YEAR_SHOWN))
def test_the_numbers_of_the_year_under_what_is_new(tmp_path, in_warsaw, state):
    """The heading of the year, its four numbers, its calendar and its records, from the journal
    alone (also with no file on the device any more), in the device's units; last year's
    activities in none of them; no activity yet, the calendar alone."""
    answer(True)
    _win, section = draw_since(state, tmp_path / "device")
    assert year_shown(section) == YEAR_SHOWN[state]


# --- the switch of two years ---------------------------------------------------------------------

YEAR_BEFORE = [["2 activities since 2025-11-02", *BOTH,
                "The activity journal covers this device from 2025-11-02"],
               ["150.0 km", "Distance", "11:00", "Time", "1800 m", "Total Ascent", "1 day",
                "Longest Streak"], LEGEND,
               ["Records in 2025", "Longest Ride", "Cycling · 2025-11-02", "75.0 km",
                "Most Ascent in a Day", "Cycling · 2025-11-02", "900 m"]]


def switches(section) -> dict:
    """The buttons of the switch, by what they say."""
    from gi.repository import Gtk

    return {w.get_label(): w for g in section.groups for w in descendants(g)
            if isinstance(w, Gtk.ToggleButton)}


def choose(section, year: str) -> None:
    switches(section)[year].set_active(True)


def parts(section, count: int = 6) -> list[list[str]]:
    """What the year's part shows, whichever year it is: the groups after the tiles, but the
    bottom of the page."""
    from openexpress.gui.activities_since import Tiles

    tiles = max(n for n, g in enumerate(section.groups)
                if any(isinstance(w, Tiles) for w in descendants(g)))
    return [t for t in (said(g) for g in section.groups[tiles + 1:]) if "Show All" not in t]


def test_the_switch_shows_the_year_before_and_this_one_again(tmp_path, in_warsaw):
    """Digits only, this year chosen; the other one's heading, numbers, calendar and records in
    its place; back, the page as it was."""
    answer(True)
    _win, section = draw_since("year", tmp_path / "device")
    first = page_tree(section)
    assert list(switches(section)) == BOTH
    assert [b.get_active() for b in switches(section).values()] == [False, True]
    choose(section, "2025")
    assert parts(section) == YEAR_BEFORE
    assert [b.get_active() for b in switches(section).values()] == [True, False]
    choose(section, "2026")
    assert parts(section) == YEAR_SHOWN["year"]
    assert page_tree(section) == first


@pytest.mark.parametrize("language, name", [("en", "Year"), ("pl", "Rok")])
def test_the_switch_is_a_group_with_a_name_for_a_screen_reader(tmp_path, in_warsaw, monkeypatch,
                                                               language, name):
    """The buttons say the digits only; what they are of, the group of them says."""
    from gi.repository import Gtk

    told = []
    real = Gtk.Widget.update_property

    def update(widget, properties, values):
        told.append((widget, dict(zip(properties, values, strict=True))))
        return real(widget, properties, values)

    monkeypatch.setattr(Gtk.Widget, "update_property", update, raising=False)
    answer(True)
    with in_language(language):
        _win, section = draw_since("year", tmp_path / "device")
    buttons = list(switches(section).values())
    group = buttons[0].get_parent()
    assert {b.get_parent() for b in buttons} == {group}
    assert group.get_accessible_role() == Gtk.AccessibleRole.GROUP
    assert [said for widget, said in told if widget is group] == [
        {Gtk.AccessibleProperty.LABEL: name}]
    assert [b.get_label() for b in buttons] == BOTH
    assert {b.get_accessible_role() for b in buttons} == {Gtk.AccessibleRole.TOGGLE_BUTTON}


def test_the_switch_changes_the_year_s_part_alone(tmp_path, in_warsaw, monkeypatch):
    """What is new above it and the bottom of the page stay the widgets they were, the switch
    too (it keeps the focus), and neither the device nor the journal is read."""
    from openexpress import activity_journal

    answer(True)
    win, section = draw_since("year", tmp_path / "device")
    before = list(section.groups)
    heading = next(n for n, g in enumerate(before) if said(g) == YEAR_SHOWN["year"][0])
    pressed = switches(section)
    monkeypatch.setattr(activity_journal, "read", lambda where: pytest.fail("read"))
    monkeypatch.setattr(win.session.storage, "walk_files",
                        lambda *args, **kwargs: pytest.fail("listed"))
    choose(section, "2025")
    after = section.groups
    assert after[:heading + 1] == before[:heading + 1] and after[-1] is before[-1]
    assert switches(section) == pressed
    assert said(after[-1])[-1] == "Show All"
    assert [g.get_parent() is not None for g in after] == [True] * len(after)


def test_a_record_of_the_year_before_opens_its_activity(tmp_path, monkeypatch, in_warsaw):
    from openexpress.gui import activity_page

    answer(True)
    _win, section = draw_since("year", tmp_path / "device")
    opened = []
    monkeypatch.setattr(activity_page, "open_from_journal",
                        lambda w, activity: opened.append(activity["file"]["name"]))
    choose(section, "2025")
    for row in record_rows(section):
        row.emit("activated")
    assert opened == ["last-year.fit", "last-year.fit"]


def test_the_year_chosen_stays_when_the_page_is_drawn_again(tmp_path, in_warsaw):
    """After a sync, Refresh or Try Again the year before is still the one shown; a device
    plugged in anew has this one."""
    from openexpress.gui.activities_journal import synced

    answer(True)
    win, section = draw_since("year", tmp_path / "device")
    window_methods(win, [*PAGE_METHODS, "_clear_device_pages"])
    win._update_banner = win._update_actions = lambda: None
    choose(section, "2025")
    win.load_activities()
    assert parts(section) == YEAR_BEFORE
    assert [b.get_active() for b in switches(section).values()] == [True, False]
    synced(win)
    assert parts(section) == YEAR_BEFORE
    win._clear_device_pages()
    win.load_activities()
    assert parts(section) == YEAR_SHOWN["year"]


def test_the_years_of_the_switch_follow_the_calendar(tmp_path, in_warsaw, clock):
    """From the first of January the year gone by and the new one; the year before that one is
    not chosen any more, and is on the page no more."""
    answer(True)
    win, section = draw_since("year", tmp_path / "device")
    choose(section, "2025")
    clock.current = datetime(2027, 1, 9, 12, 0)
    win.load_activities()
    assert list(switches(section)) == ["2026", "2027"]
    assert parts(section) == [["No activities in 2027 yet", "2026", "2027"], LEGEND]
    choose(section, "2026")
    shown = parts(section)
    assert shown[0] == ["27 activities in 2026", "2026", "2027"]
    assert shown[1] == YEAR_SHOWN["year"][1] and shown[2] == LEGEND
    clock.current = datetime(2028, 1, 9, 12, 0)
    win.load_activities()
    assert switches(section) == {}  # no activity in 2027: nothing to switch to
    assert parts(section) == [["No activities in 2028 yet"], LEGEND]


def test_two_years_later_the_switch_has_the_two_last(tmp_path, in_warsaw, clock):
    """Activities of three years: the two last alone."""
    answer(True)
    clock.current = datetime(2028, 3, 1, 12, 0)
    section = only(tmp_path, in_year("a", 2026, 5, 1, 8, 0), in_year("b", 2027, 6, 1, 8, 0),
                   in_year("c", 2028, 2, 1, 8, 0))
    assert list(switches(section)) == ["2027", "2028"]
    assert parts(section)[0] == ["1 activity in 2028", "2027", "2028"]
    choose(section, "2027")
    assert parts(section)[0] == ["1 activity in 2027", "2027", "2028"]


def test_the_year_s_widgets_go_when_the_page_is_drawn_again(tmp_path, in_warsaw):
    """The switch holds the window and the years, never a widget: the heading and the parts of
    the drawing before do not stay, whichever year was chosen."""
    import gc

    from openexpress.gui.activities_calendar import Calendar
    from openexpress.gui.activities_year import YearHeading

    answer(True)
    win, section = draw_since("year", tmp_path / "device")
    choose(section, "2025")
    choose(section, "2026")
    gone = []
    for kind in (YearHeading, Calendar):
        (widget,) = [w for g in section.groups for w in descendants(g) if isinstance(w, kind)]
        widget.weak_ref(lambda name=kind.__name__: gone.append(name))
    del widget
    win.load_activities()
    for _time in range(3):
        gc.collect()
    assert sorted(gone) == ["Calendar", "YearHeading"]


def test_no_switch_without_an_activity_the_journal_knows_in_the_year_before(tmp_path, in_warsaw):
    """Nor with one of a backup older than the device reaches."""
    answer(True)
    _win, section = draw_since("year-since", tmp_path / "since")
    assert switches(section) == {}
    _win, section = draw_since("shapes", tmp_path / "shapes")
    assert switches(section) == {}


def record_rows(section) -> list:
    """The rows of the records, top to bottom."""
    from gi.repository import Adw

    return [w for g in section.groups for w in descendants(g) if isinstance(w, Adw.ActionRow)]


def test_a_record_opens_the_page_of_its_activity(tmp_path, monkeypatch, in_warsaw):
    """Its file on the device: the page from the file, as its tile does; its file gone: the
    page from the journal. Each row is named for a screen reader by all it shows."""
    from gi.repository import Adw, Gtk

    from openexpress.gui import activity_page

    named = []
    real = Adw.ActionRow.update_property

    def update(row, properties, values):
        named.append(dict(zip(properties, values, strict=True)))
        return real(row, properties, values)

    monkeypatch.setattr(Adw.ActionRow, "update_property", update)
    answer(True)
    win, section = draw_since("year", tmp_path / "device")
    files, journal = [], []
    monkeypatch.setattr(activity_page, "open_activity", lambda w, read: files.append(read))
    monkeypatch.setattr(activity_page, "open_from_journal",
                        lambda w, activity: journal.append(activity))
    rows = record_rows(section)
    assert [r.get_title() for r in rows] == ["Longest Run", "Longest Ride",
                                             "Most Ascent in a Day"]
    assert all(r.get_activatable() for r in rows)
    for row in rows:
        row.emit("activated")
    assert [r.activity.name for r in files] == ["2026-10-28-07-00-00.fit"]  # on the device
    assert [a["file"]["name"] for a in journal] == ["month-1.fit", "month-1.fit"]  # gone
    assert [n[Gtk.AccessibleProperty.LABEL].replace(NB, " ") for n in named] == [
        " · ".join(["Longest Run", "21.3 km", "Trail running", "2026-10-28", "New"]),
        " · ".join(["Longest Ride", "75.0 km", "Cycling", "2026-01-20"]),
        " · ".join(["Most Ascent in a Day", "900 m", "Cycling", "2026-01-20"])]


def test_the_records_open_nothing_while_the_files_are_not_listed(tmp_path, monkeypatch,
                                                                 in_warsaw):
    """Whether a file is on the device is not known: rows without an arrow, as the tiles open
    nothing then."""
    from gi.repository import Gtk

    from openexpress.device.storage import DeviceError

    answer(True)
    win, section = draw_since("year", tmp_path / "device")

    def broken(*args, **kwargs):
        raise DeviceError("made up: the device stopped answering")

    def arrows():
        return [w for r in record_rows(section) for w in descendants(r)
                if isinstance(w, Gtk.Image) and w.get_icon_name() == "go-next-symbolic"]
    assert len(arrows()) == 3
    monkeypatch.setattr(win.session.storage, "walk_files", broken)
    win.load_activities()
    rows = record_rows(section)
    assert len(rows) == 3 and not any(r.get_activatable() for r in rows) and arrows() == []


def test_the_icons_of_the_records(tmp_path, in_warsaw):
    """The symbol of the activity's sport in its colour; of the ascent the elevation's."""
    from gi.repository import Gtk

    answer(True)
    _win, section = draw_since("year", tmp_path / "device")
    found = []
    for row in record_rows(section):
        icon = next(w for w in descendants(row) if isinstance(w, Gtk.Image))
        found.append((icon.get_icon_name().rsplit("OpenExpress-", 1)[-1],
                      [c for c in icon.get_css_classes() if c.startswith("oe-sport-")]))
    assert found == [("activities-symbolic", ["oe-sport-foot"]),
                     ("activity-sport-cycling-symbolic", ["oe-sport-cycling"]),
                     ("activity-elevation-symbolic", ["oe-sport-cycling"])]


def only(tmp_path, *lines: dict):
    """The page of a device whose journal holds these activities alone, with none of their
    files on it."""
    from openexpress import activity_journal

    answer(True)
    win, section = page_window("activities")
    window_methods(win, PAGE_METHODS)
    win.progress = lambda _step: None
    win.session = write_device(tmp_path / "device", {})
    starts = [line["start"] for line in lines]
    where = activity_journal.path(UNIT_ID)
    where.parent.mkdir(parents=True, exist_ok=True)
    held = journal_connection(BEFORE, "the connection before", min(starts), max(starts))
    where.write_text("".join(json.dumps(line) + "\n" for line in [*lines, held]))
    keep_journal(win.session)
    win.load_activities()
    return section


def test_no_record_no_row_and_without_any_no_section(tmp_path, in_warsaw):
    """A year of rides without an ascent has one row; one of workouts alone has no section."""
    section = only(tmp_path / "ride", in_year("a", 2026, 5, 1, 8, 0, ascent=None))
    assert year_shown(section)[-1] == ["Records in 2026", "Longest Ride",
                                       "Cycling · 2026-05-01", "75.0 km"]
    section = only(tmp_path / "gym", in_year("b", 2026, 5, 2, 8, 0, sport=10, distance=None,
                                             ascent=None))
    assert year_shown(section)[-1] == LEGEND and record_rows(section) == []


def test_the_ascent_of_several_activities_says_how_many(tmp_path, in_warsaw):
    """Of one, its kind; of more, how many they were; the row opens the one that climbed most."""
    section = only(tmp_path, in_year("a", 2026, 5, 1, 8, 0, sport=17, ascent=400, distance=None),
                   in_year("b", 2026, 5, 1, 15, 0, sport=17, ascent=500, distance=None))
    assert year_shown(section)[-1] == ["Records in 2026", "Most Ascent in a Day",
                                       "2 activities · 2026-05-01", "900 m"]


def test_days_not_known_are_in_the_legend_and_in_a_sentence_of_their_own(tmp_path, in_warsaw):
    """Between the newest activity at the connection before and the oldest the device has now."""
    answer(True)
    _win, section = draw_since("gap", tmp_path / "device")
    assert year_shown(section)[2] == [
        "Not known", *LEGEND,
        ("The device may have deleted activities from 2026-10-02 to 2026-10-23 before "
         "openExpress could record them")]


GENERAL = "Some older activities left the device before openExpress could record them"


def seen_of(section) -> list[str]:
    """What the labels of the page show now, hidden ones left out, hard spaces as plain ones."""
    from gi.repository import Gtk

    def shown(w, group) -> bool:
        while w is not group and w.get_visible():
            w = w.get_parent()
        return w.get_visible()
    return [w.get_text().replace(NB, " ") for g in section.groups for w in descendants(g)
            if isinstance(w, Gtk.Label) and w.get_text() and shown(w, g)]


def of_a_gap(tmp_path, newest: datetime, oldest: datetime, *before: datetime):
    """The page of a device that held `newest` last at its connection before and holds one
    activity of `oldest` now (and six newer), the journal with those of `before` too."""
    from openexpress import activity_journal

    answer(True)
    win, section = page_window("activities")
    window_methods(win, PAGE_METHODS)
    win.progress = lambda _step: None
    name = f"{oldest:%Y-%m-%d-%H-%M-%S}.fit"
    win.session = write_device(tmp_path / "device", {
        name: track(oldest, 2, 7, [], km=50, minutes=120, ascent=300)})
    lines = [in_year(f"before-{n}", *when.timetuple()[:5])
             for n, when in enumerate([*before, newest])]
    where = activity_journal.path(UNIT_ID)
    where.parent.mkdir(parents=True, exist_ok=True)
    held = journal_connection(BEFORE, "the connection before",
                              min(line["start"] for line in lines), lines[-1]["start"])
    where.write_text("".join(json.dumps(line) + "\n" for line in [*lines, held]))
    keep_journal(win.session)
    win.load_activities()
    return win, section


def dated(section) -> list[str]:
    return [t for t in seen_of(section) if t.startswith("The device may have deleted")]


def test_a_gap_the_year_says_with_its_days_is_not_said_a_second_time(tmp_path, in_warsaw):
    """On top nothing of it, under the calendar its sentence; also when the page is drawn
    again."""
    answer(True)
    win, section = draw_since("gap", tmp_path / "device")
    for _time in range(2):
        assert GENERAL not in seen_of(section)
        assert dated(section) == [
            ("The device may have deleted activities from 2026-10-02 to 2026-10-23 before "
             "openExpress could record them")]
        win.load_activities()


def test_a_gap_the_year_says_when_the_files_could_not_be_listed(tmp_path, monkeypatch, in_warsaw):
    from openexpress.device.storage import DeviceError

    answer(True)
    win, section = draw_since("gap", tmp_path / "device")

    def broken(*args, **kwargs):
        raise DeviceError("made up: the device stopped answering")
    monkeypatch.setattr(win.session.storage, "walk_files", broken)
    win.load_activities()
    assert "made up: the device stopped answering" in seen_of(section)
    assert GENERAL not in seen_of(section) and len(dated(section)) == 1


def test_a_gap_of_the_other_year_is_said_on_top_until_that_year_is_shown(tmp_path, in_warsaw):
    """A gap in December, the page in the year after: the general sentence; with the switch on
    the year of the gap, its calendar says it with its days and the general one goes; back, it
    is there again."""
    win, section = of_a_gap(tmp_path, datetime(2025, 12, 5, 9, 0), datetime(2025, 12, 28, 9, 0))
    for chosen in (None, "2025", "2026", "2025"):
        if chosen:
            choose(section, chosen)
        shown_there = chosen == "2025"
        assert (GENERAL in seen_of(section)) is not shown_there, chosen
        assert dated(section) == ([
            ("The device may have deleted activities from 2025-12-06 to 2025-12-27 before "
             "openExpress could record them")] if shown_there else []), chosen
    win.load_activities()  # the year before is still the one chosen
    assert GENERAL not in seen_of(section) and len(dated(section)) == 1


def test_a_gap_without_a_whole_day_between_is_said_on_top(tmp_path, in_warsaw):
    """The calendar has no day to hatch, and no sentence."""
    _win, section = of_a_gap(tmp_path, datetime(2026, 10, 1, 9, 0), datetime(2026, 10, 2, 9, 0))
    assert GENERAL in seen_of(section) and dated(section) == []


def test_a_gap_without_a_year_on_the_page_is_said_on_top(tmp_path, in_warsaw):
    """A device whose clock is not set (its activities are of 1989) has no year."""
    _win, section = of_a_gap(tmp_path, datetime(1990, 1, 1, 9, 0), datetime(1990, 1, 20, 9, 0))
    assert year_shown(section) == []
    assert GENERAL in seen_of(section) and dated(section) == []


def test_another_gap_s_sentence_does_not_hide_the_one_of_this_connection(tmp_path, in_warsaw):
    """The calendar of the year shown says an older gap; the one found at this connection, of
    the other year, is still said on top."""
    from openexpress import activity_journal

    answer(True)
    win, section = of_a_gap(tmp_path, datetime(2025, 12, 5, 9, 0), datetime(2025, 12, 28, 9, 0),
                            datetime(2025, 3, 3, 9, 0))
    where = activity_journal.path(UNIT_ID)
    lines = [json.loads(line) for line in where.read_text().splitlines()]
    # A gap in the spring of 2025, of two connections before; that of December the newest.
    older = [journal_connection(datetime(2025, 4, 1), "a", unix(2025, 3, 3), unix(2025, 3, 3, 9)),
             journal_connection(datetime(2025, 12, 5), "b", unix(2025, 5, 1, 9),
                                unix(2025, 12, 5, 9))]
    lines = [line for line in lines if line["kind"] == "activity"] + older + [
        line for line in lines if line["kind"] == "connection"
        and line.get("conn") != "the connection before"]
    where.write_text("".join(json.dumps(line) + "\n" for line in lines))
    win.load_activities()
    assert GENERAL in seen_of(section)
    choose(section, "2025")
    assert GENERAL not in seen_of(section) and len(dated(section)) == 2


def test_an_older_gap_of_the_year_shown_does_not_stand_for_the_one_of_this_connection(
        tmp_path, in_warsaw):
    """The calendar says a gap of the spring with its days; the one found now has no whole day
    between, so nothing under the calendar says it: the general sentence stays."""
    from openexpress import activity_journal

    win, section = of_a_gap(tmp_path, datetime(2026, 10, 1, 9, 0), datetime(2026, 10, 2, 9, 0),
                            datetime(2026, 3, 3, 9, 0))
    where = activity_journal.path(UNIT_ID)
    lines = [json.loads(line) for line in where.read_text().splitlines()]
    spring = [journal_connection(datetime(2026, 4, 1), "a", unix(2026, 3, 3, 9),
                                 unix(2026, 3, 3, 9)),
              journal_connection(datetime(2026, 10, 1, 12), "b", unix(2026, 5, 1, 9),
                                 unix(2026, 10, 1, 9))]
    lines = [line for line in lines if line["kind"] == "activity"] + spring + [
        line for line in lines if line["kind"] == "connection"
        and line.get("conn") != "the connection before"]
    where.write_text("".join(json.dumps(line) + "\n" for line in lines))
    win.load_activities()
    assert GENERAL in seen_of(section)
    assert dated(section) == [
        ("The device may have deleted activities from 2026-03-04 to 2026-04-30 before "
         "openExpress could record them")]


@pytest.mark.parametrize("listed", [True, False])
def test_at_the_next_connection_the_gap_is_the_year_s_alone(tmp_path, monkeypatch, in_warsaw,
                                                            listed):
    """The device deleted its oldest, which the journal has, by the connection after it: no gap
    at that one, also when the files could not be listed then: no general sentence, and the
    calendar still says the days it does not know."""
    from openexpress import history, since_last
    from openexpress.device.storage import DeviceError

    answer(True)
    win, section = draw_since("gap", tmp_path / "device")
    before = dated(section)
    monkeypatch.setattr(history, "connection_key", lambda device, storage: "the next one")
    min((tmp_path / "device" / "GARMIN" / "Activity").iterdir()).unlink()
    win.session = session_of(tmp_path / "device")
    keep_journal(win.session)
    journal = since_last.journal_of(win.session.device, win.session.storage)
    assert since_last.of_device(win.session.device, win.session.storage, journal, None).gap is None
    if not listed:
        def broken(*args, **kwargs):
            raise DeviceError("made up: the device stopped answering")
        monkeypatch.setattr(win.session.storage, "walk_files", broken)
    win.load_activities()
    assert ("made up: the device stopped answering" in seen_of(section)) is not listed
    assert GENERAL not in seen_of(section)
    assert dated(section) == before and len(before) == 1


def test_the_year_stands_between_the_tiles_and_show_all(tmp_path, in_warsaw):
    from openexpress.gui.activities_since import Tiles

    answer(True)
    _win, section = draw_since("year", tmp_path / "device")
    shown = [said(g) for g in section.groups]
    year = shown.index(["27 activities in 2026", *BOTH])
    tiles = [n for n, g in enumerate(section.groups)
             if any(isinstance(w, Tiles) for w in descendants(g))]
    assert tiles == [year - 1]
    assert [n for n, texts_ in enumerate(shown) if "Show All" in texts_] == [len(shown) - 1]
    assert len(shown) == year + 5  # its heading, numbers, calendar and records, the bottom


def test_the_year_is_the_one_of_today(tmp_path, in_warsaw, clock):
    """On the page of 9 January nothing of the year before is counted."""
    answer(True)
    clock.current = datetime(2027, 1, 9, 12, 0)
    _win, section = draw_since("year", tmp_path / "device")
    shown = [said(g) for g in section.groups]
    assert shown[shown.index(["No activities in 2027 yet", "2026", "2027"]) + 1] == LEGEND
    assert not any("Longest Streak" in texts_ for texts_ in shown)


def test_the_year_also_when_the_device_s_files_could_not_be_listed(tmp_path, monkeypatch,
                                                                   in_warsaw):
    """From the journal all the same, under why and Try Again."""
    from openexpress.device.storage import DeviceError

    answer(True)
    win, section = draw_since("year", tmp_path / "device")

    def broken(*args, **kwargs):
        raise DeviceError("made up: the device stopped answering")
    monkeypatch.setattr(win.session.storage, "walk_files", broken)
    win.load_activities()
    assert said(section.groups[0]) == ["made up: the device stopped answering", "Try Again"]
    assert year_shown(section) == YEAR_SHOWN["year"]


def test_no_year_while_the_journal_is_read_nor_without_a_connection_that_held_any(
        tmp_path, backups, monkeypatch, in_warsaw):
    """The reading shows its progress alone; a device without any activity, its backup's alone
    in the journal, has no year: nothing tells what the device recorded."""
    answer(True)
    _win, section = draw_since("reading", tmp_path / "reading")
    assert year_shown(section) == []
    _win, section = draw("only-in-backups", tmp_path / "backups", backups, monkeypatch)
    assert year_shown(section) == []
    assert not any("Longest Streak" in said(g) for g in section.groups)


@pytest.mark.parametrize("value", [None, False])
def test_without_the_yes_nothing_of_a_year_is_shown_nor_read(tmp_path, in_warsaw, monkeypatch,
                                                             value):
    """Not answered, and after a no: no year on the page though a journal is there, and the
    journal is not read."""
    from openexpress import activity_journal

    answer(True)
    _win, section = draw_since("year", tmp_path / "device")
    assert year_shown(section)
    answer(value)
    read = []
    monkeypatch.setattr(activity_journal, "read",
                        lambda where: read.append(where) or activity_journal.Journal())
    _win.load_activities()
    assert year_shown(section) == [] and read == []


def test_the_journal_is_read_once_for_what_is_new_and_for_the_year(tmp_path, monkeypatch,
                                                                   in_warsaw):
    from openexpress import activity_journal

    answer(True)
    win, section = draw_since("year", tmp_path / "device")
    read, real = [], activity_journal.read
    monkeypatch.setattr(activity_journal, "read", lambda where: read.append(where) or real(where))
    win.load_activities()
    assert year_shown(section) == YEAR_SHOWN["year"]
    assert len(read) == 1


def test_the_log_s_line_of_the_year_has_numbers_only(tmp_path, caplog, in_warsaw):
    import logging

    answer(True)
    with caplog.at_level(logging.INFO, logger="openexpress"):
        draw_since("year", tmp_path / "device")
    lines = [r.getMessage() for r in caplog.records if "the year" in r.getMessage()]
    assert lines == [("activities page: the year: 27 activities on 25 days, a streak of 12, "
                      "0 days not known")]


def test_a_new_activity_at_the_next_connection_is_in_the_year(tmp_path, monkeypatch, in_warsaw):
    """The page drawn again in its window after the next connection: the year a fresh window
    draws, one more in it."""
    from openexpress import history

    answer(True)
    folder = tmp_path / "device"
    win, section = draw_since("year", folder)
    monkeypatch.setattr(history, "connection_key", lambda device, storage: "the next one")
    (folder / "GARMIN" / "Activity" / "2026-10-30-13-00-00.fit").write_bytes(
        track(datetime(2026, 10, 30, 13, 0), 1, 3, ZIGZAG, km=12.0, minutes=70, ascent=300))
    win.session = session_of(folder)
    win._clear_device_pages = lambda: section.clear()
    win._clear_device_pages()
    keep_journal(win.session)
    win.load_activities()
    assert year_shown(section) == [
        ["28 activities in 2026", *BOTH],
        ["1645 km", "Distance", "122 h", "Time", "20,093 m", "Total Ascent", "12 days",
         "Longest Streak"], LEGEND,
        # At the next connection the run of the one before is new no more.
        ["Records in 2026", *[w for w in RUN_2026 if w != "New"], *RIDE_2026, *ASCENT_2026]]
    _fresh, fresh = page_of(session_of(folder))
    assert page_tree(section) == page_tree(fresh)


# --- the bottom of the page and the tiles that open an activity --------------------------------

def test_show_all_only_with_activity_files_on_the_device(tmp_path, backups, monkeypatch,
                                                         in_warsaw):
    """None earlier on the device: no sentence of them; Show All while the device has activity
    files (the list leads to each one's page and GPX), none when only a backup has them."""
    answer(True)
    _win, section = draw_since("many", tmp_path / "many")
    said = texts({"type": "page", "children": page_tree(section)["groups"]})
    assert "Show All" in said and not any("earlier" in t for t in said)
    _win, section = draw("only-in-backups", tmp_path / "backups", backups, monkeypatch)
    said = texts({"type": "page", "children": page_tree(section)["groups"]})
    assert "Show All" not in said and "Latest" in said


def tile_buttons(section):
    from gi.repository import Gtk

    return [w for g in section.groups for w in descendants(g)
            if isinstance(w, Gtk.Button) and w.has_css_class("card")]


def test_a_tile_opens_the_page_of_its_activity(tmp_path, monkeypatch):
    """A click on a tile, or Enter on it, opens the page of its activity as the arrow of its
    row does (its file on the device); the tile is a button named by its kind and day."""
    from gi.repository import GLib, Gtk

    from openexpress.gui import activity_page

    answer(True)
    win, section = page_of(write_device(tmp_path / "device", A_WEEK))
    opened = []
    monkeypatch.setattr(activity_page, "open_activity", lambda w, read: opened.append(read))
    (tile,) = tile_buttons(section)
    assert tile.get_accessible_role() == Gtk.AccessibleRole.BUTTON
    tile.emit("clicked")
    assert [r.activity.name for r in opened] == ["2026-10-29-07-00-00.fit"]
    # Enter on the tile with the focus: the button's own key, which clicks it after its press
    # is shown (a window shown, its main loop turning).
    section.stack.get_root().present()
    tile.grab_focus()
    tile.emit("activate")
    deadline = time.monotonic() + 3
    while len(opened) < 2 and time.monotonic() < deadline:
        GLib.MainContext.default().iteration(False)
    assert [r.activity.name for r in opened] == ["2026-10-29-07-00-00.fit"] * 2
    assert opened[0].activity.source.value == "device"
    assert opened[0].summary.sport == 1
    section.stack.get_root().destroy()


@pytest.mark.parametrize("language", ["en", "pl"])
def test_a_tile_says_its_upload_state_to_a_screen_reader(tmp_path, monkeypatch, in_warsaw,
                                                         language):
    """Its name: its kind, its day and the words of its state; without a state the first two."""
    from gi.repository import Gtk

    said = []
    real = Gtk.Button.update_property

    def update(widget, properties, values):
        said.append(dict(zip(properties, values, strict=True)).get(
            Gtk.AccessibleProperty.LABEL))
        return real(widget, properties, values)

    monkeypatch.setattr(Gtk.Button, "update_property", update, raising=False)
    answer(True)
    uploaded = {"en": "Uploaded", "pl": "Wysłana"}[language]
    waiting = {"en": "Not uploaded yet", "pl": "Jeszcze niewysłana"}[language]
    with in_language(language):
        _win, section = draw_since("uploads", tmp_path / "device")
    names = [str(name).replace(NB, " ") for name in said if name]
    assert tile_buttons(section)
    assert any(name.endswith(f" · {uploaded}") for name in names), names
    assert any(name.endswith(f" · {waiting}") for name in names), names
    del said[:]
    with in_language(language):
        _win, section = draw_since("many", tmp_path / "many")
    names = [str(name).replace(NB, " ") for name in said if name]
    assert len(names) >= 6
    assert not any(uploaded in name or waiting in name for name in names)


def test_back_from_the_page_of_a_tile_and_the_device_unplugged(tmp_path):
    """The page of a tile's activity pushed; back: the page of what is new as it was, also
    drawn again; opened again, the device unplugged: the page goes with the device view."""
    from openexpress.gui import activity_page

    answer(True)
    win, section = page_of(write_device(tmp_path / "device", A_WEEK))
    navigation(win)
    before = page_tree(section)
    (tile,) = tile_buttons(section)
    tile.emit("clicked")
    assert win.navigation.get_visible_page().get_tag() == "activity"
    win.navigation.pop()
    assert page_tree(section) == before
    win.load_activities()
    assert page_tree(section) == before
    (tile,) = tile_buttons(section)
    tile.emit("clicked")
    activity_page.leave(win)  # the device unplugged
    assert win.navigation.get_visible_page() is win.device_view


def gone_from_the_device(tmp_path, files=None):
    """The page of what is new, the journal kept, the newest activity's file gone from the
    device (and no backup has it): its window with the device view, and the page."""
    answer(True)
    folder = tmp_path / "device"
    session = write_device(folder, files or A_WEEK)
    keep_journal(session)
    newest = max(f for f in (folder / "GARMIN" / "Activity").iterdir() if f.name[:4].isdigit())
    newest.unlink()
    win, section = page_of(session_of(folder))
    navigation(win)
    return win, section


def journal_page(win):
    """The modules of the page of an activity from the journal alone, top to bottom, and its
    header bar's buttons."""
    from gi.repository import Adw, Gtk

    from openexpress.gui import activity_overview
    from openexpress.gui.activity_zones import ZoneList

    page = win.navigation.get_visible_page()
    kinds = [(activity_overview.Heading, "heading"), (activity_overview.ShapeCard, "shape"),
             (activity_overview.NumbersCard, "numbers"),
             (activity_overview.ElevationSection, "elevation"), (ZoneList, "heart rate")]
    (clamp,) = [w for w in descendants(page) if isinstance(w, Adw.Clamp)
                and w.get_maximum_size() == 1000]
    found, child = [], clamp.get_child().get_first_child()
    while child is not None:
        name = next((n for kind, n in kinds if isinstance(child, kind)), None)
        found.append(name or child.get_label())
        child = child.get_next_sibling()
    (header,) = [w for w in descendants(page) if isinstance(w, Adw.HeaderBar)]
    buttons = [w for w in descendants(header) if isinstance(w, Gtk.Button)
               and w.get_tooltip_text()]
    return found, buttons


FROM_JOURNAL = ("The file of this activity is no longer on the device or in its backups; this "
                "is what the activity journal kept")


def test_a_tile_whose_file_is_gone_opens_the_page_from_the_journal(tmp_path, caplog):
    """An activity the journal has, whose file the device no longer holds nor a backup: its
    tile, a button too, opens its page from the journal: its heading, where it comes from, its
    shape, numbers and heart rate, no chart, laps, details nor GPX; back, the page of what is
    new as it was. The log has counts only."""
    import logging

    win, section = gone_from_the_device(tmp_path, SHAPES)
    before = page_tree(section)
    tiles = tile_buttons(section)
    assert says(section, "5 new activities") and len(tiles) == 5
    with caplog.at_level(logging.INFO, logger="openexpress.gui.activity_page"):
        tiles[0].emit("clicked")
    page = win.navigation.get_visible_page()
    assert page.get_tag() == "activity-journal" and page.get_title() == "Strength training"
    found, buttons = journal_page(win)
    assert found == ["heading", FROM_JOURNAL, "numbers"] and buttons == []
    said = [r.getMessage() for r in caplog.records if r.name == "openexpress.gui.activity_page"]
    assert said == [("activity page: from the activity journal, 1 numbers, no shape, no "
                     "elevation, no heart rate")]
    win.navigation.pop()
    assert page_tree(section) == before
    assert len(list((tmp_path / "device" / "GARMIN" / "Activity").iterdir())) == 4


def test_a_tile_of_a_listing_that_failed_opens_nothing(tmp_path, monkeypatch):
    """The device's files not listed: whether a tile's file is there is not known, so its tile
    opens nothing (neither its file nor the journal, which would say the file is gone)."""
    from openexpress.device.storage import DeviceError

    answer(True)
    win, section = page_window("activities")
    window_methods(win, PAGE_METHODS)
    win.progress = lambda _step: None
    win.session = write_device(tmp_path / "device", A_WEEK)
    keep_journal(win.session)

    def broken(*args, **kwargs):
        raise DeviceError("made up: the device stopped answering")
    monkeypatch.setattr(win.session.storage, "walk_files", broken)
    win.load_activities()
    assert says(section, "1 new activity") and tile_buttons(section) == []


def test_the_page_from_the_journal_of_an_activity_with_a_track(tmp_path):
    """A run whose file is gone: its numbers, its shape on a grid under them, its heart rate
    when the journal kept one."""
    win, section = gone_from_the_device(tmp_path, {
        "2026-10-28-07-00-00.fit": track(datetime(2026, 10, 28, 7, 0), 1, 3, ZIGZAG, km=21.3,
                                         minutes=171, ascent=640),
        "2026-10-29-07-00-00.fit": track(datetime(2026, 10, 29, 7, 0), 1, 3, LOOP, km=6.9,
                                         minutes=38, ascent=41)})
    tiles = tile_buttons(section)
    tiles[0].emit("clicked")
    found, buttons = journal_page(win)
    assert found == ["heading", FROM_JOURNAL, "numbers", "shape"] and buttons == []


def test_the_page_from_the_journal_goes_with_the_device_and_with_the_journal(tmp_path):
    """The page of an activity from the journal: unplugged, it goes with the device view; the
    journal turned off in Preferences, it goes too (its page is only for the journal kept),
    while the page of a file stays (its new look is for everyone)."""
    from openexpress.gui import activity_page
    from openexpress.gui.activities_journal import journal_changed

    win, section = gone_from_the_device(tmp_path)
    (tile,) = tile_buttons(section)
    tile.emit("clicked")
    activity_page.leave(win)  # the device unplugged
    assert win.navigation.get_visible_page() is win.device_view
    (tile,) = tile_buttons(section)
    tile.emit("clicked")
    assert win.navigation.get_visible_page().get_tag() == "activity-journal"
    answer(False)
    journal_changed(win)
    assert win.navigation.get_visible_page() is win.device_view
    assert says(section, "Show 5 More") or not says(section, "new activit")


def test_the_page_of_a_file_stays_when_the_journal_is_turned_off(tmp_path):
    from openexpress.gui.activities_journal import journal_changed

    answer(True)
    win, section = page_of(write_device(tmp_path / "device", A_WEEK))
    navigation(win)
    (tile,) = tile_buttons(section)
    tile.emit("clicked")
    page = win.navigation.get_visible_page()
    assert page.get_tag() == "activity"
    answer(False)
    journal_changed(win)
    assert win.navigation.get_visible_page() is page


def test_only_the_tile_answers_the_pointer_and_the_focus(tmp_path):
    """The cell of the grid around a tile: as large as the tile, never a background, a frame or
    a focus of its own (the tile itself, a button, shows the pointer and the focus)."""
    from gi.repository import Gtk

    from openexpress.gui import activities_since

    answer(True)
    folder = tmp_path / "device"
    win, section = page_of(write_device(folder, A_WEEK))
    section.stack.get_root().present()
    _iterate_until(lambda: tile_buttons(section) and tile_buttons(section)[0].get_width() > 0)
    (tile,) = tile_buttons(section)
    cell = tile.get_parent()
    assert isinstance(cell, Gtk.FlowBoxChild)
    flow = cell.get_parent()
    assert flow.has_css_class("oe-tiles") and not flow.get_activate_on_single_click()
    assert not cell.get_focusable() and tile.get_focusable()
    assert (cell.get_width(), cell.get_height()) == (tile.get_width(), tile.get_height())
    rule = activities_since.CSS.split("flowbox.oe-tiles > flowboxchild", 1)[1].split("}", 1)[0]
    assert "background: none" in rule and "padding: 0" in rule and "outline: none" in rule
    section.stack.get_root().destroy()


def _iterate_until(done, seconds: float = 3.0) -> None:
    from gi.repository import GLib

    deadline = time.monotonic() + seconds
    while not done() and time.monotonic() < deadline:
        GLib.MainContext.default().iteration(False)
