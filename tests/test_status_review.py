"""The page Device Status checked through its states in the real window, before a trial on a
device: made-up devices shaped like a watch, a bike computer and a test drive, in the narrowest
window and a wide one, in English, Polish and German. tools/status-review.py runs it and gathers a
picture of every state. Besides, the Maps page with a map refused (its folder hidden inside a
seen one) and the device page after it, in English and Polish.

The states: connected; every crash and update shown (Show All); after Copy Crash Logs; after
another file written to the device; after Refresh on the page; after Free Up Space; after the file
of an update removed; not connected, its view and its page from the records, also once its view is
drawn again under it; a device without records; plugged in while its page from the records is
shown; another device opened in the same window; and the page chosen while the window still reads
the device's error logs. In each: nothing said by Adwaita, GTK or GLib as WARNING or CRITICAL; the
window no wider than 360 px at its narrowest; the kinds of file with System as many bytes as the
used space; the legend one column; no subtitle narrower than 160 px; no card or row without a
title; each colour dot level with the first line of its name, in the legend and in Category
Details; the error logs read and the summary the same on the page and in its row; no file of the
folder of dumps that is no dump shown, counted or removed; the window, the command line and the
device log telling the same numbers; a dump that fits the limit of the copies alone but not the
room the others left removed without a copy, and the question saying why; nothing that needs the
device on the page from the records, which stays the view of its device. All devices, files and
sizes are made up."""
import contextlib
import io
import json
import os
import re
import time
import types
from datetime import datetime, timedelta
from pathlib import Path

import pytest
import requests
from conftest import DEVICE_XML, NOON
from fakes import (
    REGION_COMPONENT,
    MapServer,
    busy_words,
    descendants,
    drawn_node,
    gtk_complaints,
    img_header,
    iterate,
    listed_files,
    make_client,
    map_entry,
    map_pauses,
    offered_map,
    offered_update,
    on_screen,
    program_style,
    ptp_opened,
    response,
    rx_answer,
    rx_server,
    seven_days,
    show_remembered,
    turn_until,
    usb_devices,
    wait,
    window_picture,
    xml_with,
)

from openexpress.status import SHOWN_EVENTS

pytestmark = [
    pytest.mark.needs_display,
    pytest.mark.filterwarnings("ignore:'asyncio.*:DeprecationWarning"),
]

# A folder: a picture of every state is written there (tools/status-review.py).
SHOTS = os.environ.get("OPENEXPRESS_REVIEW_SHOTS")
NARROWEST = 360
WIDE = 1000
FONT = "Adwaita Sans 11"
DECORATION = "appmenu:minimize,maximize,close"
SUBTITLE_AT_LEAST = 160
CAPACITY = 1_000_000_000
SYSTEM = 200_000_000  # what the device's own files take besides those listed
COPY_LIMIT = 100_000  # the copies before a removal: a dump larger than this goes without one
NOW = NOON.timestamp()  # of the made-up clock (the fixture clock), which the review goes by

# A file of the folder of dumps that is no dump: never shown, counted or removed.
FOREIGN = ("Garmin/Debug/dump/notes.txt", 50, 1)
# The shapes: files (path, size, age in days), the updates the device did not install (path,
# name, version), whether a test drive, the ages (days) of the crashes its error log holds.
SHAPES = {
    "watch": types.SimpleNamespace(
        unit=3000000101, name="Made-up Watch", drive=False, files=[
            ("Garmin/Activity/A0001.FIT", 4_000, 1),
            ("Garmin/Debug/dump/RAM.zip", 9_100, 1),
            *[(f"Garmin/Debug/dump/RAM_bak{n}.zip", 8_980, 1 + n * 5) for n in range(1, 6)],
            FOREIGN],
        updates=[], crash=(2, 3, 6, 9, 13, 20)),
    "bike": types.SimpleNamespace(
        unit=3000000102, name="Made-up Bike Computer", drive=False, files=[
            ("Garmin/Activity/A0002.FIT", 6_000, 2),
            ("Garmin/Debug/dump/ramdumpC2.zip", 13_300, 3),
            ("Garmin/Debug/dump/ramdump1.zip", 45_800, 60),
            ("Garmin/Debug/dump/ramdump3.zip", 29_500, 61),
            *[(f"Garmin/Debug/ramdump{n}.log", 202_500, 600 + n) for n in range(1, 4)],
            ("Garmin/Debug/ramdump_err1.txt", 40, 600),
            ("Garmin/RemoteSW/006-D0000-00.GCD", 4_100, 5), FOREIGN],
        updates=[("Garmin/RemoteSW/006-D0000-00.GCD", "GPS software", "6.20")], crash=()),
    "drive": types.SimpleNamespace(
        unit=3000000103, name="Made-up Test Drive", drive=True, files=[
            ("Garmin/Debug/dump/RAM.zip", 9_100, 2),
            ("Garmin/Debug/dump/RAM_bak1.zip", 8_980, 15),
            ("Garmin/Debug/dump/RAM_bak2.zip", 8_980, 26),
            # Each fits the copies' limit alone; together with those above they do not: the
            # older one goes without a copy.
            ("Garmin/Debug/dump/RAM_bak3.zip", 60_000, 30),
            ("Garmin/Debug/dump/RAM_bak4.zip", 60_000, 31),
            ("Garmin/Debug/ramdump1.log", 120_000, 640), FOREIGN,
            ("Garmin/Debug/ramdump_err1.txt", 40, 640),
            ("Garmin/SQL/MapRegionGrouping.db", 5_857, 1),
            ("Garmin/RemoteSW/gmaptz.img", 5_827, 1)],
        updates=[("Garmin/SQL/MapRegionGrouping.db", "Map Region Grouping file", "2.31"),
                 ("Garmin/RemoteSW/gmaptz.img", "Time Zone Map", "43.00")], crash=()),
}
OTHER = {"watch": "bike", "bike": "drive", "drive": "watch"}  # opened next in the same window


def crash_entry(age_days: float) -> dict:
    """An entry of an error log as a watch logs it (the shape seen; every value made up)."""
    moment = datetime.fromtimestamp(NOW) - timedelta(days=age_days)
    return {"unit_id": "3999999990", "error_cause": "RTL Trap", "system_version": "23.39",
            "ms_since_epoch": str(int((moment - datetime(1970, 1, 1)).total_seconds() * 1000)),
            "proprietary_info": {"Time": moment.strftime("%Y-%m-%d %H:%M:%S"),
                                 "RTL Error Number": "0x003", "programCounter": "0x10000abc",
                                 "pageStack": "2301"}}


def make_device(root: Path, shape) -> None:
    (root / "Garmin").mkdir(parents=True)
    (root / "Garmin" / "GarminDevice.xml").write_text(
        DEVICE_XML.replace("<Id>1234567890</Id>", f"<Id>{shape.unit}</Id>")
        .replace("Test watch", shape.name))
    for path, size, age in shape.files:
        where = root / path
        where.parent.mkdir(parents=True, exist_ok=True)
        where.write_bytes(bytes([len(path) % 251]) * size)
        os.utime(where, (NOW - age * 86400, NOW - age * 86400))
    if shape.crash:
        (root / "Garmin" / "Debug" / "err_log.bak").write_text(
            json.dumps([crash_entry(age) for age in shape.crash]))


def session_of(root: Path, shape):
    """A session of the made-up device in `root`: over MTP, or a test drive."""
    from openexpress import service
    from openexpress.device.gio_storage import GarminUsb
    from openexpress.device.storage import LocalStorage, UmsStorage
    from openexpress.settings import Settings

    def used(storage) -> int:
        return sum(p.stat().st_size for p in storage.root.rglob("*") if p.is_file())

    class Space:
        """A made-up capacity; the free space what the files and the system leave."""

        def capacity(self):
            return CAPACITY

        def free_space(self):
            return CAPACITY - SYSTEM - used(self)

    class OverMtp(Space, LocalStorage):
        mass_storage = False

        def __init__(self, folder):
            super().__init__(folder)
            self.device_uri = f"mtp://made-up-{shape.unit % 1000}/"
            self.usb = types.SimpleNamespace(bus=1, address=shape.unit % 100, for_testing=False)

    class TestDrive(Space, UmsStorage):
        pass

    if shape.drive:
        usb = GarminUsb("5678", 1, shape.unit % 100, serial="MADE-UP-SERIAL-7", vendor="0781")
        storage = TestDrive(root, root.as_uri() + "/", usb=usb)
    else:
        storage = OverMtp(root)
    # Read as the program reads a device found now: remembered (devices.json) with it.
    device = service.read_device(storage, found_now=True)
    return service.DeviceSession(storage, device, Settings(), make_client(auth=False))


def not_installed(storage, device) -> list:
    """The updates the made-up device did not install whose files it still holds, each with the
    size and time of its file, as freeing.updates_not_installed gives them."""
    from openexpress import freeing, updates

    shape = next(s for s in SHAPES.values() if s.unit == device.unit_id)
    found = [updates.SoftwareUpdate(
        part_number="006-D0000-00", name=name, version=version, severity="Recommended",
        is_primary=False, is_reinstall=False, restart_required=False, device_path=path, url="",
        md5=None, size=(storage.root / path).stat().st_size, order=0, on_device=True)
        for path, name, version in shape.updates if (storage.root / path).exists()]
    for u in found:
        u.listed_file = freeing.listed_file(storage, u)
    return found


@pytest.fixture
def review(monkeypatch, tmp_path, in_the_window, clock):
    """The real window as the program builds it, in the language and width asked for; devices
    "plugged in" (the detection gives their session), questions answered as a click does. Two
    runs give the same pictures: the time is the made-up clock's, dialogs and toasts come
    without their animation, spinners stand still."""
    from gi.repository import Adw, Gtk

    from openexpress import freeing, i18n
    from openexpress.gui import detection, window_tasks
    from openexpress.gui.app import MainWindow

    families = {f.get_name() for f in Gtk.Label().get_pango_context().get_font_map()
                .list_families()}
    if FONT.rsplit(" ", 1)[0] not in families:
        pytest.skip(f"the widths are measured in GNOME's font, {FONT}, not installed here")
    for name in ("_start", "_want_account", "_show_device_picture", "_check_updates_quietly",
                 "_check_maps_quietly", "_load_app_icons", "_fetch_account", "_on_mount_added",
                 "_on_mount_removed", "_remember_geometry"):
        monkeypatch.setattr(MainWindow, name, lambda self, *a, **kw: None)
    monkeypatch.setattr(MainWindow, "_poll_usb", lambda self, clock=None: False)
    monkeypatch.setattr(MainWindow, "_background_enabled", lambda self: False)
    monkeypatch.setattr(freeing, "REMOVED_LIMIT", COPY_LIMIT)
    monkeypatch.setattr(freeing, "updates_not_installed",
                        lambda client, storage, device, fresh=False: (
                            not_installed(storage, device), None))
    plugged = {}
    monkeypatch.setattr(detection, "detect_devices", lambda current_uri=None: plugged["now"])
    asked = []
    real_confirm = window_tasks.confirm

    def confirm(parent, name, heading, body, *answers, **kw):
        dialog = real_confirm(parent, name, heading, body, *answers, **kw)
        asked.append(dialog)
        return dialog

    in_the_window("confirm", confirm)
    if hasattr(Adw, "SpinnerPaintable"):  # libadwaita 1.6
        # A spinner turns with the widget it is given: one never shown keeps it still.
        spinner, hidden = Adw.SpinnerPaintable.new, Gtk.Label()
        monkeypatch.setattr(Adw.SpinnerPaintable, "new", lambda _widget: spinner(hidden))
        in_the_window("new_spinner", lambda: Gtk.Image(paintable=spinner(hidden)))
    settings = Gtk.Settings.get_default()
    changed = {"gtk-font-name": FONT, "gtk-xft-dpi": 96 * 1024,
               "gtk-decoration-layout": DECORATION, "gtk-enable-animations": False}
    windows = []

    def make(language: str, width: int):
        i18n.setup(language)
        for name, value in changed.items():
            settings.set_property(name, value)
        program_style()
        win = MainWindow(None)
        windows.append(win)
        win.set_default_size(width, 900)
        win.present()
        wait(lambda: win.split.get_collapsed() == (width == NARROWEST), "the window's width")
        return types.SimpleNamespace(win=win, plugged=plugged, asked=asked, language=language,
                                     width=width, root=tmp_path)

    try:
        yield make
    finally:
        for win in windows:
            win.destroy()
        for name in changed:
            settings.reset_property(name)
        i18n.setup("en")


# --- what the window does, as the user does it -----------------------------------------------


def plug(r, shape_name: str):
    """The made-up device plugged in (made once in this review), detected and opened."""
    shape = SHAPES[shape_name]
    root = r.root / shape_name
    if not root.exists():
        make_device(root, shape)
    s = session_of(root, shape)
    r.plugged["now"] = s
    r.win.refresh_device()
    wait(lambda: r.win.session is s and not r.win.busy, f"{shape_name} opened")
    wait(lambda: r.win.navigation.get_visible_page() is r.win.device_view, "its view")
    return s


def status_page(r) -> None:
    """Device Status chosen, read as the window reads it: once read with the device free (read
    while the window's own work ran, it says another task runs and is read again after it)."""
    sec = r.win.sections["status"]
    r.win.select_section("status")
    wait(lambda: sec.loaded and not r.win.busy and sec.stack.get_visible_child_name() in
         ("content", "info") and not getattr(r.win.status_facts, "device_busy", False),
         "the page Device Status")


def answer(r, row_title: str) -> None:
    """The button of the row clicked once the user can click it, its question answered "ok"
    (the destructive answer) once the user can give it, the task run and the page read again.
    While the window's own work runs (a reading it starts by itself, after the opening or after
    a question) the button is not available and an answer that starts a task neither."""
    from gi.repository import Adw, Gtk

    sec = r.win.sections["status"]

    def button():
        row = next((w for w in descendants(sec.stack)
                    if isinstance(w, Adw.ActionRow) and w.get_title() == row_title), None)
        found = [w for w in descendants(row) if isinstance(w, Gtk.Button)] if row else []
        return found[0] if len(found) == 1 and found[0].get_sensitive() else None

    before = len(r.asked)
    assert turn_until(lambda: button() is not None, 30), f"{row_title}: its button not available"
    button().emit("clicked")  # no turn of the loop since it was found available
    wait(lambda: len(r.asked) > before, "the question")
    dialog = r.asked[-1]
    shot(r, "question")
    facts = r.win.status_facts
    assert turn_until(lambda: dialog.get_mapped() and dialog.get_response_enabled("ok"), 30), (
        "the answer not available")
    _click_answer(dialog, "ok")
    wait(lambda: r.win.status_facts is not facts and not r.win.busy and
         sec.stack.get_visible_child_name() == "content", "the page read again after it")


def show_all(r, kept: bool = False) -> None:
    """Show All of the page: the button beside the description, or its last row (narrow)."""
    from gi.repository import Adw, Gtk

    from openexpress.i18n import _

    view = r.win.kept_status if kept else r.win
    group = view.status_history
    button = group.get_header_suffix()
    if isinstance(button, Gtk.Button):
        button.emit("clicked")
    else:
        row = next(w for w in view.status_history_rows
                   if isinstance(w, Adw.ActionRow) and w.get_title() == _("Show All"))
        row.emit("activated")
    iterate(0.2)
    assert view.status_show_all and len(view.status_history_rows) >= len(
        view.status_facts.events)


def copy_crash_logs(r, monkeypatch, s) -> None:
    """Copy Crash Logs, its boot log holding a crash the error logs do not (made up)."""
    from gi.repository import Gtk

    from openexpress import diagnostics
    from openexpress.diagnostics import Copied
    from openexpress.i18n import _

    def copied(device, storage, progress=None):
        where = diagnostics.folder(device.unit_id)
        moment = datetime.fromtimestamp(NOW) - timedelta(days=25, hours=5)
        boot = (f"[{moment:%m/%d/%y %H:%M:%S} 123]: RTL Trap detected, errnum: 0x6e5d8003\n"
                .encode())
        files, made = {}, Copied()
        diagnostics._keep_file(where, files, made, diagnostics.CRASH_LOGS[0], boot, None)
        diagnostics._save(where, "crash logs", files, {}, datetime.fromtimestamp(NOW),
                          device.software_version_str)
        made.saved = True
        return made

    monkeypatch.setattr(diagnostics, "copy_crash_logs", copied)
    facts = r.win.status_facts
    sec = r.win.sections["status"]
    name = _("Copy Crash Logs")

    def button():
        # Its button, once the user can click it: not while the window's own work runs.
        return next((w for w in descendants(sec.stack) if isinstance(w, Gtk.Button)
                     and w.get_tooltip_text() == name and w.get_sensitive()), None)

    assert turn_until(lambda: button() is not None, 30), "Copy Crash Logs not available"
    button().emit("clicked")  # no turn of the loop since it was found available
    wait(lambda: r.win.status_facts is not facts and not r.win.busy
         and sec.stack.get_visible_child_name() == "content", "the page after Copy Crash Logs")
    assert len(r.win.status_facts.crashes) == len(facts.crashes) + 1, (
        "the boot log's crash not on the page after Copy Crash Logs")


def write_another_file(r, s) -> None:
    """Another file written to the device in the same session (as a map, a song, an app): the
    page is read again with the space of now."""
    from openexpress.gui.tasks import writes_to_device

    facts = r.win.status_facts
    where = s.storage.root / "Garmin" / "Activity" / "written.FIT"

    def write():
        where.parent.mkdir(parents=True, exist_ok=True)
        where.write_bytes(b"w" * 3_000)

    # Started as the user starts a task (its button not available while the window's own work
    # runs): once the window is free, with no turn of the loop between.
    assert turn_until(lambda: not r.win.busy, 30), "the window not free for another write"
    r.win.run_task("Writing", writes_to_device(write), lambda _result: None)
    sec = r.win.sections["status"]
    wait(lambda: r.win.status_facts is not facts and not r.win.busy
         and sec.stack.get_visible_child_name() == "content" and r.win.status_facts.free
         != facts.free, "the page with the space after another write")


def refresh_on_the_page(r, shape_name: str):
    """Refresh with the page shown: the device opened again, its page read once the error logs
    are read again."""
    shape = SHAPES[shape_name]
    s = session_of(r.root / shape_name, shape)
    r.plugged["now"] = s
    r.win.refresh_device()
    sec = r.win.sections["status"]
    wait(lambda: r.win.session is s and not r.win.busy and sec.loaded
         and sec.stack.get_visible_child_name() in ("content", "info")
         and not getattr(r.win.status_facts, "device_busy", False), "the page refreshed")
    return s


def unplug(r) -> None:
    from openexpress.gui.connected import close_as_unplugged

    close_as_unplugged(r.win)
    wait(lambda: r.win.navigation.get_visible_page() is r.win.start.page, "the start page")


def remembered(r, unit: int, records: bool | None = None) -> None:
    """Its tile on the start page chosen: the view of the device not connected. `records` True
    (the device's page was read here): once its row Device Status shows them, read in the
    background after the view is drawn; False: none shown; None: whichever."""
    from openexpress import known_devices

    show_remembered(r.win, known_devices.load()[unit])
    wait(lambda: r.win.navigation.get_visible_page() is r.win.remembered.page
         and r.win.remembered.status_row.get_visible() == (r.win.kept_status is not None)
         and (records is None or r.win.remembered.status_row.get_visible() == records),
         "the remembered view")


def kept_page(r) -> None:
    r.win.remembered.status_row.emit("activated")
    wait(lambda: r.win.kept_status is not None and r.win.kept_status.page is not None and
         r.win.navigation.get_visible_page() is r.win.kept_status.page, "the page from records")


# --- what every state must hold ---------------------------------------------------------------


def shown_page(r):
    """The page shown: the status page of the device view, the remembered view or the page
    from the records."""
    visible = r.win.navigation.get_visible_page()
    if visible is r.win.device_view:
        return r.win.sections["status"].stack
    return visible.get_child()


def first_line_middle(label, inside) -> float:
    """How far below the top of `inside` the middle of the first line of `label` is."""
    from gi.repository import Graphene

    _ink, line = label.get_layout().get_line_readonly(0).get_pixel_extents()
    _ok, point = label.compute_point(inside, Graphene.Point().init(0, line.height / 2))
    return point.y


def drawn_middle(widget) -> float | None:
    """The middle, from the widget's top, of what it draws: the rows of its pixels that are
    not transparent (a colour dot draws nothing else)."""
    from gi.repository import Gdk, Graphene, Gtk

    w, h = widget.get_width(), widget.get_height()

    def picture():
        snap = Gtk.Snapshot()
        Gtk.WidgetPaintable.new(widget).snapshot(snap, w, h)
        return snap.to_node()

    node = drawn_node(widget, picture, "a colour dot")
    texture = widget.get_native().get_renderer().render_texture(
        node, Graphene.Rect().init(0, 0, w, h))
    downloader = Gdk.TextureDownloader.new(texture)
    downloader.set_format(Gdk.MemoryFormat.R8G8B8A8)
    data, stride = downloader.download_bytes()
    raw = data.get_data()
    painted = [y for y in range(h) if any(raw[y * stride + x * 4 + 3] > 128 for x in range(w))]
    return (painted[0] + painted[-1] + 1) / 2 if painted else None


def check_titles(page, where: str) -> None:
    """No card or row without a title: a row's title, a card's words."""
    from gi.repository import Adw, Gtk

    for row in descendants(page):
        if isinstance(row, Adw.PreferencesRow) and row.get_mapped():
            assert row.get_title(), f"{where}: a row without a title"
        if row.has_css_class("card") and row.get_mapped():
            words = [w.get_label() for w in descendants(row)
                     if isinstance(w, Gtk.Label) and w.get_mapped() and w.get_label()]
            assert words, f"{where}: a card without words"


def check_dots(page, where: str) -> None:
    """Each colour dot level with the first line of its name: in the legend the label beside
    it, in Category Details the title of its row."""
    from gi.repository import Adw, Gtk

    from openexpress.gui.window_tasks import row_label

    for dot in descendants(page):
        if not isinstance(dot, Gtk.DrawingArea) or not dot.get_mapped():
            continue
        row = dot.get_ancestor(Adw.ActionRow)
        if row is not None:
            name = row_label(row, "title")
        elif dot.get_parent() is not None and dot.get_parent().get_parent() is not None \
                and dot.get_parent().get_parent().has_css_class("oe-status-legend"):
            name = dot.get_next_sibling()
        else:
            continue  # the bar
        middle = drawn_middle(dot)
        assert middle is not None, f"{where}: a dot draws nothing"
        level = first_line_middle(name, dot)
        assert abs(middle - level) <= 1.5, (
            f"{where}: the dot of {name.get_label()!r} at {middle:.1f}, its name at {level:.1f}")


def check_said(r, facts, page, where: str) -> None:
    """What the page says of the device: its error logs read (every made-up device's can be),
    its summary the one of its facts, and the same summary in its row as a sentence (the device
    page's, or the remembered view's); no file that is no dump among its dumps."""
    from gi.repository import GLib, Gtk

    from openexpress.gui import words

    assert facts.errors_known, f"{where}: the error logs said not read"
    summary = words.status_summary(facts.crashes, facts.errors_known, facts.free,
                                   facts.capacity, NOON)
    title = summary.title
    titles = [w.get_label() for w in descendants(page)
              if isinstance(w, Gtk.Label) and w.has_css_class("title-3")]
    assert title in titles, f"{where}: the summary {titles}, not {title!r}"
    row = r.win.status_row if facts.connected else r.win.remembered.status_row
    if row is not None and row.get_visible():
        assert (row.get_subtitle() or "").startswith(GLib.markup_escape_text(summary.row)), (
            f"{where}: the row says {row.get_subtitle()!r}, the page {title!r}")
    foreign = FOREIGN[0].rsplit("/", 1)[1]
    assert not any(path.endswith(foreign) for path, _s, _t in facts.dumps or ()), (
        f"{where}: a file that is no dump among the dumps")


def check(r, said, state: str, facts=None) -> None:
    """The hard conditions of the review in this state."""
    from gi.repository import Adw, Gtk

    from openexpress.gui.window_tasks import row_label

    where = f"{state} ({r.language}, {r.width} px)"
    assert said == [], f"{where}: {said}"
    if r.width == NARROWEST:  # a wide window lays out its side panel: it folds when narrower
        narrowest = r.win.get_content().measure(Gtk.Orientation.HORIZONTAL, -1)[0]
        assert narrowest <= NARROWEST, f"{where}: the window needs {narrowest} px"
    page = shown_page(r)
    expanders = [w for w in descendants(page) if isinstance(w, Adw.ExpanderRow)]
    for expander in expanders:  # the details inside measured too
        expander.set_expanded(True)
    iterate(0.2)
    check_titles(page, where)
    check_dots(page, where)
    for row in (w for w in descendants(page) if isinstance(w, Adw.ActionRow)):
        label = row_label(row, "subtitle")
        if label is not None and label.get_label() and row.get_mapped():
            width = label.get_width()
            assert width >= SUBTITLE_AT_LEAST, f"{where}: {row.get_title()!r} subtitle {width}"
    legend = [w for w in descendants(page) if w.has_css_class("oe-status-legend")]
    for box in legend:
        starts = set()
        child = box.get_first_child()
        while child is not None:
            starts.add(round(child.compute_bounds(box)[1].get_x()))
            child = child.get_next_sibling()
        assert len(starts) == 1, f"{where}: the legend in {len(starts)} columns"
    if facts is not None:
        check_said(r, facts, page, where)
        assert "system" in facts.categories, f"{where}: no System"
        assert sum(facts.categories.values()) == facts.capacity - facts.free, (
            f"{where}: the kinds of file are not the used space")
    shot(r, state)
    for expander in expanders:
        expander.set_expanded(False)


def check_kept(r, state: str) -> None:
    """The page from the records: no button that needs the device."""
    from gi.repository import Gtk

    from openexpress.i18n import _, pgettext

    allowed = {pgettext("open the folder of the copies", "Open"), _("Show All")}
    labels = {b.get_label() for b in descendants(shown_page(r))
              if isinstance(b, Gtk.Button) and b.get_label() and b.get_mapped()}
    assert labels <= allowed, f"{state}: {labels - allowed}"


def agree(r, s) -> None:
    """The window, the command line and the device log tell the same numbers."""
    from openexpress import cli, freeing, history

    facts = r.win.status_facts
    older = freeing.older_dumps(facts.dumps) or []
    files = [u for u in facts.not_installed]
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        assert cli.main(["--lang", "en", "diagnostics", "--path", str(s.storage.root),
                         "--free-space"]) == 0
    from openexpress import i18n

    i18n.setup(r.language)
    text = out.getvalue()
    if older:
        assert f"older memory dumps: {len(older)} " in text, text
    else:
        assert "older memory dumps" not in text, text
    assert text.count("update file not installed by the device") == len(files), text
    line = history.read(s.device.unit_id, bool(getattr(s.storage, "test_drive", False))).lines[-1]
    assert line["dumps"]["count"] == len(facts.dumps)
    assert line["dumps"]["bytes"] == sum(size for _p, size, _t in facts.dumps)
    assert line["free"] == facts.free and line["categories"] == facts.categories


def shot(r, state: str) -> None:
    """A picture of the window in this state, when the review gathers them."""
    if not SHOTS:
        return
    iterate(0.2)
    width = "narrow" if r.width == NARROWEST else "wide"
    shape = getattr(r, "shape", "")
    n = getattr(r, "taken", 0) + 1
    r.taken = n
    window_picture(r.win, Path(SHOTS) / f"{shape}-{r.language}-{width}-{n:02d}-{state}.png")


# --- the review -------------------------------------------------------------------------------


@pytest.mark.parametrize("language", ["en", "pl", "de"])
@pytest.mark.parametrize("width", [NARROWEST, WIDE], ids=["360", "wide"])
@pytest.mark.parametrize("shape", list(SHAPES))
def test_the_page_device_status_through_its_states(review, shape, width, language,
                                                   monkeypatch):
    from openexpress import known_devices

    with gtk_complaints(("Adwaita", "Gtk", "GLib", "GLib-GObject")) as said:
        r = review(language, width)
        r.shape = shape
        s = plug(r, shape)
        status_page(r)
        check(r, said, "connected", r.win.status_facts)
        agree(r, s)
        from openexpress.i18n import _

        if len(r.win.status_facts.events) > SHOWN_EVENTS:
            show_all(r)
            check(r, said, "show-all", r.win.status_facts)
        if r.win.status_facts.hidden_logs:
            copy_crash_logs(r, monkeypatch, s)
            check(r, said, "after-copy-crash-logs", r.win.status_facts)
        write_another_file(r, s)
        check(r, said, "after-another-write", r.win.status_facts)
        s = refresh_on_the_page(r, shape)
        check(r, said, "after-refresh-on-the-page", r.win.status_facts)
        agree(r, s)

        plan = r.win.status_facts.dumps_plan
        if plan is not None and plan.older:
            from openexpress import freeing

            answer(r, _("Older Memory Dumps"))
            if any(size <= COPY_LIMIT for _p, size, _t in plan.without_copy):
                # One fits the limit alone, not the room the others left: the question says
                # the copies would not fit in it.
                assert freeing.limit_words() in r.asked[-1].get_body(), r.asked[-1].get_body()
            check(r, said, "after-free-up-space", r.win.status_facts)
            agree(r, s)
        assert (r.root / shape / FOREIGN[0]).exists(), "a file that is no dump was removed"
        for path, name, version in SHAPES[shape].updates[:1]:
            answer(r, _("{name} {version}").format(name=name, version=version))
            assert not (r.root / shape / path).exists(), "the update file was not removed"
            check(r, said, "after-update-file-removed", r.win.status_facts)
            agree(r, s)
        unplug(r)
        check(r, said, "start-page")
        if not SHAPES[shape].drive:  # a test drive's records are its own, not the device's
            remembered(r, SHAPES[shape].unit, records=True)
            assert r.win.remembered.status_row.get_visible()
            check(r, said, "remembered-view")
            kept_page(r)
            check(r, said, "from-the-records", r.win.kept_status.facts)
            check_kept(r, "from-the-records")
            if len(r.win.kept_status.facts.events) > SHOWN_EVENTS:
                show_all(r, kept=True)
            shown = r.win.kept_status.page
            r.win._redraw_remembered()  # the account's list came while the page is shown
            from openexpress.gui.detection import visible_view
            from openexpress.gui.navigation import Page

            assert r.win.kept_status.page is shown and visible_view(r.win).page is Page.REMEMBERED, (
                "the page from the records no longer the view of its device")
            check(r, said, "from-the-records-redrawn", r.win.kept_status.facts)
            kept = r.win.kept_status.facts
            assert kept.dumps_at_last == (len(r.win.status_facts.dumps),
                                          sum(z for _p, z, _t in r.win.status_facts.dumps)), (
                "the records are not those of the device after the removal")
            said_count = _("Counted again after a change, {when}").split("{when}")[0]
            assert kept.recounted and any(
                (w.get_subtitle() or "").startswith(said_count)
                for w in descendants(shown_page(r)) if hasattr(w, "get_subtitle")), (
                "the page from the records does not say it was counted after the removal")
            plug(r, shape)  # plugged in while its page from the records is shown
            status_page(r)
            check(r, said, "plugged-in-while-shown", r.win.status_facts)
            unplug(r)
        known_devices.remember(3000000199, "Made-up Old Watch", "006-B0000-00", "1.00", "mtp")
        remembered(r, 3000000199, records=False)
        assert not r.win.remembered.status_row.get_visible()
        check(r, said, "no-records")
        r.win.navigation.pop_to_page(r.win.start.page)
        wait(lambda: r.win.navigation.get_visible_page() is r.win.start.page, "the start page")
        other = plug(r, OTHER[shape])  # another device in the same window
        status_page(r)
        check(r, said, "another-device", r.win.status_facts)
        assert r.win.status_facts is not None
        agree(r, other)


@pytest.mark.parametrize("shape", list(SHAPES))
def test_the_page_chosen_while_the_error_logs_are_read(review, shape, monkeypatch):
    """Chosen at once, while the window still reads the error logs (seconds on a watch): the
    window stays free and the page says it waits; once read, the page has them."""
    import threading

    from openexpress import diagnostics

    real = diagnostics.at_open
    gate = threading.Event()

    def slow(device, storage):
        gate.wait(10)
        return real(device, storage)

    monkeypatch.setattr(diagnostics, "at_open", slow)
    with gtk_complaints(("Adwaita", "Gtk", "GLib", "GLib-GObject")) as said:
        r = review("en", WIDE)
        r.shape = shape
        s = plug(r, shape)
        sec = r.win.sections["status"]
        r.win.select_section("status")
        iterate(0.3)
        assert not r.win.busy and sec.stack.get_visible_child_name() == "waiting"
        shot(r, "while-the-error-logs-are-read")
        gate.set()
        wait(lambda: sec.loaded and not r.win.busy
             and sec.stack.get_visible_child_name() in ("content", "info"), "the page")
        check(r, said, "after-the-reading", r.win.status_facts)
        agree(r, s)


def test_while_the_page_waits_for_the_error_logs_the_bar_says_they_are_read(review, monkeypatch):
    """The page waits for the window's reading of the error logs: the bar at the bottom names that
    reading, and says not to unplug the device, until it ends."""
    from openexpress import diagnostics

    errors_read = _held(monkeypatch, diagnostics, "at_open")
    r = review("en", WIDE)
    plug(r, "bike")
    sec = r.win.sections["status"]
    assert turn_until(lambda: errors_read.entered.is_set() and not r.win.busy, 30)
    r.win.select_section("status")
    assert turn_until(lambda: sec.stack.get_visible_child_name() == "waiting", 30)
    assert r.win.action_bar.get_reveal_child(), "no bar at the bottom"
    assert r.win.progress_label.get_text() == "Reading the Error Logs…"
    assert r.win.unplug_label.get_visible(), "nothing says not to unplug the device"
    errors_read.set()
    assert turn_until(lambda: sec.loaded and not r.win.busy
                      and sec.stack.get_visible_child_name() == "content", 30), "the page"
    assert not r.win.action_bar.get_reveal_child()


def test_a_task_takes_the_bar_from_the_reading_of_the_error_logs_until_it_ends(review,
                                                                               monkeypatch):
    """A task started while the error logs are read: the bar names the task, then, once it ends,
    the reading that still goes on."""
    import threading

    from openexpress import diagnostics

    errors_read = _held(monkeypatch, diagnostics, "at_open")
    r = review("en", WIDE)
    plug(r, "bike")

    def said():
        return r.win.progress_label.get_text() if r.win.action_bar.get_reveal_child() else None

    assert turn_until(lambda: errors_read.entered.is_set() and not r.win.busy, 30)
    assert said() == "Reading the Error Logs…"
    synced = threading.Event()
    r.win.run_task("Syncing…", lambda: synced.wait(60))
    assert said() == "Syncing…"
    synced.set()
    assert turn_until(lambda: not r.win.busy, 30)
    assert said() == "Reading the Error Logs…"
    errors_read.set()
    assert turn_until(lambda: said() is None, 30)


def test_the_bar_does_not_name_the_reading_of_a_device_unplugged(review, monkeypatch):
    """The device unplugged while its error logs are read: the bar goes at once."""
    from openexpress import diagnostics
    from openexpress.gui import connected

    errors_read = _held(monkeypatch, diagnostics, "at_open")
    r = review("en", WIDE)
    plug(r, "bike")
    assert turn_until(lambda: errors_read.entered.is_set() and not r.win.busy, 30)
    assert r.win.action_bar.get_reveal_child()
    connected.close_as_unplugged(r.win)
    assert not r.win.action_bar.get_reveal_child()
    errors_read.set()


@pytest.mark.parametrize("language", ["en", "pl"])
@pytest.mark.parametrize("width", [NARROWEST, WIDE], ids=["360", "wide"])
@pytest.mark.parametrize("shape", list(SHAPES))
def test_the_page_chosen_while_another_task_runs(review, shape, width, language):
    """Chosen while another task (a sync) runs: the page at once from what needs
    nothing of the device, under its banner, with no button that needs the device; once the task
    ends, the page read in full."""
    import threading

    from gi.repository import Gtk

    from openexpress.i18n import _, pgettext

    gate = threading.Event()
    with gtk_complaints(("Adwaita", "Gtk", "GLib", "GLib-GObject")) as said:
        r = review(language, width)
        r.shape = shape
        s = plug(r, shape)
        sec = r.win.sections["status"]
        # As the user starts one: once the window's own work after the opening is done, with no
        # turn of the loop between.
        assert turn_until(lambda: not r.win.busy, 30), "the window not free for another task"
        r.win.run_task("Syncing…", lambda: gate.wait(10), lambda _result: None)
        wait(lambda: r.win.busy, "the task")
        r.win.select_section("status")
        wait(lambda: sec.loaded and sec.stack.get_visible_child_name() in ("content", "info"),
             "the page while the task runs")
        facts = r.win.status_facts
        assert facts.device_busy and r.win.busy
        if facts.has_diagnostics:
            assert sec.banner.get_revealed(), "no banner while the task runs"
        allowed = {pgettext("open the folder of the copies", "Open"), _("Show All"),
                   _("Report…")}
        labels = {b.get_label() for b in descendants(shown_page(r))
                  if isinstance(b, Gtk.Button) and b.get_label() and b.get_mapped()}
        assert labels <= allowed, f"a button that needs the device: {labels - allowed}"
        check(r, said, "while-another-task-runs", facts)
        gate.set()
        wait(lambda: not r.win.busy and r.win.status_facts is not facts and sec.loaded
             and sec.stack.get_visible_child_name() in ("content", "info"), "the page after it")
        assert not r.win.status_facts.device_busy and not sec.banner.get_revealed()
        check(r, said, "after-the-task", r.win.status_facts)
        agree(r, s)


def test_the_first_connection_says_the_version_written_within_its_second(review, clock):
    """A watch connected here for the first time, part of a second past noon; its line of the
    device log, written at once, has whole seconds. Its first connection says its version."""
    from gi.repository import Adw

    clock.current += timedelta(milliseconds=400)
    r = review("en", WIDE)
    s = plug(r, "watch")
    status_page(r)
    said = [row.get_subtitle() for row in descendants(shown_page(r))
            if isinstance(row, Adw.ActionRow) and row.get_title() == "First Connected Here"]
    assert said == [f"2026-10-21 12:00\u00a0· software {s.device.software_version_str}"]


# --- the Maps page: a map refused -------------------------------------------------------------

# The made-up watch names Garmin/RegionMaps for its own files (REGION_COMPONENT) and its listing
# does not show it, so the device hides it inside Garmin.
REFUSED_MAP = "Made-up Region"


def _refused_map() -> dict:
    return map_entry(REFUSED_MAP, "Garmin/RegionMaps/D0000001A.img", size=4_000_000)


@pytest.mark.parametrize("language", ["en", "pl"])
@pytest.mark.parametrize("width", [NARROWEST, WIDE], ids=["360", "wide"])
def test_the_maps_page_says_why_a_map_into_a_folder_hidden_inside_is_refused(review, width,
                                                                             language,
                                                                             monkeypatch):
    """The map's row says why in place of the button, the words of the refusal; the device
    page after it. Pictures: shape "maps" in the review."""
    from gi.repository import Adw, Gtk

    from openexpress import maps

    monkeypatch.setattr(maps, "check", lambda client, device, ask=None, country=None:
                        maps.read_maps({"maps": [_refused_map()]}))
    with gtk_complaints(("Adwaita", "Gtk", "GLib", "GLib-GObject")) as said:
        r = review(language, width)
        r.shape = "maps"
        shape = SHAPES["watch"]
        root = r.root / "maps"
        make_device(root, shape)
        xml_with(root, REGION_COMPONENT, folder="Garmin")
        s = session_of(root, shape)
        r.plugged["now"] = s
        r.win.refresh_device()
        wait(lambda: r.win.session is s and not r.win.busy, "the watch opened")
        sec = r.win.sections["maps"]
        r.win.select_section("maps")
        wait(lambda: sec.loaded and not r.win.busy
             and sec.stack.get_visible_child_name() == "content", "the page Maps")
        iterate(0.2)
        (row,) = [w for w in descendants(sec.stack)
                  if isinstance(w, Adw.ActionRow) and w.get_title() == REFUSED_MAP]
        assert row.get_subtitle().endswith(
            "\n" + maps.not_installed_hidden_inside("Garmin/RegionMaps"))
        assert not [w for w in descendants(row) if isinstance(w, Gtk.Button)]
        assert said == [], said
        if r.width == NARROWEST:
            narrowest = r.win.get_content().measure(Gtk.Orientation.HORIZONTAL, -1)[0]
            assert narrowest <= NARROWEST, f"the window needs {narrowest} px"
        shot(r, "map-refused")
        r.win.select_section("watch")
        wait(lambda: r.win.sections["watch"].loaded and not r.win.busy, "the device page")
        shot(r, "device-page")
        assert said == [], said


# The watch's voice prompts in Garmin/Prompts, a folder its GarminDevice.xml names and the file
# manager does not show: only its own USB session sees them.
PROMPT_COMPONENT = """  <UpdateFile><PartNumber>006-D0001-00</PartNumber><Version><Major>2</Major>
   <Minor>12</Minor></Version><Path>Garmin/Prompts</Path><FileName>prompt_bundle.hvm</FileName>
  </UpdateFile>
"""
PROMPTS = b"made-up voice prompts " * 400
PROMPTS_NAME = "Made-up Voice Prompts"


def _prompts_offered() -> dict:
    return {"updates": [offered_update("006-D0001-00", PROMPTS_NAME, "Garmin\\Prompts",
                                       "prompt_bundle.hvm", PROMPTS)]}


@pytest.mark.parametrize("language", ["en", "pl"])
@pytest.mark.parametrize("width", [NARROWEST, WIDE], ids=["360", "wide"])
def test_the_updates_page_lists_a_hidden_file_on_the_device_with_the_components(review, width,
                                                                               language,
                                                                               monkeypatch):
    """A watch that hides its folder Prompts: read through its own session once it is opened
    (the check of the device page, updates.session_folders), its voice prompts at the size
    offered are on the device, so the page lists them with the components already there, with
    Reinstall, not as an update. Pictures: shape "updates" in the review."""
    from gi.repository import Adw, Gtk
    from ptp_fake import FakeDevice

    from openexpress import hidden_folders
    from openexpress.connect import lower_keys
    from openexpress.gui.app import MainWindow
    from openexpress.gui.device_page import DevicePage

    # The device page's check after the opening, which reads what the file manager does not
    # show (the review leaves it out elsewhere).
    monkeypatch.setattr(MainWindow, "_check_updates_quietly", DevicePage._check_updates_quietly)
    with gtk_complaints(("Adwaita", "Gtk", "GLib", "GLib-GObject")) as said:
        r = review(language, width)
        r.shape = "updates"
        shape = SHAPES["watch"]
        root = r.root / "updates"
        make_device(root, shape)
        xml_with(root, PROMPT_COMPONENT, folder="Garmin")
        fake = FakeDevice()
        fake.add("Garmin/GarminDevice.xml", b"<Device/>")
        fake.add("Garmin/Prompts", hidden=True)
        fake.add("Garmin/Prompts/prompt_bundle.hvm", PROMPTS, hidden=True)
        s = session_of(root, shape)
        s.storage.exclusive_ptp = lambda: ptp_opened(fake)
        answer = lower_keys(_prompts_offered())
        monkeypatch.setattr(s.client, "software_updates",
                            lambda raw, include_reinstalls=False: answer)
        monkeypatch.setattr(s.client, "unit_info", lambda unit_id, part_number: {})
        r.plugged["now"] = s
        r.win.refresh_device()
        wait(lambda: r.win.session is s and not r.win.busy
             and hidden_folders.kept(s.storage) is not None, "the watch opened, Prompts read")
        sec = r.win.sections["updates"]
        r.win.select_section("updates")
        wait(lambda: sec.loaded and not r.win.busy
             and sec.stack.get_visible_child_name() == "content", "the page Updates")
        iterate(0.2)
        (rows,) = [[w for w in descendants(e) if isinstance(w, Adw.ActionRow)
                    and w.get_title() == PROMPTS_NAME]
                   for e in descendants(sec.stack) if isinstance(e, Adw.ExpanderRow)]
        (expander,) = [e for e in descendants(sec.stack) if isinstance(e, Adw.ExpanderRow)]
        expander.set_expanded(True)
        iterate(0.2)
        assert len(rows) == 1
        assert [b.get_label() for b in descendants(rows[0]) if isinstance(b, Gtk.Button)] == [
            {"en": "Reinstall", "pl": "Zainstaluj ponownie"}[language]]
        assert said == [], said
        if r.width == NARROWEST:
            narrowest = r.win.get_content().measure(Gtk.Orientation.HORIZONTAL, -1)[0]
            assert narrowest <= NARROWEST, f"the window needs {narrowest} px"
        shot(r, "hidden-file-on-device")
        assert said == [], said


# --- a watch that takes long to list a folder, and one that stopped responding ------------------

SLOW_LIMIT = 1.0  # the limit of a step in these tests (gio_storage.STALL_S)


@pytest.fixture
def over_gvfs(review, monkeypatch, tmp_path):
    """plug_in(): the made-up watch, its files given by a made-up gvfs (gio_fake.MtpFiles) to the
    program's own storage of a device over MTP, plugged in and opened as the user does it, with
    the check for updates and the poll of USB as they are. Returns the window and its session;
    from its opening on the device answers as `plan` says."""
    from gio_fake import MtpFiles

    from openexpress.device import gio_storage
    from openexpress.gui.app import MainWindow
    from openexpress.gui.detection import DeviceDetection
    from openexpress.gui.device_page import DevicePage

    monkeypatch.setattr(MainWindow, "_check_updates_quietly", DevicePage._check_updates_quietly)
    monkeypatch.setattr(MainWindow, "_poll_usb", DeviceDetection._poll_usb)
    monkeypatch.setattr(gio_storage, "STALL_S", SLOW_LIMIT)
    monkeypatch.setattr(gio_storage, "CANCEL_WAIT_S", 0.1)
    monkeypatch.setattr(gio_storage, "LOOK_AGAIN_S", 0.3)
    monkeypatch.setattr(gio_storage, "find_devices", list)  # nothing of this computer
    usb_devices(monkeypatch, tmp_path / "usb")({"3-1": ("51b4", 3, 14)})
    made = []

    def plug_in(plan, requests=None):
        """`requests`: the count of the watch's USB requests (gio_fake.UsbCount), the test's own;
        None: the system has none."""
        r = review("en", WIDE)
        shape = SHAPES["watch"]
        root = r.root / "slow"
        make_device(root, shape)
        s = session_of(root, shape)
        files = MtpFiles({p.relative_to(root).as_posix(): p.read_bytes() if p.is_file() else None
                          for p in root.rglob("*")},
                         space={"filesystem::free": CAPACITY // 2, "filesystem::size": CAPACITY})
        made.append(files)
        s.storage = gio_storage.GioStorage("mtp://Made_Up_Device/Internal")
        s.storage.root, s.storage.usb = files.file(), gio_storage.GarminUsb("51b4", 3, 14)
        monkeypatch.setattr(s.client, "software_updates",
                            lambda raw, include_reinstalls=False: {})
        opened = MainWindow.show_device

        def show_device(win):
            files.plan = plan
            opened(win)

        monkeypatch.setattr(MainWindow, "show_device", show_device)
        r.plugged["now"] = s
        monkeypatch.setattr(gio_storage, "usb_requests", requests or (lambda usb: None))
        r.win.refresh_device()
        wait(lambda: files.plan is plan, "the watch opened")

        def again():
            """The same watch plugged in again: a new session of it, the one the next detection
            opens."""
            again = session_of(root, shape)
            again.storage = gio_storage.GioStorage("mtp://Made_Up_Device/Internal")
            again.storage.root, again.storage.usb = files.file(), s.storage.usb
            monkeypatch.setattr(again.client, "software_updates",
                                lambda raw, include_reinstalls=False: {})
            r.plugged["now"] = again
            return again

        plug_in.again = again
        return r.win, s

    yield plug_in
    for files in made:
        files.clean()


def test_a_watch_slow_to_list_its_folders_is_not_said_to_have_stopped_responding(over_gvfs):
    """A watch that lists a folder in many seconds, opened: the window reads its diagnostics and
    checks its updates at once, and one of the two waits longer than the limit while the other
    gets its answers. No banner, the device stays open, both readings end."""
    from gio_fake import SlowListings

    plan = SlowListings(SLOW_LIMIT * 0.6, count=2)
    win, s = over_gvfs(plan)
    began = time.monotonic()
    wait(lambda: win.session is not s or (
        s.diagnostics_reading is not None and s.diagnostics_reading.is_set()
        and win._update_check_session is None and s.diagnostics is not None),
        "both readings")
    win._poll_usb()  # as every few seconds: what a work in the background met is said
    assert win.session is s and win._stalled == []
    assert not win.start.banner.get_revealed() and win._banner_kind != "stalled"
    assert win.update_state not in (None, "failed")
    assert plan.listed == plan.count and plan.others  # the two did read at once
    assert time.monotonic() - began > SLOW_LIMIT * 1.2  # and one waited longer than the limit


def test_a_watch_that_answers_nothing_is_said_to_have_stopped_responding(over_gvfs):
    """The same opening with no answer to anything: the banner names the watch once the limit is
    over, not before, and the device is closed."""
    from gio_fake import NoAnswers

    win, s = over_gvfs(NoAnswers())
    began = time.monotonic()

    def said():
        win._poll_usb()
        return win.session is None

    wait(said, "the banner")
    assert time.monotonic() - began >= SLOW_LIMIT - 0.1
    assert s.storage.stalled
    assert win.start.banner.get_revealed()
    assert win.start.banner.get_title() == (
        "The device Made-up Watch stopped responding. Unplug it and plug it in again.")


def test_a_watch_another_program_keeps_busy_is_not_said_to_have_stopped_responding(over_gvfs):
    """Another program copies a large file to the watch just opened: a listing of the window gets
    no answer, nothing of ours does, and the watch's USB requests keep growing. It is answered
    once the count has been looked at twice at the limit. No banner, the device stays open, the
    readings end."""
    import threading

    from gio_fake import HeldListings, UsbCount

    released, requests = threading.Event(), UsbCount()
    win, s = over_gvfs(HeldListings(released, first=True), requests)
    wait(lambda: requests.looks >= 2, "two looks at the count at the limit")
    released.set()
    wait(lambda: win.session is not s or (
        s.diagnostics_reading is not None and s.diagnostics_reading.is_set()
        and win._update_check_session is None and s.diagnostics is not None),
        "both readings")
    win._poll_usb()
    assert win.session is s and win._stalled == [] and not s.storage.stalled
    assert not win.start.banner.get_revealed()


def test_a_watch_whose_requests_stand_still_is_said_to_have_stopped_responding(over_gvfs):
    """No answer to anything, and the count of USB requests standing still: the banner, as without
    the count."""
    from gio_fake import NoAnswers, UsbCount

    win, s = over_gvfs(NoAnswers(), UsbCount(moving=False))

    def said():
        win._poll_usb()
        return win.session is None

    wait(said, "the banner")
    assert s.storage.stalled and win.start.banner.get_revealed()


BUSY = "The device is busy, so this takes longer."


@pytest.mark.parametrize("known", [True, False], ids=["count", "no count"])
def test_a_page_that_waits_says_that_the_device_is_busy_then_the_words_go(over_gvfs, monkeypatch,
                                                                          known):
    """Refresh (F5) while another program keeps the watch busy: the listings wait for the test,
    the count of USB requests grows, and the test's clock gives each look of the page a second.
    The first look takes the count; once the reading has spun five seconds, not before, the words
    are under the title of the page that reads; once the listings are answered, they go. Without
    the count, never."""
    import threading

    from gio_fake import HeldListings, UsbCount

    from openexpress.device import gio_storage
    from openexpress.gui import device_page

    monkeypatch.setattr(gio_storage, "STALL_S", 600.0)  # the limit is not what this is about
    monkeypatch.setattr(device_page, "BUSY_LOOK_MS", 10**8)  # the test looks, as the timer would
    now = [1000.0]
    monkeypatch.setattr(gio_storage, "_clock", lambda: now[0])
    released = threading.Event()
    held = HeldListings(released, holding=False)  # the opening is read at once
    win, s = over_gvfs(held, UsbCount(known=known))
    sec = win.sections["activities"]
    win.select_section("activities")
    wait(lambda: not win.busy and sec.stack.get_visible_child_name() == "content",
         "the page read at the opening")
    held.holding = True
    win.activate_action("win.refresh", None)  # F5: the device and its pages read anew
    wait(lambda: sec.stack.get_visible_child_name() == "loading" and held.given,
         "the page reading, a listing held")
    words = []
    for _second in range(6):
        now[0] += 1.0
        sec._busy_look()
        words.append(busy_words(sec))
    released.set()
    wait(lambda: sec.stack.get_visible_child_name() == "content" and not win.busy,
         "the page read again")
    if not known:
        assert words == [""] * 6
        return
    assert words == [""] * 4 + [BUSY] * 2
    assert busy_words(sec) == ""


def test_the_words_count_from_the_reading_of_the_page_not_from_the_opening(over_gvfs,
                                                                           monkeypatch):
    """Activities is chosen a minute after the watch was opened and reads it, its listings held,
    while the watch is busy: the words come five seconds into this reading, not before."""
    import threading

    from gio_fake import HeldListings, UsbCount

    from openexpress.device import gio_storage
    from openexpress.gui import device_page

    monkeypatch.setattr(gio_storage, "STALL_S", 600.0)  # the limit is not what this is about
    monkeypatch.setattr(device_page, "BUSY_LOOK_MS", 10**8)  # the test looks, as the timer would
    now = [1000.0]
    monkeypatch.setattr(gio_storage, "_clock", lambda: now[0])
    released = threading.Event()
    held = HeldListings(released, holding=False)  # the opening is read at once
    win, s = over_gvfs(held, UsbCount())
    sec = win.sections["activities"]
    wait(lambda: not win.busy and win.session is s, "the opening")
    now[0] += 60.0
    held.holding = True
    win.select_section("activities")
    wait(lambda: sec.stack.get_visible_child_name() == "loading" and held.given,
         "the page reading, a listing held")
    words = []
    for _second in range(6):
        now[0] += 1.0
        sec._busy_look()
        words.append(busy_words(sec))
    released.set()
    wait(lambda: sec.stack.get_visible_child_name() == "content" and not win.busy,
         "the page read")
    assert words == [""] * 4 + [BUSY] * 2


def _held_update_check(monkeypatch, s):
    """The server's answer to the Updates page held: (asked, released), asked set once the
    server is asked, the answer given once the test sets released."""
    import threading

    asked, released = threading.Event(), threading.Event()

    def held(raw, include_reinstalls=False):
        asked.set()
        released.wait(60)
        return {}

    monkeypatch.setattr(s.client, "software_updates", held)
    return asked, released


def test_a_reading_shown_again_has_its_words_and_the_log_says_so(over_gvfs, monkeypatch, caplog):
    """The Activities page reads the watch, its listings held, while the watch's USB requests
    grow (each look a second on the test's clock): the words come and the log says them. Another
    page is chosen, then Activities again while it still reads: the words are under its title at
    once, and the line of its showing says so (the trials judge each showing by its own lines)."""
    import logging
    import threading

    from gio_fake import HeldListings, UsbCount

    from openexpress.device import gio_storage
    from openexpress.gui import device_page

    caplog.set_level(logging.INFO, logger="openexpress.gui.device_page")
    now = [1000.0]
    monkeypatch.setattr(gio_storage, "_clock", lambda: now[0])
    monkeypatch.setattr(device_page, "BUSY_LOOK_MS", 30)
    count = UsbCount()

    def looked_at(usb):
        now[0] += 1.0
        return count(usb)

    listed = threading.Event()
    held = HeldListings(listed, holding=False)
    win, s = over_gvfs(held, looked_at)
    sec = win.sections["activities"]
    wait(lambda: not win.busy and win.session is s, "the opening")
    held.holding = True
    win.select_section("activities")
    wait(lambda: busy_words(sec), "the words under the title of the reading")
    win.select_section("watch")
    wait(lambda: not sec.stack.get_mapped(), "Activities no longer on the screen")
    win.select_section("activities")
    wait(lambda: sec.stack.get_mapped(), "Activities on the screen again")
    words = busy_words(sec)
    listed.set()
    wait(lambda: sec.stack.get_visible_child_name() != "loading" and not win.busy,
         "the page read")
    said = [r.getMessage() for r in caplog.records
            if r.name == "openexpress.gui.device_page"
            and r.getMessage().startswith("activities: ")]
    assert words == BUSY
    assert said == ["activities: a reading is shown",
                    "activities: the device is busy, said under the title of the reading",
                    "activities: a reading is no longer shown",
                    "activities: a reading is shown, the busy words under its title",
                    "activities: a reading is no longer shown"], said


def _tasks(caplog) -> list[str]:
    """The window's tasks begun, in order, by the names the log gives them."""
    return [r.getMessage().removeprefix("task: ") for r in caplog.records
            if r.name == "openexpress.gui.window_tasks" and r.getMessage().startswith("task: ")]


def _behind_the_updates(over_gvfs, monkeypatch, caplog):
    """The made-up watch opened, then the work of the Updates page (not shown) asking the
    server, its answer held: (win, released)."""
    import logging

    caplog.set_level(logging.INFO, logger="openexpress.gui.window_tasks")
    win, s = over_gvfs({}, None)
    wait(lambda: not win.busy and win.session is s, "the opening")
    asked, released = _held_update_check(monkeypatch, s)
    win.load_section("updates")
    wait(asked.is_set, "the work of the Updates page asking the server")
    return win, released


def test_a_page_that_waits_says_only_that_in_the_log(over_gvfs, monkeypatch, caplog):
    """Maps is chosen while the Updates page's work waits for the server: its one line in the log
    says that it waits, none that a reading is on the screen."""
    import logging

    caplog.set_level(logging.INFO, logger="openexpress.gui.device_page")
    win, released = _behind_the_updates(over_gvfs, monkeypatch, caplog)
    sec = win.sections["maps"]
    win.select_section("maps")
    wait(lambda: sec.stack.get_mapped() and sec.stack.get_visible_child_name() == "waiting",
         "Maps waiting on the screen")
    said = [r.getMessage() for r in caplog.records
            if r.name == "openexpress.gui.device_page" and r.getMessage().startswith("maps: ")]
    released.set()
    wait(lambda: "MainWindow.load_maps" in _tasks(caplog) and not win.busy, "Maps read")
    assert said == ["maps: waits for another operation"]


def test_after_a_work_the_page_on_the_screen_is_read_first(over_gvfs, monkeypatch, caplog):
    """Activities, then Maps are chosen while the Updates page's work waits for the server:
    once it ends, Maps, on the screen, is read first, then Activities, which waited longer."""
    win, released = _behind_the_updates(over_gvfs, monkeypatch, caplog)
    win.select_section("activities")
    win.select_section("maps")
    released.set()
    wait(lambda: {"MainWindow.load_maps", "MainWindow.load_activities"} <= set(_tasks(caplog))
         and not win.busy, "both pages read")
    tasks = _tasks(caplog)
    assert tasks[tasks.index("MainWindow.load_updates") + 1:] == [
        "MainWindow.load_maps", "MainWindow.load_activities"], tasks


def test_the_status_page_waits_in_the_same_queue(over_gvfs, monkeypatch, caplog):
    """Activities, then Device Status are chosen while the Updates page's work waits for the
    server: once it ends, Device Status, on the screen, is read in full first, then Activities,
    which waited longer."""
    win, released = _behind_the_updates(over_gvfs, monkeypatch, caplog)
    win.select_section("activities")
    win.select_section("status")
    released.set()
    wait(lambda: {"MainWindow.load_activities", "MainWindow.load_status"} <= set(_tasks(caplog))
         and not win.busy, "both pages read")
    tasks = _tasks(caplog)
    assert tasks[tasks.index("MainWindow.load_updates") + 1:] == [
        "MainWindow.load_status", "MainWindow.load_activities"], tasks


def test_a_page_that_waited_is_not_read_for_the_watch_plugged_in_again(over_gvfs, monkeypatch,
                                                                       caplog):
    """Activities, then Maps are chosen while the Updates page's work waits for the server, and
    the watch is plugged in again meanwhile: once the work ends, it is detected and opened anew
    and Maps, on the screen, is read for it; Activities, which waited, is read only once it is
    chosen again."""
    win, released = _behind_the_updates(over_gvfs, monkeypatch, caplog)
    win.select_section("activities")
    win.select_section("maps")
    over_gvfs.again()
    win.refresh_device()  # as the detection does when the watch comes back
    released.set()
    wait(lambda: _tasks(caplog).count("MainWindow.refresh_device") == 2,
         "the device detected anew")
    wait(lambda: "MainWindow.load_maps" in _tasks(caplog) and not win.busy, "Maps read")
    win.select_section("activities")
    wait(lambda: "MainWindow.load_activities" in _tasks(caplog) and not win.busy,
         "Activities read")
    tasks = _tasks(caplog)
    after = tasks[len(tasks) - 1 - tasks[::-1].index("MainWindow.refresh_device") + 1:]
    assert after == ["MainWindow.load_maps", "MainWindow.load_activities"], tasks


def test_a_page_chosen_while_the_watch_plugged_in_again_is_detected_is_read_for_it(
        over_gvfs, monkeypatch, caplog):
    """Activities waits for the Updates page's work and the watch is plugged in again meanwhile;
    once the work ends the watch is detected anew, its detection held, and Maps is chosen while it
    runs: once the watch is opened, Maps is read for it at once, and Activities, which waited for
    the watch as it was before, is not."""
    import threading

    from openexpress.gui import detection

    win, released = _behind_the_updates(over_gvfs, monkeypatch, caplog)
    win.select_section("activities")
    over_gvfs.again()
    win.refresh_device()  # as the detection does when the watch comes back
    detected, found = threading.Event(), detection.detect_devices
    monkeypatch.setattr(detection, "detect_devices",
                        lambda current_uri=None: detected.wait(60) and found(current_uri))
    released.set()
    wait(lambda: _tasks(caplog).count("MainWindow.refresh_device") == 2,
         "the watch being detected anew")
    win.select_section("maps")
    detected.set()
    wait(lambda: "MainWindow.load_maps" in _tasks(caplog) and not win.busy, "Maps read")
    tasks = _tasks(caplog)
    after = tasks[len(tasks) - 1 - tasks[::-1].index("MainWindow.refresh_device") + 1:]
    assert after == ["MainWindow.load_maps"], tasks


# --- an offer whose file is on the device while the device does not list its component --------

SID_ON_DEVICE = b"a newer map support file, " * 400
SID_OFFERED = b"an older one " * 300


def _labels_of_rows(widget) -> list[str]:
    """The titles of the rows under `widget`."""
    from gi.repository import Adw

    return [w.get_title() for w in descendants(widget) if isinstance(w, Adw.PreferencesRow)]


@pytest.mark.parametrize(("language", "width"), [("en", WIDE), ("pl", NARROWEST)])
def test_an_older_offer_for_a_file_the_device_does_not_list_is_no_update(review, monkeypatch,
                                                                         language, width):
    """The watch leaves a component out of its GarminDevice.xml for a while (its map support
    files, while it checks its maps); its file is on the device in another size, and the server
    offers an older version as if the watch had none. Opened as the user plugs the watch in:
    the row Device Software, the page Updates and, once unplugged, the tile say no update, and
    the file stays."""
    from gi.repository import Gtk

    from openexpress.gui.app import MainWindow
    from openexpress.gui.device_page import DevicePage
    from openexpress.gui.start import update_available
    from openexpress.gui.words import update_state_text

    monkeypatch.setattr(MainWindow, "_check_updates_quietly", DevicePage._check_updates_quietly)
    r = review(language, width)
    shape = SHAPES["watch"]
    root = r.root / "older"
    make_device(root, shape)
    sid = root / "Garmin" / "SID" / "DA69900.sid"
    sid.parent.mkdir(parents=True, exist_ok=True)
    sid.write_bytes(SID_ON_DEVICE)
    s = session_of(root, shape)
    s.client.http.routes.update({
        "unit-info/": response(body={}),
        "device-software/v1/updates": response(body={"updates": [offered_update(
            "006-DA699-00", "Map support file", "Garmin/SID", "DA69900.sid", SID_OFFERED,
            version="2.70")]}),
    })
    r.plugged["now"] = s
    r.win.refresh_device()
    wait(lambda: r.win.session is s and not r.win.busy and r.win.update_state is not None,
         "the watch opened and its check answered")
    assert r.win.update_state == "current", r.win.update_row.get_subtitle()
    assert not r.win.update_chip.get_visible()
    heading, _under = _updates_heading(r)
    assert heading == update_state_text("current")
    assert "Map support file" not in _labels_of_rows(r.win.sections["updates"].stack)
    unplug(r)
    wait(lambda: shape.name in [w.get_label() for w in descendants(r.win.start.page)
                                if isinstance(w, Gtk.Label)], "the watch's tile")
    chips = [w.get_label() for w in descendants(r.win.start.page) if isinstance(w, Gtk.Label)
             and w.has_css_class("oe-chip")]
    assert update_available() not in chips, chips
    assert sid.read_bytes() == SID_ON_DEVICE


# --- an update of components alone, not of the device's software ---------------------------------

MAP_SUPPORT = b"a made-up map support file, " * 300
SENSOR_FIRMWARE = b"made-up sensor firmware " * 200
# The words of one update of a component, of two, and their chip.
COMPONENT_WORDS = {
    "en": ("Component update: Map support file 2.70", "2 component updates available",
           "Component update"),
    "pl": ("Aktualizacja komponentu: Map support file 2.70",
           "Dostępne są 2 aktualizacje komponentów", "Aktualizacja komponentu"),
}


def _map_support() -> dict:
    return offered_update("006-DA699-00", "Map support file", "Garmin/SID", "DA69900.sid",
                          MAP_SUPPORT, version="2.70")


def _sensor() -> dict:
    return offered_update("006-D3443-00", "Sensor firmware", "Garmin/RemoteSW", "SENSOR.GCD",
                          SENSOR_FIRMWARE, version="3.10")


def _offered_to_the_watch(r, monkeypatch, offers: list[dict]):
    """The made-up watch plugged in, Garmin's server offering it `offers` (their files not on the
    device, their components new to it): opened as the user plugs it in, until its check of
    updates has answered."""
    from openexpress.gui.app import MainWindow
    from openexpress.gui.device_page import DevicePage

    monkeypatch.setattr(MainWindow, "_check_updates_quietly", DevicePage._check_updates_quietly)
    shape = SHAPES["watch"]
    root = r.root / "components"
    make_device(root, shape)
    for folder in ("SID", "RemoteSW"):
        (root / "Garmin" / folder).mkdir(exist_ok=True)
    s = session_of(root, shape)
    s.client.http.routes.update({
        "unit-info/": response(body={}),
        "device-software/v1/updates": response(body={"updates": offers}),
    })
    r.plugged["now"] = s
    r.win.refresh_device()
    wait(lambda: r.win.session is s and not r.win.busy and r.win.update_state is not None,
         "the watch opened and its check answered")
    return shape


def _device_page_said(r) -> tuple[str, str | None]:
    """The row Device Software and the chip under the version (None: no chip)."""
    chip = r.win.update_chip
    return r.win.update_row.get_subtitle(), chip.get_label() if chip.get_visible() else None


def _unplugged_tile_chips(r, shape) -> list[str]:
    """The watch unplugged: the chips of its tile on the start page."""
    from gi.repository import Gtk

    unplug(r)
    wait(lambda: shape.name in [w.get_label() for w in descendants(r.win.start.page)
                                if isinstance(w, Gtk.Label)], "the watch's tile")
    return [w.get_label() for w in descendants(r.win.start.page) if isinstance(w, Gtk.Label)
            and w.has_css_class("oe-chip") and w.get_label()]


def _remembered_row(r, shape) -> str:
    """Its tile chosen: the row Device Software of the view of the device not connected."""
    remembered(r, shape.unit)
    return r.win.remembered.update_row.get_subtitle()


def _as_kept_before(unit: int) -> None:
    """devices.json as it was kept before the check of updates said whether one of the updates
    it found is of the device's software: what it found, without that."""
    from openexpress import known_devices

    kept = known_devices.path()
    data = json.loads(kept.read_text())

    def without(value):
        if isinstance(value, dict):
            return {k: without(v) for k, v in value.items()
                    if not (k == "system" and "count" in value)}
        if isinstance(value, list):
            return [without(v) for v in value]
        return value

    kept.write_text(json.dumps(without(data)))
    assert known_devices.load()[unit].update_summary.system is None


@pytest.mark.parametrize(("language", "width"), [("en", WIDE), ("pl", NARROWEST)])
@pytest.mark.parametrize("offered", ["one", "two"])
def test_an_update_of_components_alone_is_said_to_be_of_components(review, monkeypatch,
                                                                    language, width, offered):
    """Garmin's server offers the watch updates of its components, none of its software: the
    row Device Software, the heading of the page Updates, the chip under the version and, once
    unplugged, the tile's chip and the view of the device not connected say so; the page fits
    the narrowest window."""
    one, two, chip = COMPONENT_WORDS[language]
    words = one if offered == "one" else two
    r = review(language, width)
    shape = _offered_to_the_watch(r, monkeypatch, [_map_support()] if offered == "one"
                                  else [_map_support(), _sensor()])
    assert _device_page_said(r) == (words, chip)
    if width == NARROWEST:
        from gi.repository import Gtk

        r.win.select_section("watch")  # folded, the side panel is in front at first
        wait(lambda: r.win.update_row.get_mapped(), "the device page")
        narrowest = r.win.get_content().measure(Gtk.Orientation.HORIZONTAL, -1)[0]
        assert narrowest <= NARROWEST, f"the window needs {narrowest} px"
    assert _updates_heading(r)[0] == words
    assert _unplugged_tile_chips(r, shape) == [chip]
    assert _remembered_row(r, shape).startswith(words + " · ")


@pytest.mark.parametrize("offered", ["one", "two"])
def test_kept_before_without_saying_whether_of_the_software_the_tile_and_the_view_say_an_update(
        review, monkeypatch, offered):
    """What a check kept before it said whether one of its updates is of the device's software:
    the tile's chip and the view of the device not connected say an update, as they did; one
    update is named as the Updates page names it."""
    r = review("en", WIDE)
    shape = _offered_to_the_watch(r, monkeypatch, [_map_support()] if offered == "one"
                                  else [_map_support(), _sensor()])
    _as_kept_before(shape.unit)
    assert _unplugged_tile_chips(r, shape) == ["Update available"]
    words = (COMPONENT_WORDS["en"][0] if offered == "one" else "2 updates available")
    assert _remembered_row(r, shape).startswith(words + " · ")


def test_an_update_of_the_software_with_one_of_a_component_is_an_update(review, monkeypatch):
    r = review("en", WIDE)
    shape = _offered_to_the_watch(r, monkeypatch, [
        offered_update("006-B0000-10", SOFTWARE_NAME, "Garmin", "GUPDATE.GCD", SOFTWARE,
                       version="28.08", primary=True), _map_support()])
    assert _device_page_said(r) == ("2 updates available", "Update available")
    assert _updates_heading(r)[0] == "2 updates available"
    assert _unplugged_tile_chips(r, shape) == ["Update available"]
    assert _remembered_row(r, shape).startswith("2 updates available · ")


# --- a map the server does not see on the device, its file there in another size ---------------

def _maps_offered(r, monkeypatch, on_device: bytes | None) -> dict[str, list[str]]:
    """The made-up watch plugged in with a new map (installationstate 0: its GarminDevice.xml
    does not list it), its file on the device as `on_device` (None: not there), and the page
    Maps chosen as the user chooses it: the rows of the page, each with its buttons."""
    from gi.repository import Adw, Gtk

    shape = SHAPES["watch"]
    root = r.root / "new-map"
    make_device(root, shape)
    if on_device is not None:
        (root / "Garmin" / "Japan.img").write_bytes(on_device)
    s = session_of(root, shape)
    s.client.http.routes.update({
        "unit-info/": response(body={"mapUpdateType": "Universal"}),
        "maps/universal/update": response(body={"maps": [map_entry(
            "Made-up Japan", "Garmin/Japan.img", state=0, size=4)]}),
    })
    r.plugged["now"] = s
    r.win.refresh_device()
    wait(lambda: r.win.session is s and not r.win.busy, "the watch opened")
    sec = r.win.sections["maps"]
    r.win.select_section("maps")
    wait(lambda: sec.loaded and not r.win.busy
         and sec.stack.get_visible_child_name() == "content", "the page Maps")
    return {row.get_title(): [b.get_label() for b in descendants(row)
                              if isinstance(b, Gtk.Button) and b.get_label()]
            for row in descendants(sec.stack) if isinstance(row, Adw.ActionRow)}


def test_the_maps_page_does_not_offer_a_map_whose_file_is_on_the_device_in_another_size(
        review, monkeypatch):
    """Another version of it, not known which: not offered, so not installed with one click."""
    r = review("en", WIDE)
    assert "Made-up Japan" not in _maps_offered(r, monkeypatch, b"another version")


def test_the_maps_page_offers_a_new_map_whose_file_is_not_on_the_device(review, monkeypatch):
    from openexpress.i18n import _

    r = review("en", WIDE)
    assert _("Install") in _maps_offered(r, monkeypatch, None)["Made-up Japan"]


# --- the page Updates: one result once the folder the file manager does not show is read ------

SOFTWARE = b"made-up watch software " * 900
SOFTWARE_NAME = "Made-up Watch"


def _software_offered() -> dict:
    """The watch's software, not on the device, in its folder Garmin that the file manager
    shows."""
    return {"updates": [offered_update("006-B0000-10", SOFTWARE_NAME, "Garmin", "GUPDATE.GCD",
                                       SOFTWARE, version="28.08", primary=True)]}


def _opened_with(r, monkeypatch, offer: dict, prompts: bool = True, session=None,
                 page: str = "updates", maps=None, held=None):
    """The made-up watch as the review's other updates page has it (its voice prompts in
    Garmin/Prompts, which the file manager does not show), opened as the user plugs it in; the
    server's answer held until `gate` is set, so that the page asked at once and the row ask it
    before the folder can be read. Returns (session, the section of `page`, what was shown): the
    page's views, the counts to install on the page, in the row and in the tile's record.
    `page` "maps": that page chosen instead, with `maps` as the map service's answer, and drawn
    before the answer of the updates is let go. `held` (an Event): the reading of the folder
    waits for it."""
    import contextlib
    import threading

    from ptp_fake import FakeDevice

    from openexpress import tile_facts
    from openexpress import updates as upd
    from openexpress.connect import lower_keys
    from openexpress.device import ptp
    from openexpress.gui.app import MainWindow
    from openexpress.gui.device_page import DevicePage
    from openexpress.gui.updates_page import UpdatesPage

    monkeypatch.setattr(MainWindow, "_check_updates_quietly", DevicePage._check_updates_quietly)
    shown = {"views": [], "page": [], "row": [], "tile": [], "items": []}

    def show_updates(self, items, beta=False):
        shown["page"].append(len(upd.pending(items)))
        shown["items"].append(items)
        return UpdatesPage.show_updates(self, items, beta)

    def set_update_state(self, new_updates, staged=(), not_installed=()):
        shown["row"].append(len(new_updates))
        return DevicePage._set_update_state(self, new_updates, staged, not_installed)

    real_note = tile_facts.note_update_check

    def note_update_check(device, new_updates, *more):
        shown["tile"].append(len(new_updates))
        return real_note(device, new_updates, *more)

    monkeypatch.setattr(MainWindow, "show_updates", show_updates)
    monkeypatch.setattr(MainWindow, "_set_update_state", set_update_state)
    monkeypatch.setattr(tile_facts, "note_update_check", note_update_check)
    shape = SHAPES["watch"]
    root = r.root / "updates"
    make_device(root, shape)
    if prompts:
        xml = root / "Garmin" / "GarminDevice.xml"
        xml.write_text(xml.read_text().replace(" </MassStorageMode>",
                                               PROMPT_COMPONENT + " </MassStorageMode>"))
    fake = FakeDevice()
    fake.add("Garmin/GarminDevice.xml", b"<Device/>")
    fake.add("Garmin/Prompts", hidden=True)
    fake.add("Garmin/Prompts/prompt_bundle.hvm", PROMPTS, hidden=True)
    s = session_of(root, shape)

    @contextlib.contextmanager
    def opened():
        if session is not None:
            raise session
        if held is not None:
            held.wait(20)
        fake.reconnect()
        with ptp.Session(fake) as own:
            yield own

    s.storage.exclusive_ptp = opened
    gate = threading.Event()
    answer = lower_keys(offer)

    def software_updates(raw, include_reinstalls=False):
        gate.wait(20)
        return answer

    monkeypatch.setattr(s.client, "software_updates", software_updates)
    monkeypatch.setattr(s.client, "unit_info", lambda unit_id, part_number: (
        {} if maps is None else {"mapupdatetype": "Universal"}))
    if maps is not None:
        monkeypatch.setattr(s.client, "universal_maps", lambda raw: lower_keys(maps))
    r.plugged["now"] = s
    r.win.refresh_device()
    wait(lambda: r.win.session is s and not r.win.busy, "the watch opened")
    sec = r.win.sections[page]
    sec.stack.connect("notify::visible-child-name",
                      lambda stack, _pspec: shown["views"].append(stack.get_visible_child_name()))
    r.win.select_section(page)
    iterate(0.3)
    if page == "maps":
        wait(lambda: not r.win.busy and sec.stack.get_visible_child_name() == "content",
             "the page Maps drawn before the folder is read")
    gate.set()
    return s, sec, shown


def _settled(r, s, sec) -> None:
    """Waits until nothing is read or checked any more and the page shows its content."""
    wait(lambda: not r.win.busy and not s.hidden_reading and r.win._update_check_session is None
         and sec.stack.get_visible_child_name() == "content", "the page Updates settled")
    iterate(1.0)  # nothing more comes


def _one_content(views) -> bool:
    return views.count("content") == 1 and views[-1] == "content"


@pytest.mark.parametrize("language", ["en", "pl"])
@pytest.mark.parametrize("width", [NARROWEST, WIDE], ids=["360", "wide"])
def test_the_updates_page_shows_one_result_once_the_hidden_folder_is_read(review, width,
                                                                          language, monkeypatch,
                                                                          caplog):
    """The page Updates chosen as soon as the watch opens, while its first checks (the page's
    and the row's) wait for Garmin's answer: their result counts the voice prompts, in the
    folder the file manager does not show, as an update until that folder is read. The page
    stays "Checking for Updates…" and shows one result once it is read: the software alone to
    install, the prompts with the components already there. The row "Device Software" and the
    tile's record never say the first count. The log says how long the page waited."""
    import logging

    from gi.repository import Gtk

    from openexpress import hidden_folders

    caplog.set_level(logging.INFO, logger="openexpress.gui.hidden_reading")
    with gtk_complaints(("Adwaita", "Gtk", "GLib", "GLib-GObject")) as said:
        r = review(language, width)
        r.shape = "updates"
        offer = _software_offered()
        offer["updates"].append(_prompts_offered()["updates"][0])
        s, sec, shown = _opened_with(r, monkeypatch, offer)
        _settled(r, s, sec)
        assert hidden_folders.kept(s.storage).state == hidden_folders.READ
        assert _one_content(shown["views"]), shown["views"]
        assert shown["page"] == [1], shown["page"]
        assert shown["row"] and set(shown["row"]) == {1}, shown["row"]
        assert shown["tile"] and set(shown["tile"]) == {1}, shown["tile"]
        waited = [rec.getMessage() for rec in caplog.records
                  if rec.getMessage().startswith("updates: shown after waiting")]
        assert len(waited) == 1 and "(read; page and row)" in waited[0], waited
        assert said == [], said
        if r.width == NARROWEST:
            narrowest = r.win.get_content().measure(Gtk.Orientation.HORIZONTAL, -1)[0]
            assert narrowest <= NARROWEST, f"the window needs {narrowest} px"
        shot(r, "one-result-after-the-reading")


@pytest.mark.parametrize("width", [NARROWEST, WIDE], ids=["360", "wide"])
def test_the_maps_page_drawn_before_the_hidden_folder_is_read_stays_as_it_is(review, width,
                                                                            monkeypatch, caplog):
    """The page Maps chosen as soon as the watch opens and drawn while the check of its updates
    waits for Garmin's answer, which then sends the reading of the folder the file manager does
    not show: the page is read again after it without the spinner, and, the same maps found,
    keeps its rows as they were; the log says so."""
    import logging

    from openexpress import hidden_folders

    caplog.set_level(logging.INFO, logger="openexpress.gui.device_page")
    with gtk_complaints(("Adwaita", "Gtk", "GLib", "GLib-GObject")) as said:
        r = review("en", width)
        r.shape = "maps-after-the-reading"
        offer = _software_offered()
        offer["updates"].append(_prompts_offered()["updates"][0])
        s, sec, shown = _opened_with(r, monkeypatch, offer, page="maps", maps={"maps": []})
        rows = list(sec.groups)
        wait(lambda: not r.win.busy and not s.hidden_reading
             and r.win._update_check_session is None, "the folder read")
        iterate(1.0)  # nothing more comes
        assert hidden_folders.kept(s.storage).state == hidden_folders.READ
        views = shown["views"]  # from the page's first content on: nothing but it
        assert views[views.index("content"):] == ["content"], views
        assert sec.groups == rows and all(a is b for a, b in zip(sec.groups, rows, strict=True))
        again = [rec.getMessage() for rec in caplog.records
                 if rec.getMessage().startswith("maps: read again")]
        assert again == ["maps: read again after the hidden folders were read: the same"], again
        assert said == [], said
        shot(r, "maps-after-the-reading")


def test_the_updates_page_shown_before_the_reading_ends_is_drawn_anew_without_the_spinner(
        review, monkeypatch, caplog):
    """The page Updates chosen as soon as the watch opens, its first result shown as its check
    found it because the reading of the folder the file manager does not show did not end in
    time: once it ends, the page is read again without the spinner and drawn anew once, the
    voice prompts no longer to install; the log says so."""
    import logging
    import threading

    from openexpress import hidden_folders
    from openexpress.gui import hidden_reading

    caplog.set_level(logging.INFO, logger="openexpress.gui.device_page")
    monkeypatch.setattr(hidden_reading, "WAIT_S", 0)
    monkeypatch.setattr(hidden_reading, "WAIT_TICK_MS", 50)
    held = threading.Event()
    with gtk_complaints(("Adwaita", "Gtk", "GLib", "GLib-GObject")) as said:
        r = review("en", WIDE)
        r.shape = "updates-after-the-reading"
        offer = _software_offered()
        offer["updates"].append(_prompts_offered()["updates"][0])
        s, sec, shown = _opened_with(r, monkeypatch, offer, held=held)
        wait(lambda: shown["page"] == [2], "the first result, as its check found it")
        held.set()
        _settled(r, s, sec)
        assert hidden_folders.kept(s.storage).state == hidden_folders.READ
        views = shown["views"]  # from the page's first content on: nothing but it
        assert views[views.index("content"):] == ["content"], views
        assert shown["page"] == [2, 1], shown["page"]
        again = [rec.getMessage() for rec in caplog.records
                 if rec.getMessage().startswith("updates: read again")]
        assert again == ["updates: read again after the hidden folders were read: drawn anew"], (
            again)
        assert said == [], said
        shot(r, "updates-after-the-reading")


@pytest.mark.parametrize("failure", ["failed", "busy"])
def test_a_reading_that_fails_shows_the_first_result_and_stays(review, monkeypatch, failure):
    """The same watch, its own session failing or refused as busy: the page ends with the first
    check's result, the voice prompts a row among the updates to install as the page lists
    them when their folder is not read, and stays so; it never spins on after the reading
    ended."""
    from gi.repository import Adw

    from openexpress.device.storage import DeviceBusy, DeviceError

    with gtk_complaints(("Adwaita", "Gtk", "GLib", "GLib-GObject")) as said:
        r = review("en", WIDE)
        offer = _software_offered()
        offer["updates"].append(_prompts_offered()["updates"][0])
        refusal = (DeviceBusy("the device is busy (made up)") if failure == "busy"
                   else DeviceError("the session broke (made up)"))
        s, sec, shown = _opened_with(r, monkeypatch, offer, session=refusal)
        _settled(r, s, sec)
        views = list(shown["views"])
        iterate(1.5)
        assert shown["views"] == views and views[-1] == "content", shown["views"]
        assert shown["page"][-1] == 2 and shown["row"][-1] == 2
        rows = [w.get_title() for w in descendants(sec.stack) if isinstance(w, Adw.ActionRow)]
        assert PROMPTS_NAME in rows, rows
        assert said == [], said


def test_an_offer_without_hidden_files_shows_its_result_once(review, monkeypatch):
    """A watch that hides nothing where its update goes: no reading, no waiting, one result."""
    from openexpress import hidden_folders

    with gtk_complaints(("Adwaita", "Gtk", "GLib", "GLib-GObject")) as said:
        r = review("en", WIDE)
        s, sec, shown = _opened_with(r, monkeypatch, _software_offered(), prompts=False)
        _settled(r, s, sec)
        assert _one_content(shown["views"]), shown["views"]
        assert shown["page"] == [1] and set(shown["row"]) == {1}
        assert s.hidden_wanted == {} and s.inside_wanted == {}
        assert hidden_folders.kept(s.storage) is None  # no folder read
        assert said == [], said


def _spinners_shown(win) -> list:
    """What spins in the window now: a spinner, or a status page whose picture spins (the
    pages' "Checking…" views)."""
    from gi.repository import Adw, Gtk

    found = []
    for w in descendants(win.get_content()):
        if not w.get_mapped():
            continue
        if isinstance(w, Gtk.Spinner) or type(w).__name__ == "Spinner":
            found.append(type(w).__name__)
        elif (isinstance(w, Adw.StatusPage)
              and type(w.get_paintable()).__name__ == "SpinnerPaintable"):
            found.append(w.get_title())
    return found


@pytest.mark.parametrize("order", ["unplugged-first", "reading-failed-first"])
@pytest.mark.parametrize("language", ["en", "pl"])
def test_an_unplug_while_the_hidden_folder_is_read_leaves_no_result_and_no_spinner(
        review, monkeypatch, caplog, language, order):
    """The made-up watch unplugged while the folder the file manager does not show is read:
    the page Updates goes from "Checking for Updates…" to "Connect Your Device", the row
    "Device Software" says "Checking…" until it leaves the window with the device page, and
    nothing spins. Unplugged before the reading ends, no result is ever shown (page, row, the
    tile's record, the log); a reading that fails first shows the first check's result once,
    and the unplug then empties the page the same way. The watch's view from its tile says
    no "Checking…" either."""
    import logging
    import threading

    from openexpress.device.storage import DeviceError

    caplog.set_level(logging.INFO, logger="openexpress.gui.hidden_reading")
    with gtk_complaints(("Adwaita", "Gtk", "GLib", "GLib-GObject")) as said:
        r = review(language, WIDE)
        from openexpress.i18n import _

        checking = _("Checking…")
        offer = _software_offered()
        offer["updates"].append(_prompts_offered()["updates"][0])
        s, sec, shown = _opened_with(r, monkeypatch, offer)
        row = r.win.update_row
        subtitles = [row.get_subtitle()]
        row.connect("notify::subtitle", lambda w, _pspec: subtitles.append(w.get_subtitle()))
        began, hold = threading.Event(), threading.Event()

        def gone(*_args, **_kwargs):
            began.set()
            hold.wait(20)
            raise DeviceError("the device is gone (made up)")

        s.storage.exclusive_ptp = gone  # the reading of Garmin/Prompts waits here
        wait(began.is_set, "the reading began")
        iterate(0.5)
        assert sec.stack.get_visible_child_name() == "loading" and shown["views"] == [], (
            shown["views"])
        assert subtitles == [checking], subtitles
        assert _("Checking for Updates…") in _spinners_shown(r.win), _spinners_shown(r.win)
        first = None
        if order == "reading-failed-first":
            hold.set()
            wait(lambda: not r.win.busy and sec.stack.get_visible_child_name() == "content",
                 "the first result shown")
            iterate(0.5)
            first = row.get_subtitle()
        assert r.win.update_row is row
        unplug(r)
        hold.set()
        wait(lambda: not r.win.busy, "the reading ended")
        iterate(2.5)  # past a tick of the 30 s safeguard
        in_turn = [t for i, t in enumerate(subtitles) if i == 0 or t != subtitles[i - 1]]
        waited = [m.getMessage() for m in caplog.records
                  if m.getMessage().startswith("updates: shown after waiting")]
        assert r.win.navigation.get_visible_page() is r.win.start.page
        assert sec.empty.get_title() == _("Connect Your Device")
        assert r.win.sections["watch"].stack.get_visible_child_name() == "empty"
        assert row.get_root() is None, "the row is still in the window"
        assert _spinners_shown(r.win) == [], _spinners_shown(r.win)
        if order == "unplugged-first":
            assert shown["views"] == ["empty"], shown["views"]
            assert in_turn == [checking], in_turn
            assert shown["page"] == [] and shown["row"] == [] and shown["tile"] == []
            assert waited == [], waited
        else:
            assert shown["views"] == ["content", "empty"], shown["views"]
            assert first != checking and in_turn == [checking, first], in_turn
            assert shown["page"] == [2], shown["page"]
            assert len(waited) == 1 and "(not read; page and row)" in waited[0], waited
        remembered(r, SHAPES["watch"].unit)
        kept = r.win.remembered.update_row.get_subtitle()
        if order == "unplugged-first":
            assert kept == _("Connect the device to check"), kept
        else:
            assert kept.startswith(first), kept
        assert _spinners_shown(r.win) == [], _spinners_shown(r.win)
        assert r.asked == [] and said == [], (r.asked, said)


NEW_PROMPTS = b"made-up voice prompts, the version offered " * 300


@pytest.mark.parametrize("at_work", [False, True], ids=["idle", "files-copied"])
@pytest.mark.parametrize("language", ["en", "pl"])
def test_an_update_into_a_hidden_folder_is_installed_though_gvfs_calls_the_watch_busy(
        review, monkeypatch, language, at_work):
    """gvfs refuses to unmount the watch as busy for good (a job of it that nothing ends).
    Install clicked on the page Updates and accepted: with nobody at work on the watch the voice
    prompts are written to their hidden folder; while files are copied to it, nothing is, the
    watch stays mounted and the message says to try again when that ends."""
    from gi.repository import Adw, Gtk
    from gio_fake import FilesCopied, mounted_by_gvfs
    from ptp_fake import FakeDevice

    from openexpress import download
    from openexpress.i18n import _

    def fetch(urls, dest, size, md5, session=None, progress=None):
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(NEW_PROMPTS)
        return dest

    monkeypatch.setattr(download, "fetch", fetch)
    with gtk_complaints(("Adwaita", "Gtk", "GLib", "GLib-GObject")) as said:
        r = review(language, WIDE)
        s, sec, _shown = _opened_with(r, monkeypatch, {"updates": [offered_update(
            "006-D0001-00", PROMPTS_NAME, "Garmin\\Prompts", "prompt_bundle.hvm", NEW_PROMPTS)]})
        _settled(r, s, sec)
        fake = FakeDevice()
        fake.add("Garmin/GarminDevice.xml", b"<Device/>")
        fake.add("Garmin/Prompts", hidden=True)
        fake.add("Garmin/Prompts/prompt_bundle.hvm", PROMPTS, hidden=True)
        gvfs = mounted_by_gvfs(monkeypatch, s.storage, fake, left_job=True,
                               answers=FilesCopied() if at_work else None)
        (row,) = [w for w in descendants(sec.stack) if isinstance(w, Adw.ActionRow)
                  and w.get_title() == PROMPTS_NAME]
        (button,) = [w for w in descendants(row) if isinstance(w, Gtk.Button)
                     and w.get_label() == _("Install")]
        assert turn_until(lambda: not r.win.busy and button.get_sensitive(), 30), "no Install"
        button.emit("clicked")
        question = r.asked[-1]
        assert turn_until(lambda: question.get_mapped() and question.get_response_enabled("ok"),
                          30), "the answer not available"
        _click_answer(question, "ok")
        wait(lambda: not r.win.busy and r.win.get_visible_dialog() not in (None, question),
             "what became of it")
        told = r.win.get_visible_dialog()
        prompts = fake.objects[fake.handle("Garmin/Prompts/prompt_bundle.hvm")].data
        if at_work:
            assert told.get_heading() == _("Update Not Installed")
            assert told.get_body() == {
                "en": ("The device is busy with another operation, such as a copy in the file "
                       "manager or another task of openExpress. Try again when it ends."),
                "pl": ("Urządzenie jest zajęte inną operacją, np. kopiowaniem w\u00a0menedżerze "
                       "plików albo innym zadaniem openExpressu. Spróbuj ponownie, gdy się "
                       "skończy.")}[language]
            assert prompts == PROMPTS and gvfs.forced == 0 and gvfs.events == []
        else:
            assert told.get_heading() == _("Done"), told.get_body()
            assert prompts == NEW_PROMPTS and gvfs.forced > 0 and gvfs.mounted
        told.force_close()
    assert list(said) == []


# --- words of a device with "&", "<" and ">" ------------------------------------------------------

MARKUP_NAME = "Made-up <Pendrive> & Co"
MARKUP_PART = "006-B0000-00 <R&D>"


def _drawn_texts(widget) -> list[str]:
    """The texts of the labels under `widget` as they are drawn (a label given markup it could
    not read draws nothing)."""
    from gi.repository import Gtk

    return [w.get_text() for w in descendants(widget) if isinstance(w, Gtk.Label) and w.get_text()]


def _complaints(capfd) -> list[str]:
    return [line for line in capfd.readouterr().err.splitlines()
            if "-WARNING **" in line or "-CRITICAL **" in line]


def test_a_drive_whose_words_hold_markup_characters_is_shown_whole(review, monkeypatch, capfd):
    """A made-up test drive whose name and part number hold "<", ">" and "&" plugged in and
    opened: its device page shows both whole; then it stops responding as its page Device Status
    reads it, and the banners of the device view and of the start page name it whole. GTK says
    nothing on the terminal all along."""
    from xml.sax.saxutils import escape

    from openexpress.device.storage import DeviceNotResponding

    shape = types.SimpleNamespace(**{**vars(SHAPES["drive"]), "name": escape(MARKUP_NAME)})
    monkeypatch.setitem(SHAPES, "markup", shape)
    r = review("en", WIDE)
    root = r.root / "markup"
    make_device(root, shape)
    xml = root / "Garmin" / "GarminDevice.xml"
    xml.write_text(xml.read_text().replace("<PartNumber>006-B0000-00</PartNumber>",
                                           f"<PartNumber>{escape(MARKUP_PART)}</PartNumber>", 1))
    capfd.readouterr()  # what the window said as it was made
    s = plug(r, "markup")
    shown = _drawn_texts(r.win.sections["watch"].stack)
    assert MARKUP_PART in shown, shown
    assert any(MARKUP_NAME in text for text in _drawn_texts(r.win.device_view))
    assert _complaints(capfd) == []
    drive, stall = type(s.storage), []

    def stalling(operation):
        def stalls_or_goes_on(self, *args):
            if stall:
                raise stall[0]
            return operation(self, *args)
        return stalls_or_goes_on

    for name in ("_list", "_read"):
        monkeypatch.setattr(drive, name, stalling(getattr(drive, name)))
    monkeypatch.setattr(drive, "stalled", property(lambda self: bool(stall)))
    stall.append(DeviceNotResponding.during("Cannot list Garmin"))
    r.win.select_section("status")
    wait(lambda: r.win._stalled and not r.win.busy, "the stall told")
    iterate(0.3)
    told = f"The device {MARKUP_NAME} stopped responding. Unplug it and plug it in again."
    assert _drawn_texts(r.win.banner) == [told]
    assert _drawn_texts(r.win.start.banner) == [told]
    assert _complaints(capfd) == []


# --- the session IDs of an opening ----------------------------------------------------------------


def test_an_opening_sends_garmin_s_device_services_and_garmin_connect_a_session_id_each(
        review, monkeypatch):
    """A watch of the account plugged in and opened, its pages Updates and Maps chosen: the
    requests to Garmin's device services (OMT) carry one session ID and no signature, those to
    Garmin Connect another; plugged in again (a new opening), two new ones."""
    from openexpress import service
    from openexpress.gui.app import MainWindow
    from openexpress.gui.device_page import DevicePage
    from openexpress.settings import Settings

    monkeypatch.setattr(MainWindow, "_check_updates_quietly", DevicePage._check_updates_quietly)
    monkeypatch.setattr(MainWindow, "_check_maps_quietly", DevicePage._check_maps_quietly)
    r = review("en", 1000)
    shape = SHAPES["watch"]
    root = r.root / "watch"
    make_device(root, shape)
    ids = []
    for _opening in range(2):
        made = session_of(root, shape)
        client = make_client([{"unitid": shape.unit}])
        s = service.DeviceSession(made.storage, made.device, Settings(), client)
        r.plugged["now"] = s
        r.win.refresh_device()
        wait(lambda s=s: r.win.session is s and not r.win.busy, "the watch opened")
        for key in ("updates", "maps"):
            stack = r.win.sections[key].stack
            r.win.select_section(key)
            wait(lambda stack=stack: not r.win.busy and stack.get_visible_child_name() in
                 ("content", "info", "error"), f"the page {key}")
        sent = client.http.sent
        omt = [x["headers"] for x in sent if x["url"].startswith("https://omt.garmin.com/")]
        connect = [x["headers"] for x in sent
                   if x["url"].startswith("https://connectapi.garmin.com/")]
        assert omt and connect
        assert not [h for h in omt if "Authorization" in h]
        (device_services,) = {h.get("Garmin-Client-SessionId") for h in omt}
        (garmin_connect,) = {h.get("Garmin-Client-SessionId") for h in connect}
        assert device_services and garmin_connect and device_services != garmin_connect
        ids += [device_services, garmin_connect]
    assert len(set(ids)) == 4


# --- a question open, and what the window starts by itself ---------------------------------------
# What the window starts without a click (a reading after the opening, a detection, a page read
# again) waits for a question whose answer starts a task: the answer goes first. The order of
# each test is held by events, never by time.


def _held(monkeypatch, module, name: str):
    """`module.<name>` runs only once the event returned is set; `entered` (on the event) tells
    that a call began to wait."""
    import threading

    gate = threading.Event()
    gate.entered = threading.Event()
    real = getattr(module, name)

    def held(*args, **kwargs):
        gate.entered.set()
        assert gate.wait(60), f"{name} was never let go"
        return real(*args, **kwargs)

    monkeypatch.setattr(module, name, held)
    return gate


def _answer_button(dialog, response: str):
    """The button of `response` in the question (by its words, not one below its text)."""
    from gi.repository import Gtk

    words = dialog.get_response_label(response)
    extra = dialog.get_extra_child()
    (button,) = [b for b in descendants(dialog) if isinstance(b, Gtk.Button)
                 and b.get_label() == words and (extra is None or not b.is_ancestor(extra))]
    return button


def _click_answer(dialog, response: str) -> None:
    """The button of `response` in the question clicked, as by the user."""
    _answer_button(dialog, response).emit("clicked")


def _tasks(caplog) -> list[str]:
    """The tasks the window started and those it refused, in order, as its log says them."""
    said = []
    for record in caplog.records:
        line = record.getMessage()
        if line.startswith("task: ") and not line.startswith("task: waits"):
            said.append(line[len("task: "):])
        elif line.endswith("not started, another one is running"):
            said.append("refused: " + line[len("task "):].split(":")[0])
    return said


def test_the_reading_of_the_opening_waits_for_the_question_open(review, monkeypatch, caplog):
    """The reading of the satellite data of the opening waits for a free window; the window is
    free while the question to remove the older memory dumps is open, and yet the reading does
    not start under it. The answer goes first: the dumps are removed, then the reading runs."""
    import logging

    from gi.repository import Adw, Gtk

    from openexpress import diagnostics, hidden_folders
    from openexpress.gui import status_page as page
    from openexpress.i18n import _

    caplog.set_level(logging.INFO, logger="openexpress")
    errors_read = _held(monkeypatch, diagnostics, "at_open")
    page_read = _held(monkeypatch, page, "read_page")
    reading = _held(monkeypatch, hidden_folders, "read")
    r = review("en", WIDE)
    s = plug(r, "bike")
    sec = r.win.sections["status"]
    r.win.select_section("status")
    # The page waits for the error logs; once read, the page is read (held) and the reading of
    # the opening comes while the window is busy with it: it waits.
    errors_read.set()
    wait(lambda: page_read.entered.is_set() and not s.satellite_deciding, "the page read")
    assert s.satellite_wanted is not None and not s.hidden_reading
    page_read.set()
    assert turn_until(lambda: not r.win.busy and sec.loaded
                      and sec.stack.get_visible_child_name() == "content", 30), "the page"
    row = next(w for w in descendants(sec.stack)
               if isinstance(w, Adw.ActionRow) and w.get_title() == _("Older Memory Dumps"))
    (button,) = [w for w in descendants(row) if isinstance(w, Gtk.Button)]
    asked = len(r.asked)
    button.emit("clicked")  # before the window turns again: the question
    assert len(r.asked) == asked + 1
    dialog = r.asked[-1]
    # The window turns while the question is open: the reading either starts (and is held) or
    # says it waits for the question.
    assert turn_until(lambda: s.hidden_reading or any(
        "waits for the question" in x.getMessage() for x in caplog.records), 30)
    assert not s.hidden_reading, "the reading of the opening started under the question"
    _click_answer(dialog, "ok")
    facts = r.win.status_facts
    assert turn_until(lambda: r.win.status_facts is not facts and s.hidden_reading, 30), (
        f"the dumps not removed, or the reading not started after them: {_tasks(caplog)}")
    reading.set()
    assert turn_until(lambda: not s.hidden_reading and not r.win.busy, 30)
    tasks = _tasks(caplog)
    assert tasks.index("_then_counted") < tasks.index("_start"), tasks
    assert not [t for t in tasks if t.startswith("refused")], tasks


@pytest.mark.parametrize("answer", ["ok", "cancel"])
def test_a_detection_due_during_the_check_of_the_space_waits_for_the_question(review, monkeypatch,
                                                                              caplog, answer):
    """Install of a map: the space is checked in a task (held), a detection comes meanwhile and
    waits for its end; the question after the check opens and the detection does not start
    under it. Install goes first, then the detection; Cancel: the detection at once."""
    import logging

    from gi.repository import Adw, Gtk

    from openexpress import maps
    from openexpress.gui import detection

    caplog.set_level(logging.INFO, logger="openexpress")
    monkeypatch.setattr(maps, "check", lambda client, device, ask=None, country=None:
                        maps.read_maps({"maps": [map_entry("Made-up Map",
                                                           "Garmin/Maps/D0000002A.img",
                                                           size=4_000)]}))
    installed = []
    monkeypatch.setattr(maps, "install", lambda m, *a, **kw: installed.append(m.name))
    checked = _held(monkeypatch, maps, "space_plan")
    r = review("en", WIDE)
    s = plug(r, "watch")
    s.client.consumer = types.SimpleNamespace(url_salt="made-up salt", key="ck", secret="cs")
    sec = r.win.sections["maps"]
    r.win.select_section("maps")
    wait(lambda: sec.loaded and not r.win.busy and sec.stack.get_visible_child_name() == "content",
         "the page Maps")
    row = next(w for w in descendants(sec.stack)
               if isinstance(w, Adw.ActionRow) and w.get_title() == "Made-up Map")
    (install,) = [w for w in descendants(row) if isinstance(w, Gtk.Button)]
    detected = _held(monkeypatch, detection, "detect_devices")
    install.emit("clicked")
    wait(lambda: checked.entered.is_set(), "the check of the space")
    r.win.refresh_device()  # a device plugged in meanwhile: detected once the task ends
    asked = len(r.asked)
    checked.set()
    assert turn_until(lambda: len(r.asked) > asked, 30), "the question"
    dialog = r.asked[-1]
    assert turn_until(lambda: r.win.busy or any(
        "waits for the question" in x.getMessage() for x in caplog.records), 30)
    assert not r.win.busy, f"a task started under the question: {_tasks(caplog)}"
    before = len(_tasks(caplog))
    _click_answer(dialog, answer)
    assert turn_until(lambda: detected.entered.is_set(), 30), (
        f"no detection after the answer: {_tasks(caplog)}")
    detected.set()
    assert turn_until(lambda: not r.win.busy, 30)
    tasks = _tasks(caplog)
    assert not [t for t in tasks if t.startswith("refused")], tasks
    after = [t for t in tasks[before:] if t != "MainWindow.load_maps"]
    if answer == "ok":
        assert installed == ["Made-up Map"], tasks
        assert after[:2] == ["MainWindow._ask_install_map", "MainWindow.refresh_device"], after
    else:
        assert installed == [], tasks
        assert after[0] == "MainWindow.refresh_device", after  # at once


def test_a_detection_due_during_a_sync_waits_for_the_question_to_eject(review, monkeypatch,
                                                                       caplog):
    """A drive synced (held), a detection comes meanwhile; the question to eject it after the
    sync opens and the detection does not start under it. Eject goes first, then the
    detection."""
    import logging

    from openexpress import service
    from openexpress.gui import detection, updates_page

    caplog.set_level(logging.INFO, logger="openexpress")
    ejected = []
    monkeypatch.setattr(updates_page, "eject", lambda storage, **kw: ejected.append(storage))
    r = review("en", WIDE)
    s = plug(r, "drive")
    # The drive may sync (logged in, its account served): the sync itself made up, held.
    monkeypatch.setattr(service, "not_synced", lambda s: False)
    monkeypatch.setattr(service.DeviceSession, "logged_in", property(lambda self: True))
    wrote = service.SyncSummary(downloaded=1)
    monkeypatch.setattr(service, "run_sync", lambda s, **kw: wrote)
    synced = _held(monkeypatch, service, "run_sync")
    r.win._update_actions()
    assert s.mass_storage and wrote.wrote_to_device
    assert r.win.lookup_action("sync").get_enabled()
    detected = _held(monkeypatch, detection, "detect_devices")
    r.win.activate_action("win.sync", None)
    wait(lambda: synced.entered.is_set(), "the sync")
    r.win.refresh_device()  # a device plugged in meanwhile: detected once the task ends
    asked = len(r.asked)
    synced.set()
    assert turn_until(lambda: len(r.asked) > asked, 30), "the question to eject"
    dialog = r.asked[-1]
    assert turn_until(lambda: r.win.busy or any(
        "waits for the question" in x.getMessage() for x in caplog.records), 30)
    assert not r.win.busy, f"a task started under the question: {_tasks(caplog)}"
    _click_answer(dialog, "eject")
    assert turn_until(lambda: ejected and detected.entered.is_set(), 30), (
        f"not ejected, or no detection after it: {_tasks(caplog)}")
    detected.set()
    assert turn_until(lambda: not r.win.busy, 30)
    tasks = _tasks(caplog)
    assert not [t for t in tasks if t.startswith("refused")], tasks


def test_an_unplug_while_a_question_is_open_closes_the_device_at_once(review, caplog):
    """The device unplugged while the question to remove its dumps is open: it is closed at
    once, as always (nothing waits for the question); the answer then removes nothing."""
    import logging

    from gi.repository import Adw, Gtk

    from openexpress.i18n import _

    caplog.set_level(logging.INFO, logger="openexpress")
    r = review("en", WIDE)
    plug(r, "bike")
    status_page(r)
    sec = r.win.sections["status"]
    row = next(w for w in descendants(sec.stack)
               if isinstance(w, Adw.ActionRow) and w.get_title() == _("Older Memory Dumps"))
    (button,) = [w for w in descendants(row) if isinstance(w, Gtk.Button)]
    button.emit("clicked")
    dialog = r.asked[-1]
    unplug(r)
    assert r.win.session is None
    dumps = sorted(p.name for p in (r.root / "bike").rglob("*") if "dump" in p.name)
    _click_answer(dialog, "ok")
    wait(lambda: any("dialog free-device-changed shown" in x.getMessage()
                     for x in caplog.records), "the message that nothing was removed")
    assert sorted(p.name for p in (r.root / "bike").rglob("*") if "dump" in p.name) == dumps


# The answers of a question opened while the window is busy: those that start a task are not
# available until the task ends (it would be refused), then they are, the focus left where it
# was; Enter meanwhile gives Cancel. In every language of the window and English at 360 px, and
# in a wide window.
QUESTION_PLACES = [pytest.param(language, NARROWEST, id=f"{language}-360") for language in
                   ["en", *(Path(__file__).resolve().parent.parent / "po" / "LINGUAS")
                    .read_text(encoding="utf-8").split()]] + [pytest.param("en", WIDE,
                                                                          id="en-wide")]


@pytest.mark.parametrize(("language", "width"), QUESTION_PLACES)
def test_clear_waits_for_the_task_running_while_the_preferences_are_open(review, monkeypatch,
                                                                         x_input, caplog,
                                                                         language, width):
    """The preferences opened while a task runs (the device detected anew, held): the trash of
    the maps in the cache asks; Clear is not available, Enter cancels and nothing is cleared.
    Asked again, the task ends while the question is open: Clear becomes available, the focus
    stays on Cancel, and Clear clears."""
    import logging

    from openexpress import paths
    from openexpress.gui import detection
    from openexpress.gui.app import MainWindow
    from openexpress.i18n import _

    caplog.set_level(logging.INFO, logger="openexpress")
    r = review(language, width)
    plug(r, "bike")
    kept = paths.cache_dir() / "maps" / "made-up.img"
    kept.parent.mkdir(parents=True, exist_ok=True)
    kept.write_bytes(b"x" * 300_000)
    detected = _held(monkeypatch, detection, "detect_devices")
    r.win.activate_action("win.refresh", None)
    assert turn_until(lambda: detected.entered.is_set() and r.win.busy, 30), "the task"
    MainWindow.show_preferences(r.win)
    wait(lambda: r.win._storage is not None and r.win._storage.usage is not None
         and r.win._storage.parts["maps"][1].get_sensitive(), "the cache counted")
    x_input.move(*on_screen(r.win, width / 2, 12))

    def ask():
        before = len(r.asked)
        r.win._storage.parts["maps"][1].emit("clicked")
        assert turn_until(lambda: len(r.asked) > before and r.asked[-1].get_mapped(), 30)
        dialog = r.asked[-1]
        cancel = _answer_button(dialog, "cancel")
        assert turn_until(lambda: r.win.get_focus() is cancel, 30), "the focus on Cancel"
        return dialog

    dialog = ask()
    assert not dialog.get_response_enabled("clear"), "Clear available while its task is refused"
    assert dialog.get_body().endswith("\n\n" + _("Another operation is in progress"))
    x_input.key("Return", wait=0.1)
    assert turn_until(lambda: not dialog.get_mapped(), 30)
    assert "dialog cache-clear: cancelled" in caplog.messages
    assert kept.exists()
    dialog = ask()
    focus = r.win.get_focus()
    detected.set()
    assert turn_until(lambda: not r.win.busy and dialog.get_response_enabled("clear"), 30), (
        "Clear not available once the task ended")
    assert r.win.get_focus() is focus
    assert _("Another operation is in progress") not in dialog.get_body()
    _click_answer(dialog, "clear")
    assert turn_until(lambda: not kept.exists() and not r.win.busy, 30), "the cache not cleared"


@pytest.mark.parametrize(("language", "width"), QUESTION_PLACES)
def test_a_question_opened_as_a_task_from_a_button_starts_waits_for_it(review, monkeypatch,
                                                                      caplog, language, width):
    """Copy of the memory dumps: its task holds the window at once, while the other buttons
    still take clicks for half a second; Remove of the older dumps clicked then opens its
    question as the copy runs (held). Its answer is not available; once the copy ends it is,
    the focus where it was, and it removes them."""
    import logging

    from gi.repository import Adw, Gtk

    from openexpress import diagnostics
    from openexpress.i18n import _

    caplog.set_level(logging.INFO, logger="openexpress")
    r = review(language, width)
    plug(r, "bike")
    status_page(r)
    sec = r.win.sections["status"]
    copying = _held(monkeypatch, diagnostics, "copy_dumps")
    (copy,) = [w for w in descendants(sec.stack) if isinstance(w, Gtk.Button)
               and w.get_tooltip_text() == _("Copy Memory Dumps")]
    row = next(w for w in descendants(sec.stack)
               if isinstance(w, Adw.ActionRow) and w.get_title() == _("Older Memory Dumps"))
    (remove,) = [w for w in descendants(row) if isinstance(w, Gtk.Button)]
    copy.emit("clicked")
    assert r.win.busy and remove.get_sensitive()  # the first half second of the copy
    remove.emit("clicked")
    dialog = r.asked[-1]
    assert not dialog.get_response_enabled("ok"), "Remove available while its task is refused"
    assert dialog.get_body().endswith("\n\n" + _("Another operation is in progress"))
    cancel = _answer_button(dialog, "cancel")
    assert turn_until(lambda: dialog.get_mapped() and r.win.get_focus() is cancel, 30)
    copying.set()
    assert turn_until(lambda: not r.win.busy and dialog.get_response_enabled("ok"), 30), (
        "Remove not available once the copy ended")
    assert r.win.get_focus() is cancel
    assert _("Another operation is in progress") not in dialog.get_body()
    dumps = r.win.status_facts.dumps_plan.older
    _click_answer(dialog, "ok")
    assert turn_until(lambda: not r.win.busy and r.win.status_facts.dumps_plan is not None
                      and not r.win.status_facts.dumps_plan.older, 30), (
        f"the dumps not removed: {_tasks(caplog)}")
    assert dumps and not [t for t in _tasks(caplog) if t.startswith("refused")]


# --- the age of an answer of Garmin's servers ------------------------------------------------

AGED_MAP = "Made-up Topo Europe"
AGED_MAP_FILE = "Garmin/Made-up_topo_europe.img"
AGED_MAP_ON_DEVICE = 2_143_000_000  # its files of the version on the device (a sparse file)
AGED_MAP_OFFERED = 2_287_000_000  # the version Garmin offers
SOFTWARE_OFFERED = 48_300_000


def _plugged_with_its_answers(r, monkeypatch):
    """The made-up watch plugged in and opened, with the program's own checks of the device page
    and its client asking a made-up update server, which offers an update of the watch's
    software and of its one map. A new session each time, as a device plugged in again; what
    the server answered is kept as the program keeps it (answers)."""
    from openexpress.gui.app import MainWindow
    from openexpress.gui.device_page import DevicePage

    monkeypatch.setattr(MainWindow, "_check_updates_quietly", DevicePage._check_updates_quietly)
    monkeypatch.setattr(MainWindow, "_check_maps_quietly", DevicePage._check_maps_quietly)
    monkeypatch.setitem(globals(), "CAPACITY", 32_000_000_000)  # room for a map of gigabytes
    shape = SHAPES["watch"]
    root = r.root / "age"
    if not root.exists():
        make_device(root, shape)
        with (root / AGED_MAP_FILE).open("wb") as f:
            f.truncate(AGED_MAP_ON_DEVICE)
    s = session_of(root, shape)
    software = offered_update("006-B0000-10", SOFTWARE_NAME, "Garmin", "GUPDATE.GCD", SOFTWARE,
                              version="23.48", primary=True)
    software["deliverable"]["sizeInBytes"] = SOFTWARE_OFFERED
    s.client.http.routes.update({
        "unit-info/": response(body={"mapUpdateType": "Universal"}),
        "maps/universal/update": response(body={"maps": [map_entry(
            AGED_MAP, AGED_MAP_FILE, state=1, size=AGED_MAP_OFFERED)]}),
        "device-software/v1/updates": response(body={"updates": [software]}),
    })
    r.plugged["now"] = s
    r.win.refresh_device()
    wait(lambda: r.win.session is s and not r.win.busy and r.win.update_state == "available"
         and r.win.map_state == "available", "the watch opened and both its checks answered")
    return s


def _states(r) -> tuple[str, str]:
    """The words of the state of the updates and of the maps, without when."""
    from openexpress.gui.words import update_state_text
    from openexpress.i18n import ngettext

    return (update_state_text("available", 1, r.win.update_only),
            ngettext("{count} update available", "{count} updates available", 1).format(count=1))


def _rows(r) -> tuple[str, str]:
    """The subtitles of Device Software and Maps on the device page."""
    return r.win.update_row.get_subtitle(), r.win.map_row.get_subtitle()


def _device_page_at_its_updates(r) -> None:
    """The device page chosen and scrolled down to its rows Device Software and Maps, as the
    user scrolls to them, for its picture."""
    from gi.repository import Gtk

    sec = r.win.sections["watch"]
    r.win.select_section("watch")
    wait(lambda: sec.loaded and not r.win.busy
         and (r.win.split.get_show_content() or not r.win.split.get_collapsed()),
         "the device page shown")
    row = r.win.map_row
    row.get_ancestor(Gtk.Viewport).scroll_to(row, None)

    def in_view() -> bool:
        placed, box = row.compute_bounds(r.win)
        return (placed and box.get_y() >= 0
                and box.get_y() + box.get_height() <= r.win.get_height())

    wait(in_view, "the row Maps in the window")


def _age(asked: float, now) -> str:
    """When an answer asked at `asked` came, told at `now` as a line of its own: the words after
    a state ("checked 30 min ago"), their first letter a capital."""
    from openexpress.gui.words import checked_text

    after = checked_text("", asked, now).lstrip("\u00a0· ")
    return after[:1].upper() + after[1:]


def _line_above_the_list(group) -> str:
    """What the visible labels of `group` between its heading and its list say."""
    from gi.repository import Gtk

    (listbox,) = [w for w in descendants(group) if isinstance(w, Gtk.ListBox)]
    said, child = [], listbox.get_parent().get_first_child()
    while child is not None and child is not listbox:
        if isinstance(child, Gtk.Label) and child.get_visible():
            said.append(child.get_label())
        child = child.get_next_sibling()
    return " ".join(said)


def _maps_use() -> str:
    from openexpress.i18n import _, human_size

    return _("Maps use {size}").format(size=human_size(AGED_MAP_ON_DEVICE))


def _maps_page(r, shoot: str | None = None) -> tuple[str, str, str]:
    """The Maps page chosen as the user chooses it: what its group On the Device says in a line
    of its own under its heading and above its list, what the row of the space says under it,
    and the description beside the heading (Check Again beside it, the line not there)."""
    from gi.repository import Adw

    from openexpress.i18n import _

    sec = r.win.sections["maps"]
    r.win.select_section("maps")
    wait(lambda: sec.loaded and not r.win.busy
         and sec.stack.get_visible_child_name() == "content", "the page Maps")
    (group,) = [g for g in sec.groups if g.get_title() == _("On the Device")]
    (row,) = [w for w in descendants(group) if isinstance(w, Adw.ActionRow)
              and (w.get_subtitle() or "").startswith(_maps_use())]
    if shoot:
        shot(r, f"maps-page-{shoot}")
    return _line_above_the_list(group), row.get_subtitle(), group.get_description() or ""


def _updates_heading(r, shoot: str | None = None) -> tuple[str, str]:
    """The heading of the Updates page, chosen as the user chooses it, and its line under it
    when it shows one ("")."""
    from gi.repository import Gtk

    sec = r.win.sections["updates"]
    r.win.select_section("updates")
    wait(lambda: sec.loaded and not r.win.busy
         and sec.stack.get_visible_child_name() == "content", "the page Updates")
    (heading,) = [w for w in descendants(sec.stack) if isinstance(w, Gtk.Label)
                  and w.has_css_class("title-1")]
    if shoot:
        shot(r, f"updates-page-{shoot}")
    under = heading.get_next_sibling()
    shown = under.get_label() if isinstance(under, Gtk.Label) and under.get_visible() else ""
    return heading.get_label(), shown


@pytest.mark.parametrize(("language", "width"), [("en", NARROWEST), ("pl", NARROWEST),
                                                 ("pl", WIDE)], ids=["en-360", "pl-360", "pl-wide"])
def test_an_answer_of_this_opening_says_no_age(review, clock, monkeypatch, language, width):
    """The first opening: the answers asked now, the states as they are, nothing added; the
    group of the maps on the device without a line under its heading. Pictures: shape "age" in
    the review ("fresh")."""
    with gtk_complaints(("Adwaita", "Gtk", "GLib", "GLib-GObject")) as said:
        r = review(language, width)
        r.shape = "age"
        _plugged_with_its_answers(r, monkeypatch)
        assert _rows(r) == _states(r)
        if language == "en":
            assert _rows(r) == ("Version 23.48 available", "1 update available")
        assert _maps_page(r, "fresh") == ("", _maps_use(), "")
        heading, under = _updates_heading(r, "fresh")
        old_age = _age(clock.current.timestamp() - 1800, clock.current)
        assert heading == _states(r)[0] and not under.startswith(old_age.split()[0]), under
        assert said == [], said


@pytest.mark.parametrize("language", ["en", "pl", "de"])
@pytest.mark.parametrize("width", [NARROWEST, WIDE], ids=["360", "wide"])
def test_an_answer_kept_from_half_an_hour_ago_says_when_it_was_checked(review, clock, width,
                                                                        language, monkeypatch):
    """Plugged in again half an hour after the first opening, the answers of Garmin's update
    server kept since then (an hour) say when they came, by what they are about: at the end of
    the state of the updates and of the maps on the device page; a line of its own (its first
    letter a capital) under the heading of the maps on the device on the Maps page, across the
    width, above the list, and under the state on the Updates page – never at the end of the
    row of the space, nor in the heading. A minute later each says a minute more. Pictures:
    shape "age" in the review."""
    from gi.repository import Gtk

    from openexpress.gui.words import checked_text

    with gtk_complaints(("Adwaita", "Gtk", "GLib", "GLib-GObject")) as said:
        r = review(language, width)
        r.shape = "age"
        asked = clock.current.timestamp()
        _plugged_with_its_answers(r, monkeypatch)
        unplug(r)
        clock.current += timedelta(minutes=30)
        _plugged_with_its_answers(r, monkeypatch)
        now = clock.current
        software, maps = _states(r)
        assert _rows(r) == (checked_text(software, asked, now), checked_text(maps, asked, now))
        if language == "en":
            assert _rows(r)[1] == "1 update available\u00a0· checked 30 min ago"
        _device_page_at_its_updates(r)
        shot(r, "device-page")
        assert _maps_page(r, "older") == (_age(asked, now), _maps_use(), "")
        if language == "en":
            assert _maps_page(r) == ("Checked 30 min ago", "Maps use 2.1\u00a0GB", "")
        assert _updates_heading(r, "older") == (software, _age(asked, now))
        clock.current += timedelta(minutes=1)
        r.win._refresh_relative_texts()  # the window's timer, once a minute
        now = clock.current
        assert _rows(r) == (checked_text(software, asked, now), checked_text(maps, asked, now))
        assert _updates_heading(r) == (software, _age(asked, now))
        assert _maps_page(r) == (_age(asked, now), _maps_use(), "")
        assert said == [], said
        if r.width == NARROWEST:
            narrowest = r.win.get_content().measure(Gtk.Orientation.HORIZONTAL, -1)[0]
            assert narrowest <= NARROWEST, f"the window needs {narrowest} px"


def test_check_again_keeps_the_age_of_the_maps(review, clock, monkeypatch):
    """Check Again on the Maps page reads the device anew and not Garmin's answer, kept for an
    hour: the maps still say when it came, on the page and in the row of the device page."""
    from gi.repository import Gtk

    from openexpress.gui.words import checked_text

    r = review("en", NARROWEST)
    asked = clock.current.timestamp()
    _plugged_with_its_answers(r, monkeypatch)
    unplug(r)
    clock.current += timedelta(minutes=30)
    _plugged_with_its_answers(r, monkeypatch)
    assert _maps_page(r)[0] == _age(asked, clock.current)
    sec = r.win.sections["maps"]
    (again,) = [w for w in descendants(sec.stack)
                if isinstance(w, Gtk.Button) and w.get_label() == "Check Again"]
    before = r.win.maps_cache
    again.emit("clicked")
    wait(lambda: r.win.maps_cache is not before and not r.win.busy
         and sec.stack.get_visible_child_name() == "content", "the maps checked again")
    software, maps = _states(r)
    assert _rows(r) == (checked_text(software, asked, clock.current),
                        checked_text(maps, asked, clock.current))
    assert _maps_page(r) == (_age(asked, clock.current), _maps_use(), "")


# --- the Maps page with Garmin's map service behind it -----------------------------------------

# The files of a made-up map in two versions, as a watch has them: other names and the same part
# number but for its end, which goes up with the version (the image first).
NORTH = "Made-up North"
NORTH_OLD = [("Garmin/D9001019A.img", "006-D9001-19", b"old image " * 300),
             ("Garmin/D9001019B.typ", "006-D9002-19", b"old names " * 20)]
NORTH_NEW = [("Garmin/D9001020A.img", "006-D9001-20", b"new image " * 500),
             ("Garmin/D9001020B.typ", "006-D9002-20", b"new names " * 30)]


def _north_update() -> dict:
    """Garmin's new version of the map North, on the device in its old one."""
    return offered_map(NORTH, NORTH_NEW, state=1, remove=[path for path, _part, _b in NORTH_OLD])


def _watch_with_maps(r, server, files=(), listed=()):
    """The made-up watch plugged in and opened, `files` (path, part number, bytes) on it, those of
    `listed` in its GarminDevice.xml, its client asking `server` (fakes.MapServer)."""
    from openexpress.settings import Consumer

    shape = SHAPES["watch"]
    root = r.root / "maps-asked"
    if not root.exists():
        make_device(root, shape)
        for path, _part, data in files:
            (root / path).write_bytes(data)
        xml_with(root, listed_files(*listed), folder="Garmin")
    s = session_of(root, shape)
    s.client.http = server
    s.client.consumer = Consumer("made-up-key", "made-up-secret", "madeupsalt")
    r.plugged["now"] = s
    r.win.refresh_device()
    wait(lambda: r.win.session is s and not r.win.busy, "the watch opened")
    return s


def _maps_shown(r) -> dict[str, dict[str, tuple[str, list]]]:
    """The Maps page chosen as the user chooses it, read to its end: the rows of each of its
    groups by their titles, each with its subtitle and its buttons."""
    from gi.repository import Adw, Gtk

    sec = r.win.sections["maps"]
    r.win.select_section("maps")
    wait(lambda: sec.loaded and not r.win.busy
         and sec.stack.get_visible_child_name() == "content", "the page Maps")
    return {g.get_title(): {row.get_title(): (row.get_subtitle() or "", [
        b for b in descendants(row) if isinstance(b, Gtk.Button)])
        for row in descendants(g) if isinstance(row, Adw.ActionRow)} for g in sec.groups}


def _buttons_of(row) -> list[str]:
    """What the buttons of a row of _maps_shown say: their label, else their tooltip."""
    return [b.get_label() or b.get_tooltip_text() for b in row[1]]


def _install_map(r, name: str, label: str) -> None:
    """The button `label` (Install, Update) of the map `name` clicked and its question accepted,
    the install run to its end and the page read again after it."""
    from openexpress.i18n import _

    (button,) = [b for rows in _maps_shown(r).values() for title, row in rows.items()
                 if title == name for b in row[1] if b.get_label() == _(label)]
    asked, before = len(r.asked), r.win.maps_cache
    button.emit("clicked")
    wait(lambda: len(r.asked) > asked, "the question")
    dialog = r.asked[-1]
    assert turn_until(lambda: dialog.get_mapped() and dialog.get_response_enabled("ok"), 30), (
        "the answer not available")
    _click_answer(dialog, "ok")
    wait(lambda: r.win.maps_cache is not before and not r.win.busy, "the page read again")


def test_an_update_of_a_map_is_activated_under_garmin_express_s_names(review):
    """Update clicked: the activation names the map in the three fields Garmin Express sends."""
    server = MapServer([_north_update()]).holds(*NORTH_NEW)
    r = review("en", WIDE)
    s = _watch_with_maps(r, server, NORTH_OLD)
    _install_map(r, NORTH, "Update")
    (body,) = server.activated
    assert body["installedMaps"] == [{"regionPartNumber": "region of Made-up North",
                                      "mapImagePartNumber": "006-D9001-20",
                                      "activationRequestCode": "code of Made-up North"}]
    for path, _part, data in NORTH_NEW:
        assert (s.storage.root / path).read_bytes() == data


def _north_old_catalog() -> dict:
    """The map North as Garmin's older catalog lists it: its old version, on the device."""
    old = offered_map(NORTH, NORTH_OLD, state=1, version=(2026, 11))
    old["isReinstall"] = True
    return old


def _said(shown) -> dict:
    """The rows _maps_shown gives, by what they say: their subtitle and their buttons."""
    return {group: {title: (row[0], _buttons_of(row)) for title, row in rows.items()}
            for group, rows in shown.items()}


def _check_again(r) -> None:
    """Check Again on the Maps page clicked, the page read again."""
    from gi.repository import Gtk

    (again,) = [w for w in descendants(r.win.sections["maps"].stack)
                if isinstance(w, Gtk.Button) and w.get_label() == "Check Again"]
    before = r.win.maps_cache
    again.emit("clicked")
    wait(lambda: r.win.maps_cache is not before and not r.win.busy, "the maps read again")


def _close_error(r, heading: str) -> str:
    """The error `heading` the window shows closed, as the user closes it; what it says."""
    dialog = r.win.get_visible_dialog()
    assert dialog is not None and dialog.get_heading() == heading
    said = dialog.get_body()
    dialog.close()
    wait(lambda: r.win.get_visible_dialog() is None, "the error closed")
    return said


def test_the_list_of_maps_stands_still_at_refresh_and_check_again(review):
    """Garmin's server answers from two catalogs by turns; the update its first answer offers
    stays on the page after Refresh and after Check Again: nothing is asked for an hour."""
    server = MapServer(*[[_north_update()], [_north_old_catalog()]] * 4)
    r = review("en", WIDE)
    _watch_with_maps(r, server, NORTH_OLD)
    first = _said(_maps_shown(r))
    assert "2026.20 available" in first["On the Device"][NORTH][0]
    assert "Update" in first["On the Device"][NORTH][1]
    for _time in range(2):
        s = session_of(r.root / "maps-asked", SHAPES["watch"])  # detected anew
        s.client.http, s.client.consumer = server, r.win.session.client.consumer
        r.plugged["now"] = s
        r.win.lookup_action("refresh").activate(None)
        wait(lambda s=s: r.win.session is s and not r.win.busy, "the watch opened again")
        assert _said(_maps_shown(r)) == first
        _check_again(r)
        assert _said(_maps_shown(r)) == first
    assert server.asked == ["maps"]


def test_an_activation_is_tried_again_while_the_bar_waits(review, monkeypatch):
    """Update clicked, the activation answered by HTTP 500 twice: the map is installed all the
    same, and the bar moves meanwhile (a wait of the server's, progress.Waiting), said once."""
    from openexpress.progress import Waiting

    pauses = map_pauses(monkeypatch)
    server = MapServer([_north_update()], activations=[500, 500, None]).holds(*NORTH_NEW)
    r = review("en", WIDE)
    s = _watch_with_maps(r, server, NORTH_OLD)
    told, progress = [], r.win.progress
    r.win.progress = lambda message: (told.append(message), progress(message))
    _install_map(r, NORTH, "Update")
    assert len(server.activated) == 3 and pauses == [5, 5]
    assert r.win.get_visible_dialog() is None
    for path, _part, data in NORTH_NEW:
        assert (s.storage.root / path).read_bytes() == data
    waits = [m for m in told if m == "Activating the map on the Garmin server…"]
    assert len(waits) == 1 and isinstance(waits[0], Waiting)


def test_the_update_of_the_last_map_takes_the_old_file_the_maps_shared(review):
    """Three maps with an update, their old versions sharing a file the new ones do not have:
    Update clicked on one after the other, the page read again after each. The file stays until
    the last; the question before that one counts it among the old files to remove."""
    terrain = ("Garmin/D9005011A.img", "006-D9005-11", b"terrain of three maps " * 50)
    old = {f"Made-up Region {n}": (f"Garmin/D901{n}019A.img", f"006-D901{n}-19",
                                   f"old region {n} ".encode() * 60) for n in (1, 2, 3)}
    new = {name: (path.replace("019A", "020A"), part.replace("-19", "-20"), b"new " + data)
           for name, (path, part, data) in old.items()}
    server = MapServer([offered_map(name, [new[name]], state=1, remove=[old[name][0], terrain[0]])
                        for name in old]).holds(*new.values())
    r = review("en", WIDE)
    s = _watch_with_maps(r, server, [*old.values(), terrain])
    counted = []
    for name in old:
        _install_map(r, name, "Update")
        counted.append((re.search(r"Old files to remove: (\d+)", r.asked[-1].get_body())[1],
                        (s.storage.root / terrain[0]).exists()))
    assert counted == [("1", True), ("1", True), ("2", False)]
    for path, _part, data in new.values():
        assert (s.storage.root / path).read_bytes() == data


def _states_of_the_servers(win) -> list[str]:
    """Each state of Garmin's servers from now on, as the dot of `win` would show it."""
    from openexpress import netstatus

    states = []

    def noted():
        states.append(netstatus.state_of(*netstatus.STATUS.counted()))

    netstatus.STATUS.add_listener(noted)
    win.connect("destroy", lambda _w: netstatus.STATUS.remove_listener(noted))
    return states


def test_garmins_servers_are_fine_while_an_activation_is_tried_again(review, monkeypatch):
    """Update clicked, the activation refused twice: the state of Garmin's servers never turns
    red, as the program is still trying; the bar says which try it is from the second on."""
    from openexpress import netstatus

    map_pauses(monkeypatch)
    server = MapServer([_north_update()], activations=[500, 500, None]).holds(*NORTH_NEW)
    r = review("en", WIDE)
    _watch_with_maps(r, server, NORTH_OLD)
    states = _states_of_the_servers(r.win)
    told, progress = [], r.win.progress
    r.win.progress = lambda message: (told.append(str(message)), progress(message))
    _install_map(r, NORTH, "Update")
    assert len(server.activated) == 3
    assert states and set(states) == {netstatus.ONLINE}
    assert [m for m in told if m.startswith("Activating the map")] == [
        "Activating the map on the Garmin server…", "Activating the map… try 2 of 4",
        "Activating the map… try 3 of 4"]
    wait(lambda: r.win.net_label.get_label() == "Online", "the state of Garmin's servers")


@pytest.mark.parametrize("answer, state, words", [
    (500, "server-problem", "Garmin server problem"),
    (requests.ConnectionError("made up"), "offline", "No connection")],
    ids=["server-error", "no-network"])
def test_garmins_servers_have_a_problem_once_the_last_try_of_an_activation_failed(
        review, clock, monkeypatch, answer, state, words):
    map_pauses(monkeypatch)
    server = MapServer([_north_update()], activations=[answer]).holds(*NORTH_NEW)
    r = review("en", WIDE)
    _watch_with_maps(r, server, NORTH_OLD)
    states = _states_of_the_servers(r.win)
    tries, activate = [], server.request

    def request(method, url, **kw):
        if "activate" in url:
            tries.append(list(states))  # the states before this try
            clock.current += timedelta(seconds=1)  # after the last good answer
        return activate(method, url, **kw)

    monkeypatch.setattr(server, "request", request)
    _install_map(r, NORTH, "Update")
    assert len(tries) == 4 and state not in tries[-1]
    assert states[-1] == state and states.count(state) == 1
    wait(lambda: r.win.net_label.get_label() == words, "the state of Garmin's servers")


def test_the_bar_says_the_download_the_activation_the_download_and_the_copy(review):
    """Install clicked: the map is activated once its first file is here, before the others, so
    an activation that fails is known before gigabytes are downloaded; the device comes last."""
    from openexpress.progress import Step

    server = MapServer([offered_map(NORTH, NORTH_NEW)]).holds(*NORTH_NEW)
    r = review("en", WIDE)
    _watch_with_maps(r, server)
    told, progress = [], r.win.progress
    r.win.progress = lambda message: (told.append(
        message.head if isinstance(message, Step) else str(message)), progress(message))
    _install_map(r, NORTH, "Install")
    assert [m for n, m in enumerate(told) if n == 0 or told[n - 1] != m] == [
        "Downloading Made-up North", "Activating the map on the Garmin server…",
        "Downloading Made-up North", "Copying Made-up North to the device"]
    assert server.asked == ["maps", "get D9001020B.typ", "activate", "get D9001020A.img"]


# What the window says of a map Garmin's server did not activate, in English and Polish.
NOT_ACTIVATED = {
    "en": ("Map Not Installed", (
        "Garmin's server did not activate the map (Map activation: server error (HTTP 500)). "
        "Nothing on the device was changed, and what was downloaded is kept. Try again later.")),
    "pl": ("Nie zainstalowano mapy", (
        "Serwer Garmina nie aktywował mapy (Aktywacja mapy: błąd serwera (HTTP 500)). Na "
        "urządzeniu nic się nie zmieniło, a\u00a0to, co pobrano, zostaje. Spróbuj ponownie "
        "później.")),
}


@pytest.mark.parametrize("language, width", [("en", WIDE), ("pl", NARROWEST)],
                         ids=["en-wide", "pl-360"])
def test_a_map_whose_activation_failed_is_still_offered(review, monkeypatch, language, width):
    """Update clicked and the activation answered by HTTP 500: the error says that the device was
    not changed; once it is closed, the map is still on the page with its update and its button,
    though the server's next answer would come from the catalog without it. Pictures: shape
    "activation" in the review."""
    server = MapServer([_north_update()], [_north_old_catalog()], activations=[500]).holds(
        *NORTH_NEW)
    pauses = map_pauses(monkeypatch)
    r = review(language, width)
    r.shape = "activation"
    _watch_with_maps(r, server, NORTH_OLD)
    first = _said(_maps_shown(r))
    _install_map(r, NORTH, "Update")
    heading, said = NOT_ACTIVATED[language]
    shot(r, "failed")
    assert _close_error(r, heading) == said
    assert len(server.activated) == 4 and pauses == [5, 5, 5]
    assert [a for a in server.asked if a.startswith("get ")] == ["get D9001020B.typ"]
    assert _said(_maps_shown(r)) == first
    assert server.asked.count("maps") == 1


def test_the_window_opened_again_shows_the_answer_kept_on_disk(review, clock, tmp_path):
    """The window closed and started again: within the hour the maps are those of the answer on
    disk; after it the server is asked once."""
    from openexpress import answers

    server = MapServer([_north_update()], [_north_old_catalog()])
    asked = []
    for minutes in (0, 30, 31):
        clock.current += timedelta(minutes=minutes)
        answers.ANSWERS.clear()  # another process: what is in memory is gone
        answers.ANSWERS.disk = answers.Disk(tmp_path / "answers")
        r = review("en", WIDE)
        _watch_with_maps(r, server, NORTH_OLD)
        row = _said(_maps_shown(r))["On the Device"][NORTH]
        asked.append((server.asked.count("maps"), "Update" in row[1]))
        unplug(r)
    assert asked == [(1, True), (1, True), (2, False)]


@pytest.mark.parametrize("language, width", [("en", WIDE), ("pl", NARROWEST)],
                         ids=["en-wide", "pl-360"])
def test_a_map_newer_than_the_older_catalog_knows_stays_on_the_device(review, tmp_path, language,
                                                                      width):
    """The watch has North in the version of Garmin's newer catalog and the older one answers,
    which calls it not installed: it stays in On the Device as newer than the version Garmin
    offers, with Remove alone (no Install of the older version beside it), it is not among the
    maps to download, and Maps use counts its files. The same
    from the answer on disk, the window opened again. Pictures: shape "older-catalog" in the
    review."""
    from openexpress import answers
    from openexpress.i18n import _, human_size

    server = MapServer([offered_map(NORTH, NORTH_OLD, version=(2026, 11)),
                        offered_map("Made-up East", [("Garmin/D9005019A.img", "006-D9005-19",
                                                      b"east image")], version=(2026, 11))])
    answers.ANSWERS.disk = answers.Disk(tmp_path / "answers")
    for opened in ("asked", "from-disk"):
        answers.ANSWERS.clear()  # the second time: another process
        r = review(language, width)
        r.shape = "older-catalog"
        _watch_with_maps(r, server, NORTH_NEW, listed=NORTH_NEW)
        shown = _said(_maps_shown(r))
        shot(r, opened)
        newer = _("newer than version {version} Garmin offers").format(version="2026.11")
        if language == "en":
            assert newer == "newer than version 2026.11 Garmin offers"
        assert shown[_("On the Device")][NORTH] == (
            f"TopoActive\u00a0· {newer}", [_("Remove {name}").format(name=NORTH)])
        assert list(shown[_("Available")]) == ["Made-up East"]
        used = human_size(sum(len(data) for _path, _part, data in NORTH_NEW))
        assert _("Maps use {size}").format(size=used) in [
            said for said, _buttons in shown[_("On the Device")].values()]
        unplug(r)
    assert server.asked == ["maps"]


def test_a_map_newer_than_the_older_catalog_knows_is_removed_on_the_page(review):
    """Its trash can clicked: the question names the files that are on the watch, its unlock file
    with them; after Remove they are gone and the map waits for the unplugging."""
    unlock = ("Garmin/D9001020A.gma", "", b"unlock")
    server = MapServer([offered_map(NORTH, NORTH_OLD, version=(2026, 11))])
    r = review("en", WIDE)
    s = _watch_with_maps(r, server, [*NORTH_NEW, unlock], listed=NORTH_NEW)
    (trash,) = _maps_shown(r)["On the Device"][NORTH][1]
    before = r.win.maps_cache
    trash.emit("clicked")
    wait(lambda: r.asked, "the question")
    body = r.asked[-1].get_body()
    names = [path for path, _part, _data in (*NORTH_NEW, unlock)]
    assert sorted(line for line in body.splitlines() if line.startswith("Garmin/")) == sorted(names)
    _click_answer(r.asked[-1], "ok")
    wait(lambda: r.win.maps_cache is not before and not r.win.busy, "the page read again")
    assert not any((s.storage.root / path).exists() for path in names)
    assert _said(_maps_shown(r))["On the Device"][NORTH][0].endswith(
        "will be removed after the device is unplugged")


def _left_behind(r) -> tuple[list, types.SimpleNamespace]:
    """The watch with a map up to date and two old files no map uses, which Garmin's server lists
    to remove; its Maps page open. The files and the session."""
    old = [("Garmin/D9005011A.img", "006-D9005-11", b"terrain " * 9000),
           ("Garmin/D9006019A.img", "006-D9006-19", b"addresses " * 9000)]
    north = _north_old_catalog()
    north["filesToRemove"] += [{"fileName": path} for path, _part, _data in old]
    server = MapServer([north], old_files=old)
    return old, _watch_with_maps(r, server, [*NORTH_OLD, *old])


@pytest.mark.parametrize("language, width", [("en", WIDE), ("pl", NARROWEST)],
                         ids=["en-wide", "pl-360"])
def test_the_old_map_files_are_removed_on_the_page_once_asked(review, language, width):
    """Their row says what they take; its trash can asks, naming them; after Remove they are gone,
    the space and Maps use are read anew and the row is no more. Pictures: shape "old-map-files"
    in the review."""
    from openexpress.i18n import _, human_size

    r = review(language, width)
    r.shape = "old-map-files"
    old, s = _left_behind(r)
    title, group = _("Old Map Files"), _("On the Device")
    said, (trash,) = _maps_shown(r)[group][title]
    assert said == _("{size}, not used by any map on the device").format(size=human_size(162_000))
    assert trash.get_tooltip_text() == _("Remove Old Map Files")
    shot(r, "row")
    before = r.win.maps_cache
    trash.emit("clicked")
    wait(lambda: r.asked, "the question")
    shot(r, "question")
    dialog = r.asked[-1]
    assert dialog.get_heading() == _("Remove Old Map Files?")
    assert dialog.get_body() == "\n".join([
        _("These files will be removed from the device:"),
        *(f"{path} ({human_size(len(data))})" for path, _part, data in old), "",
        _("Garmin's server lists them as old, and no map on the device needs them. They cannot be "
          "downloaded again.")])
    assert all((s.storage.root / path).exists() for path, _part, _data in old)
    _click_answer(dialog, "ok")
    wait(lambda: r.win.maps_cache is not before and not r.win.busy, "the page read again")
    assert not any((s.storage.root / path).exists() for path, _part, _data in old)
    rows = _said(_maps_shown(r))[group]
    assert title not in rows and NORTH in rows
    used = human_size(sum(len(data) for _path, _part, data in NORTH_OLD))
    assert _("Maps use {size}").format(size=used) in [text for text, _buttons in rows.values()]


def test_an_old_map_file_changed_since_the_question_stays(review):
    """Checked again as it is removed: one of them is another file by then, and stays."""
    r = review("en", WIDE)
    old, s = _left_behind(r)
    (trash,) = _maps_shown(r)["On the Device"]["Old Map Files"][1]
    before = r.win.maps_cache
    trash.emit("clicked")
    wait(lambda: r.asked, "the question")
    (s.storage.root / old[0][0]).write_bytes(b"another file")
    _click_answer(r.asked[-1], "ok")
    wait(lambda: r.win.maps_cache is not before and not r.win.busy, "the page read again")
    assert [(s.storage.root / path).exists() for path, _part, _data in old] == [True, False]


def test_old_map_files_that_cannot_be_removed_are_said(review, monkeypatch):
    from openexpress.device.storage import DeviceError

    r = review("en", WIDE)
    old, s = _left_behind(r)
    (trash,) = _maps_shown(r)["On the Device"]["Old Map Files"][1]

    def refused(path):
        raise DeviceError("made up")

    monkeypatch.setattr(s.storage, "_delete", refused)
    trash.emit("clicked")
    wait(lambda: r.asked, "the question")
    question = r.asked[-1]
    _click_answer(question, "ok")
    wait(lambda: r.win.get_visible_dialog() not in (None, question), "the error")
    assert "made up" in _close_error(r, "Old Map Files Not Removed")
    assert all((s.storage.root / path).exists() for path, _part, _data in old)


@pytest.mark.parametrize("language, width", [("en", WIDE), ("pl", NARROWEST)],
                         ids=["en-wide", "pl-360"])
def test_a_map_the_older_catalog_does_not_name_stays_on_the_page(review, language, width):
    """The newer catalog answers, then the older one, which leaves out a map it does not know in
    the version on the device: still in On the Device, named by the header of its image, without
    a button, and Maps use is what it was. Pictures: shape "not-in-the-answer" in the review."""
    from openexpress import answers
    from openexpress.i18n import _, human_size

    name = "Trails <b> & more"
    image = ("Garmin/D9007017A.img", "006-D9007-17", img_header(name.encode(), size=90_000))
    unlock = ("Garmin/D9007017A.gma", "", b"unlock" * 100)
    trails = {**offered_map(name, [image], state=1, remove=[image[0], unlock[0]]),
              "isReinstall": True}
    server = MapServer([_north_old_catalog(), trails], [_north_old_catalog()])
    used = []
    for answer in ("newer", "older"):
        answers.ANSWERS.clear()
        r = review(language, width)
        r.shape = "not-in-the-answer"
        _watch_with_maps(r, server, [*NORTH_OLD, image, unlock], listed=[image])
        rows = _said(_maps_shown(r))[_("On the Device")]
        shot(r, answer)
        used.append([said for said, _buttons in rows.values()
                     if said.startswith(_("Maps use {size}").format(size=""))])
        row = rows[name.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")]
        if answer == "older":
            assert row == (f"{human_size(90_600)}\u00a0· " + _("not on Garmin's current list"), [])
        unplug(r)
    assert used[0] == used[1] and len(used[0]) == 1
    assert server.asked == ["maps", "maps"]


@pytest.mark.parametrize("label", ["Install", "Update"])
def test_a_map_installed_leaves_the_file_shared_with_a_map_newer_on_the_device(review, label):
    """North in the version of Garmin's newer catalog, the older one answering; another map,
    installed or updated on the page, has a file in common with it, which the answer knows only
    in its older version: the newer one stays, and the other map waits for the unplugging."""
    shared = ("Garmin/DA900000.sid", "006-DA900-00", b"shared " * 40)
    newer = (*shared[:2], b"shared, newer " * 30)
    africa = "TopoActive North Africa"
    image = ("Garmin/D9014019A.img", "006-D9014-19", b"africa image " * 60)
    older = ("Garmin/D9014018A.img", "006-D9014-18", b"africa " * 50)
    update = label == "Update"
    server = MapServer([
        offered_map(NORTH, [*NORTH_OLD, shared], version=(2026, 11)),
        offered_map(africa, [image, shared], state=int(update), version=(2026, 11),
                    remove=[older[0], shared[0]] if update else [])]).holds(image, shared)
    r = review("en", WIDE)
    there = [*NORTH_NEW, newer]
    s = _watch_with_maps(r, server, [*there, older] if update else there, listed=there)
    _install_map(r, africa, label)
    for path, _part, data in [*there, image]:
        assert (s.storage.root / path).read_bytes() == data
    assert not (s.storage.root / older[0]).exists()
    assert _said(_maps_shown(r))["On the Device"][africa][0].endswith(
        "will be loaded after the device is unplugged")


# --- the satellite data updated alone (the button of their row) ---------------------------------

CPE_BIN = "Garmin/RemoteSW/CPE.BIN"
HOUR = 3600


def _watch_with_satellite_data(r, hours: float):
    """The made-up watch, not signed in to Garmin Connect, with CPE.BIN as a Forerunner 970 keeps
    it, its data `hours` old: shown by the file manager and over a USB session of openExpress's
    own. Returns what plugs it in (again): its files as the watch keeps them by then, at another
    place on USB."""
    from ptp_fake import FakeDevice

    shape = SHAPES["watch"]
    root = r.root / "satellite"
    make_device(root, shape)
    fake = FakeDevice()
    fake.add("Garmin/GarminDevice.xml", b"<Device/>")
    fake.add(CPE_BIN, seven_days(time.time() - hours * HOUR, 3))
    (root / "Garmin" / "RemoteSW").mkdir()
    place = iter(range(40, 60))

    def plug_in():
        (root / CPE_BIN).write_bytes(_kept(fake))
        s = session_of(root, shape)
        s.storage.usb.address = next(place)
        s.storage.exclusive_ptp = lambda: ptp_opened(fake)
        r.plugged["now"] = s
        r.win.refresh_device()
        wait(lambda: r.win.session is s and not r.win.busy and s.satellite is not None
             and r.win.satellite_row.get_visible(), "the watch opened, its row shown")
        r.win.select_section("watch")  # in a narrow window the list of pages comes first
        wait(lambda: r.win.satellite_row.get_mapped(), "the device page")
        return s

    return fake, plug_in


def _kept(fake) -> bytes:
    return fake.objects[fake.handle(CPE_BIN)].data


def _update_now(r):
    """The button of the row Satellite Data as the user finds it: None while it is not shown."""
    from gi.repository import Gtk

    from openexpress.i18n import _

    found = [w for w in descendants(r.win.satellite_row) if isinstance(w, Gtk.Button)
             and w.get_tooltip_text() == _("Update Satellite Data Now")]
    return found[0] if found and found[0].get_mapped() else None


def _shot_of_the_row(r, state: str) -> None:
    """The row drawn and the page scrolled to it, then the picture; its switch ends the row, as
    the others' do, the button before it."""
    from gi.repository import Gtk

    row = r.win.satellite_row
    scrolled = row.get_ancestor(Gtk.ScrolledWindow).get_vadjustment()
    (switch,) = [w for w in descendants(row) if isinstance(w, Gtk.Switch)]
    scrolled.set_value(scrolled.get_upper())
    turn_until(lambda: scrolled.get_value() >= scrolled.get_upper() - scrolled.get_page_size(), 5)
    button = _update_now(r)
    if button is not None:
        assert turn_until(lambda: button.get_width() > 0 and _left(button, row) + button.get_width()
                          <= _left(switch, row), 5), "the button is not before the switch"
    shot(r, state)


def _left(widget, inside) -> float:
    return widget.compute_bounds(inside)[1].get_x()


def _toasts(monkeypatch) -> list[str]:
    from openexpress.gui.app import MainWindow

    said, real = [], MainWindow.toast
    monkeypatch.setattr(MainWindow, "toast",
                        lambda self, text, *a, **kw: (said.append(text),
                                                      real(self, text, *a, **kw))[1])
    return said


def _click_update(r) -> None:
    """The button clicked once it can be, and its task run to the end."""
    assert turn_until(lambda: _update_now(r) is not None and _update_now(r).get_sensitive(), 30), (
        "the button is not available")
    _update_now(r).emit("clicked")
    assert r.win.busy, "no task started"
    wait(lambda: not r.win.busy, "the task")


@pytest.mark.parametrize("language", ["en", "pl"])
@pytest.mark.parametrize("width", [NARROWEST, WIDE], ids=["360", "wide"])
def test_the_satellite_data_are_updated_alone_from_their_row(review, monkeypatch, width, language):
    """Turned on and updated from the row, without signing in and without a sync: the one request
    is for Garmin's file, nothing is recorded as a sync, and the row says the data is current (a
    watch that keeps CPE.BIN as written has nothing to take in once unplugged); pressed again,
    nothing is asked; plugged in again, its page says the same and the feature stays on."""
    from openexpress import satellite, service, sync

    r = review(language, width)
    r.shape = "satellite"
    said = _toasts(monkeypatch)
    served = seven_days(time.time() - HOUR, 5)
    server = rx_server(monkeypatch, {satellite.RX_FILES[0].url: [rx_answer(served)]})
    fake, plug_in = _watch_with_satellite_data(r, 50)
    with gtk_complaints(("Adwaita", "Gtk", "GLib", "GLib-GObject")) as complaints:
        s = plug_in()
        assert not s.logged_in
        row = r.win.satellite_row
        assert not row.get_active() and _update_now(r) is None
        _shot_of_the_row(r, "off")
        row.set_active(True)
        assert turn_until(lambda: _update_now(r) is not None, 30), "no button once turned on"
        _shot_of_the_row(r, "on")
        _click_update(r)
        assert _kept(fake) == served and server.asked == [satellite.RX_FILES[0].url]
        updated = row.get_subtitle()
        _shot_of_the_row(r, "updated")
        _click_update(r)  # ours waits for the watch: nothing asked, nothing written
        assert len(server.asked) == 1 and _kept(fake) == served
        plug_in()  # the watch keeps the file as written
        current = r.win.satellite_row.get_subtitle()
        _shot_of_the_row(r, "plugged-in-again")
        _click_update(r)
        assert len(server.asked) == 1
    assert list(complaints) == [] and r.win.satellite_row.get_active()
    unit = s.device.unit_id
    assert service.load_last_sync(unit) is None and not sync.synced_here(unit)
    nb = "\u00a0"
    size = f"{len(served) / 1000:.1f}"
    assert (updated, current, said) == {
        "en": (f"Experimental{nb}· the data on the device is current",
               f"Experimental{nb}· the data on the device is current",
               [f"Satellite data updated ({size}{nb}kB)", "Satellite data already current",
                "Satellite data already current"]),
        "pl": (f"Eksperymentalne{nb}· dane na urządzeniu są aktualne",
               f"Eksperymentalne{nb}· dane na urządzeniu są aktualne",
               [f"Zaktualizowano dane satelitarne ({size.replace('.', ',')}{nb}kB)",
                "Dane satelitarne są już aktualne", "Dane satelitarne są już aktualne"]),
    }[language]


def test_the_server_s_wait_is_said_by_the_button_and_the_row(review, monkeypatch):
    from openexpress import satellite

    r = review("en", WIDE)
    said = _toasts(monkeypatch)
    rx_server(monkeypatch, {satellite.RX_FILES[0].url: [rx_answer(b"", 429, retry_after="600")]})
    fake, plug_in = _watch_with_satellite_data(r, 50)
    plug_in()
    before = _kept(fake)
    r.win.satellite_row.set_active(True)
    _click_update(r)
    (text,) = said
    assert text.startswith("Satellite data not updated: Garmin's server asks to wait until ")
    assert r.win.satellite_row.get_subtitle().endswith(text.partition(": ")[2])
    assert _kept(fake) == before


@pytest.mark.parametrize("at_work", [False, True], ids=["idle", "files-copied"])
@pytest.mark.parametrize("language", ["en", "pl"])
def test_the_row_says_the_hidden_files_are_out_of_reach_when_the_watch_is_busy(
        review, monkeypatch, language, at_work):
    """gvfs refuses to unmount the watch as busy. While files are copied to it nothing was tried
    to be written, so the row does not say that writing failed; with nobody at work on it the
    data are updated."""
    from gio_fake import FilesCopied, mounted_by_gvfs

    from openexpress import satellite

    r = review(language, WIDE)
    said = _toasts(monkeypatch)
    served = seven_days(time.time() - HOUR, 5)
    rx_server(monkeypatch, {satellite.RX_FILES[0].url: [rx_answer(served)]})
    fake, plug_in = _watch_with_satellite_data(r, 50)
    s = plug_in()
    before = _kept(fake)
    gvfs = mounted_by_gvfs(monkeypatch, s.storage, fake, left_job=True,
                           answers=FilesCopied() if at_work else None)
    r.win.satellite_row.set_active(True)
    _click_update(r)
    if at_work:
        why = {"en": "not updated: the device's hidden files cannot be reached here",
               "pl": "nie zaktualizowano: ukryte pliki urządzenia są tu niedostępne"}[language]
        assert r.win.satellite_row.get_subtitle().replace("\u00a0", " ").endswith(why)
        assert why.partition(": ")[2] in said[-1].replace("\u00a0", " ")
        assert _kept(fake) == before and gvfs.forced == 0 and gvfs.mounted
    else:
        assert _kept(fake) == served and gvfs.forced == 1


def test_while_a_sync_runs_elsewhere_the_button_says_so(review, monkeypatch):
    """Another process syncs (the background service): nothing is asked or written."""
    from openexpress import service
    from openexpress.gui.app import MainWindow

    told = []
    monkeypatch.setattr(MainWindow, "error", lambda self, heading, text, *a, **kw: told.append(
        (heading, text)))
    r = review("en", WIDE)
    server = rx_server(monkeypatch, {})
    fake, plug_in = _watch_with_satellite_data(r, 50)
    plug_in()
    before = _kept(fake)
    r.win.satellite_row.set_active(True)
    with service.sync_lock():
        _click_update(r)
    assert told == [("Satellite Data Not Updated",
                     "A sync is already running in another process.")]
    assert server.asked == [] and _kept(fake) == before
