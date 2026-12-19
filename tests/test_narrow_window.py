"""The window at its narrowest (MIN_WINDOW: 360 px), side panel folded: every page of the
device view and the start page fit, in English and in longer languages.

The real window, on the tests' hidden display, holds stand-ins: an Edge 1050 with a beta
update, long component names, maps, apps and music. Nothing asks a device or a server."""
import json
import math
import os
import re
import shutil
import time
import types
import uuid
from datetime import datetime, timedelta

import pytest
from fakes import (
    DRIVE_MAP,
    DRIVE_NEW_MAP,
    DRIVE_SPACE,
    Waits,
    busy_words,
    colours_of,
    descendants,
    device_session,
    fill_remembered,
    gpx_file,
    gpx_route,
    gpx_track,
    gpx_waypoint,
    in_language,
    journal_activity,
    journal_connection,
    on_screen,
    program_style,
    record_sync,
    start_section,
    turn_until,
    window_picture,
)
from fakes import iterate as _iterate

from openexpress import catalogs, i18n
from openexpress.i18n import _, human_size, ngettext, pgettext

NARROWEST = 360  # the width of gui_settings.MIN_WINDOW
FONT = "Adwaita Sans 11"  # GNOME's: the widths are measured in it
# The widest common title bar: three buttons of the window (as on Fedora's GNOME, which the
# window was measured on); GNOME's own default has only "close".
DECORATION = "appmenu:minimize,maximize,close"
UNIT = 3000000001
LANGUAGES = ["en", "pl", "de", "fr", "es", "cs"]  # also those with long words
# Known not to fit in one language (strict: once it fits, the mark goes).
TILE_TOO_NARROW = pytest.mark.xfail(strict=True, reason=(
    "in German the state and day at the bottom of a tile need more than a third of a line of a "
    "window 1000 px wide: two tiles a line, not three"))


def _languages_but(marks: dict) -> list:
    """LANGUAGES, those in `marks` with their mark."""
    return [pytest.param(x, marks=marks[x]) if x in marks else x for x in LANGUAGES]

pytestmark = [
    pytest.mark.needs_display,
    # PyGObject's own (gi/events.py) while the test turns the GLib main loop; not our code.
    pytest.mark.filterwarnings("ignore:'asyncio.*:DeprecationWarning"),
]


@pytest.fixture(scope="module", autouse=True)
def every_language(tmp_path_factory):
    """The languages of these tests that are not in LINGUAS too, from po/: their catalogs are
    built beside the others, for the tests of this module alone."""
    made, po = tmp_path_factory.mktemp("locale"), tmp_path_factory.mktemp("po")
    shutil.copytree(i18n.LOCALE_DIR, made, dirs_exist_ok=True)
    more = [x for x in LANGUAGES if x != "en" and x not in catalogs.languages()]
    (po / "LINGUAS").write_text("\n".join(more) + "\n")
    for language in more:
        shutil.copy(catalogs.PO / f"{language}.po", po)
    catalogs.build(made, po)
    before, i18n.LOCALE_DIR = i18n.LOCALE_DIR, made
    yield
    i18n.LOCALE_DIR = before


def _device(description, version, part):
    from openexpress import music

    media = {*music.KINDS.values(), music.PLAYLIST}
    return types.SimpleNamespace(
        description=description, software_version_str=version, part_number=part,
        unit_id=UNIT, targets=lambda datatype: (
            [types.SimpleNamespace(path="Music", extension="mp3")] if datatype in media
            else []))


def _session(device, drive=False, space=(52_140_000_000, 64_000_000_000)):
    """`space`: free and total, which every page of the device reads alike (the device page,
    the Maps page, Device Status)."""
    storage = types.SimpleNamespace(free_space=lambda: space[0], capacity=lambda: space[1])
    client = types.SimpleNamespace(auth=types.SimpleNamespace(display="name@example.com"),
                                   consumer=object(), http=None)
    # On the account, its primary wearable: the row "Primary Wearable" is measured too
    # (in Polish its title is long).
    account = [{"unitid": device.unit_id, "primaryactivitytrackersettingcapable": True,
                "primaryactivitytrackerindicator": True}]
    return device_session(device=device, storage=storage, client=client, logged_in=True,
                          ownership_error=None, account_devices=account,
                          mass_storage=drive, diagnostics=_device_errors())


def _device_errors():
    """A crash the device logged lately, its hidden crash logs and five memory dumps."""
    from openexpress import diagnostics

    crash = diagnostics.ErrorEntry("RTL Trap", datetime(2026, 10, 20, 22, 24, 6), "0x003",
                                   "0x10000abc", "2301", "err_log.bak")
    return diagnostics.AtOpen([crash], [("Garmin/Debug/dump/RAM.zip", 8_090_553)] * 5, True)


def _status_facts():
    """The page Device Status at its fullest: crashes of the same error and updates, more than
    it shows at first (Show All as its last row in the narrowest window), every kind of file,
    older dumps and an update the device did not install, its copies and its hidden crash
    logs."""
    from openexpress import status
    from openexpress.crashes import Crash

    now = datetime(2026, 10, 21, 12, 0)
    crashes = [Crash(now - timedelta(days=d), software="23.39", error="0x003",
                     program_counter="0x10000abc", screen="2886,2500,2502", errnum="0x1a2b3c4d")
               for d in (2, 9, 21, 25, 40, 60)]
    when = [(now - timedelta(days=d)).astimezone().isoformat(timespec="seconds")
            for d in (150, 30, 1)]
    lines = [{"time": t, "software": v} for t, v in zip(when, ("23.37", "23.38", "23.39"),
                                                          strict=True)]
    update = _update("Oprogramowanie systemu GPS z bardzo długą nazwą", "6.20", "GARMIN/GPS.GCD",
                     4_100_000, on_device=True)
    return status.Facts(
        free=12_400_000_000, capacity=31_100_000_000,
        categories={"maps": 17_200_000_000, "activities": 52_000_000, "music": 410_000_000,
                    "apps": 12_000_000, "courses": 305_000, "updates": 9_100_000,
                    "logs": 61_000_000, "system": 930_000_000},
        counted_at=now - timedelta(minutes=10), crashes=crashes, errors_known=True,
        dumps=[("GARMIN/Debug/dump/RAM.zip", 9_000_000, 1_700_000_300.0),
               ("GARMIN/Debug/dump/RAM_bak1.zip", 8_000_000, 1_700_000_200.0)],
        events=status.events(crashes, lines, (now - timedelta(days=200)).timestamp()),
        hidden_logs=True,
        copies=(12, 3_100_000, now - timedelta(hours=3)), not_installed=[update],
        has_diagnostics=True)


def _update(name, version, path, size, beta=False, system=False, reinstall=False,
            on_device=False):
    from openexpress import updates

    return updates.SoftwareUpdate(
        part_number="006-V4440-00" if system else "006-D0000-00", name=name, version=version,
        severity="Recommended", is_primary=system, is_reinstall=reinstall,
        restart_required=False, device_path=path, url="", md5=None, size=size, order=0,
        on_device=on_device, release_state="public_beta_phased_rollout" if beta else "live")


def _updates(copied: bool):
    """A beta of the system software (to install, or copied already) with long names of
    components around it."""
    items = [
        _update("Edge 1050 Software Bundle", "33.13", "Garmin/GUPDATE.GSP", 97_700_000,
                beta=True, system=True, on_device=copied),
        _update("Map Region Grouping file", "2.31", "Garmin/MapRegionGrouping.db", 212_000),
        _update("Wi-Fi, Bluetooth and ANT+ connectivity firmware", "11.20",
                "Garmin/RemoteSW/GUPDATE_WIFI_BT_ANT.GCD", 1_820_000)]
    for name, path in (("Time Zone Map", "Garmin/RemoteSW/gmaptz.img"),
                       ("Garmin Golf Course Database Information Update",
                        "Garmin/RemoteSW/GolfCourses.img")):
        items.append(_update(name, "41.00", path, 683_000, reinstall=True))
    if copied:
        # For the file of the copied one: it waits, with the name of that one.
        items.append(_update("Instinct 2/2S GPS Software", "6.70", "Garmin/GUPDATE.GSP",
                             1_200_000))
    else:
        # Copied before and offered again, its file changed since: the longer of its notes.
        items[2].copied_at = datetime(2026, 10, 30, 22, 5).timestamp()
        items[2].changed_on_device = True
    return items


def _hidden_inside_updates(writable=False):
    """A watch's software, a map support file and several updates whose folders the watch hides
    inside a folder that is seen, some of them among the components to reinstall: not installed
    (the group says why once, each row in short, its button off), or `writable` through
    openExpress's own session (as any other)."""
    items = [_update("Made-up Watch Software Bundle", "24.20", "Garmin/GUPDATE.GSP", 61_800_000,
                     system=True),
             _update("Made-up Audio Prompt Bundle, extended voices", "2.18",
                     "GARMIN/PROMPTS/prompt_bundle.hvm", 154_300_000),
             _update("Made-up Speech Model", "3.10", "Garmin/ASR/Updates/m0000001.srd",
                     12_400_000),
             _update("Made-up Keyboard Model", "1.40", "Garmin/KBD/Updates/k0000001.bin",
                     2_100_000),
             _update("Map support file", "2.70", "Garmin/SID/D0000300.sid", 65_100),
             _update("Made-up Font", "5.20", "Garmin/ExtData/f0000001.fnt", 3_600_000,
                     reinstall=True, on_device=True),
             _update("Made-up Activity Videos", "1.10", "Garmin/RemoteSW/v0000001.zvp",
                     8_800_000, reinstall=True, on_device=True)]
    for u, folder in zip(items[1:4], ("Garmin/Prompts", "Garmin/ASR/Updates",
                                      "Garmin/KBD/Updates"), strict=True):
        u.hidden_inside = folder
    items[5].hidden_inside = "Garmin/ExtData"
    for u in items:
        u.folder_writable = writable and u.hidden_inside is not None
    return items


def _maps():
    from openexpress.maps import MapFile, UniversalMap
    from openexpress.ownmaps import Overview, OwnMap

    def a_map(name, version, region, size, state, reinstall=True, waiting=None):
        return UniversalMap(name=name, map_type="TopoActive", state=state,
                            is_reinstall=reinstall, can_uninstall=state == 1, version=version,
                            region=region, identifier={},
                            files=[MapFile("Garmin/x.img", "u", None, size)],
                            files_to_remove=[], hosts=[], waiting=waiting)

    maps = [a_map("TopoActive Europe", "2025.20", "Europe", 8_200_000_000, 1),
            a_map("Garmin Cycle Map Europe", "2025.20", "Europe", 2_100_000_000, 1,
                  reinstall=False),
            a_map("TopoActive Middle America", "2025.20", "Americas", 1_300_000_000, 1,
                  waiting="install"),
            a_map("TopoActive Middle East and North Africa", "2025.20", "Africa",
                  3_400_000_000, 0),
            a_map("TopoActive Australia and New Zealand", "2025.20", "Oceania",
                  3_400_000_000, 0)]
    own = Overview(folder="Garmin", maps=[OwnMap("berlin.img", 41_200_000, "Berlin"),
                                          OwnMap("openfietsmap.img", 812_000_000,
                                                 "OpenFietsMap Benelux 2025")],
                   removable={"berlin.img"}, foreign={"openfietsmap.img"})
    return (maps, len(maps)), own


def _apps():
    from openexpress.ciq import (
        PRELOADED_PREFIX,
        STORE_APP_ID,
        InstalledApp,
        InstalledState,
        StoreApp,
    )

    ids = (uuid.UUID(int=n) for n in range(1, 10))

    def store(name, kind, version):
        return InstalledApp(app_id=next(ids), app_type=kind, name=name, disabled=False,
                            version=version, filename="ABCDEF12", size=265_493)

    weather = store("Weather Forecast & Radar Widget Pro", 2, 41)
    built_in = [InstalledApp(app_id=uuid.UUID(f"{PRELOADED_PREFIX}-0000-0000-{i:012d}"),
                             app_type=8, name=name, disabled=False)
                for i, name in enumerate(("Running", "Open Water Swim", "Backcountry Snowboard"))]
    state = InstalledState(apps=[InstalledApp(app_id=STORE_APP_ID, app_type=1,
                                              name="Connect IQ Store", disabled=False),
                                 store("Spotify", 7, 73), weather, store("Face It", 3, 42),
                                 *built_in],
                           available_space=66_000_000, available_slots=27)
    account = [StoreApp(next(ids), "Garmin Coach Training Plans Companion",
                        "Garmin Ltd or its subsidiaries", "watch-app", 238_504, 3, "3.0.2",
                        False)]
    # The update asks for new permissions: the longest line of an app.
    return state, account, [types.SimpleNamespace(app_id=weather.app_id, version_name="4.2.0",
                                                  permissions_changed=True)]


def _music():
    from openexpress.music import DeviceMedia

    return ([DeviceMedia("Music/Wykonawca z długą nazwą/Album/Utwór o długim tytule.mp3",
                         8_100_000, "track"),
             DeviceMedia("Podcasts/Podcast/Odcinek 12.mp3", 40_000_000, "podcast")],
            ["Music/Ulubione na trening biegowy.m3u8"])


def _activities():
    """What the Activities page shows: the longest Polish name of a sport, the longest state, a
    copy in a backup, and more to read (the button below the rows)."""
    from openexpress import activities, fit

    def read(name, found, source=activities.Source.DEVICE, backup=None):
        return activities.Read(activities.Activity(source, f"GARMIN/Activity/{name}", name, 1,
                                                   1.0, backup), found)

    start = int(datetime(2026, 12, 31, 23, 59).timestamp())
    reads = [
        read("ski.fit", fit.ActivitySummary(fit.FileState.DAMAGED, start=start, sport=13,
                                            timer_time=35_999.0, distance=123_456.0, ascent=9_999,
                                            has_positions=True),
             activities.Source.BACKUP, datetime(2026, 12, 31, 23, 59)),
        read("writing.fit", fit.ActivitySummary(fit.FileState.STILL_BEING_WRITTEN, created=start)),
        read("notes.fit", None),
    ]
    return types.SimpleNamespace(read=reads, left=30, listing=[r.activity for r in reads] * 11,
                                 only_in_backups=11)


def _tiles():
    """Tiles of devices connected, remembered and only on the account, with the words under
    their names as the window makes them."""
    from openexpress.devicelist import Tile
    from openexpress.gui.start_window import account_subtitle, choice_subtitle, remembered_subtitle
    from openexpress.known_devices import KnownDevice

    def tile(name, part, connected, last_seen=None, on_account=False):
        return Tile(name, part, "23.39", "mtp" if connected else None, connected, on_account,
                    False, last_seen, part, None, None)

    def connected(kind):
        return choice_subtitle(types.SimpleNamespace(
            found=types.SimpleNamespace(kind=kind), ok=True, software_version="23.39"))

    seen = time.time() - 86400
    venu = KnownDevice(UNIT, "Venu 2", "006-B3703-00", "19.05", "mtp", seen, seen)
    return [(tile("fēnix 8 - 47mm, Solar", "006-B4532-00", True), connected("mtp")),
            (tile("Edge 1050", "006-B4440-00", True), connected("mtp")),
            (tile("Varia RTL515", "006-B3592-03", True), connected("ums")),
            (tile("Venu 2", "006-B3703-00", False, seen), remembered_subtitle(venu)),
            (tile("epix (Gen 2)", "006-B3943-00", False, on_account=True),
             account_subtitle({"software_version": "27.18"}))]


EDGE = ("Edge 1050", "33.11", "006-B4440-00")
FENIX = ("fēnix 8 - 47mm, Solar", "23.39", "006-B4532-00")
INREACH = ("inReach Mini 2", "5.05", "006-B3968-00")
# A car navigator that hides its .System from MTP: what its pages show (the listing of one in the
# made-up values below).
# Its GarminDevice.xml's description, the name the window and the command line show (its
# software's name on the update server is "Drive 53").
NAVIGATOR = ("Drive 53 EX", "8.50", "006-B4449-00")
# Its free space and capacity, the same on its Maps page and its Device Status.
NAVIGATOR_SPACE = DRIVE_SPACE


def _navigator_updates(read: bool = False, current: bool = False):
    """As a Drive 53 EX is offered: its software and its time-zone map in
    .System, which the listing does not show, 140 voices and vehicles it does not have
    (add-ons) and 27 components already on it. `read`: .System read through openExpress's own
    session, both files there of another size than offered. `current`: once it installed both
    (software 9.00), as reinstalls with their files there at the size offered: 29 components
    already on it."""
    from openexpress import hidden_folders

    def offered(name, version, path, size, part, hidden=None, add_on=False, reinstall=False,
                same=None, installed=None, severity="Recommended", eula=""):
        u = _update(name, version, path, size, system=part == NAVIGATOR[2], reinstall=reinstall)
        u.part_number, u.model_part_number, u.hidden_folder = part, NAVIGATOR[2], hidden
        u.installed_version, u.severity, u.eula_url = installed, severity, eula
        if hidden and read:
            u.hidden_session, u.hidden_size_same = hidden_folders.READ, same
            u.on_device = same is True and not u.is_system
        if add_on:
            u.severity, u.product_installed = "Optional", False
        return u

    add_ons = [offered(f"Made-up Voice {n}", "2.00", f"Voice/Voice_{n}.vpm", 4_100_000,
                       f"006-D0{400 + n:03d}-00", add_on=True) for n in range(140)]
    reinstalls = [offered(f"Made-up Component {n}", "2.20", f"Vehicle/Component_{n}.srf", 52_000,
                          f"006-D1{100 + n:03d}-00", reinstall=True) for n in range(27)]
    return [
        offered("Drive 53", "9.00", ".System/B444900.update", 64_655_360, NAVIGATOR[2],
                hidden=".System", same=current, installed="9.00" if current else "8.50",
                severity="Critical", reinstall=current),
        # Garmin's server gives the time zone map a license, as the real Drive's question shows.
        offered("Time Zone Map", "43.00", ".System/gmaptz.img", 582_656, "006-D1074-00",
                hidden=".System", same=current, installed="43.00" if current else "41.00",
                reinstall=current, eula="https://example.org/made-up-eula"),
        *add_ons, *reinstalls]


def _older_component(name, on_device, offered, path, size, part, state, severity="Recommended"):
    """A reinstall of an older version than the device lists, in `state` (updates.OLDER_…)."""
    from openexpress import updates

    u = _update(name, offered, path, size, reinstall=True)
    u.part_number, u.installed_version, u.severity = part, on_device, severity
    u.older_offer = getattr(updates, state)
    return u


def _edge_reinstalls():
    """The components of an Edge 1050 with software 33.21 offered again: its Emoji Font, which
    its GarminDevice.xml lists as 2.10 and Garmin offers as 2.00, the very same file (as the real
    one is, byte for byte), next to one Garmin offers newer and one at the same version."""
    newer = _update("ETYP", "2.60", "Garmin/ETYP/ETYP.bin", 245_000, reinstall=True)
    newer.installed_version = "2.40"
    same = _update("Map Region Grouping", "2.28", "Garmin/Maps/MapRegionGrouping.db", 2_442_874,
                   reinstall=True)
    same.installed_version = "2.28"
    return [newer, same, _older_component(
        "Emoji Font, Twemoji Extended 20px RGB565", "2.10", "2.00", "Garmin/FNT/006-D8168-19.fnt",
        3_151_801, "006-D8168-19", "OLDER_SAME_FILE")]


def _navigator_older_vehicles():
    """Its three default vehicles, which its GarminDevice.xml lists as 2.40 and Garmin offers as
    2.20.0, in the three states a check of their files can end in (made up: which of them the
    real Drive's are is not known)."""
    return [_older_component(f"Vehicle, {name}", "2.40", "2.20.0", f"Vehicle/{file}", 1_200_000,
                             part, state, severity="Unspecified")
            for name, file, part, state in (
                ("3D Arrow-Blue", "triangle_blue.srf", "006-D0578-00", "OLDER_DIFFERS"),
                ("Compact-Blue", "euro_blue.srf", "006-D0578-01", "OLDER_SAME_FILE"),
                ("Monster Truck-Blue", "truck_blue.srf", "006-D0578-02", "OLDER_NOT_COMPARED"))]


def _navigator_maps(read: bool = False):
    """Its City Navigator as a Drive 53 EX has it: listed by Garmin's server with
    an update (2027.20, 8.3 GB of files), its files in four folders of .System, which the
    listing does not show; `read`: read through openExpress's own session, its files there
    taking 7.6 GB (fakes.DRIVE_MAP, each folder's in one file here). Its own maps' folder, Map,
    is at the top level, which ordinary MTP does not show: nothing is added there."""
    from openexpress.maps import MapFile, UniversalMap
    from openexpress.ownmaps import Overview

    names = {"Map": "D0000001A.img", "JCV": "D0000001B.jcv", "SID": "D0000001C.sid",
             "SQLite": "D0000001D.db"}
    files = [MapFile(f".System/{folder}/{name}", "u", None, DRIVE_NEW_MAP[folder])
             for folder, name in names.items()]
    on_the_device = {f".System/{folder}/{name}".casefold(): DRIVE_MAP[folder]
                     for folder, name in names.items()}
    m = UniversalMap(name="City Navigator North America NT", map_type="City Navigator",
                     state=1, is_reinstall=False, can_uninstall=True, version="2027.20",
                     region="Americas", identifier={}, files=files, files_to_remove=[], hosts=[],
                     unseen=not read, hidden_folder=".System",
                     device_sizes=on_the_device if read else None)
    return ([m], 1), Overview("Map", [], set(), hidden_folder="Map")


def _navigator_status_facts():
    """Device Status of the navigator once .System was read: its maps and its update files
    counted from what the session read, the rest of the used space "system"; no diagnostics."""
    from openexpress import status

    now = datetime(2026, 10, 21, 12, 0)
    return status.Facts(
        free=NAVIGATOR_SPACE[0], capacity=NAVIGATOR_SPACE[1],
        categories={"maps": DRIVE_MAP["Map"], "updates": 65_344_512, "system": 2_774_655_488},
        counted_at=now - timedelta(minutes=2), crashes=[], errors_known=False, dumps=None,
        events=[], hidden_logs=False, copies=(0, 0, None), has_diagnostics=False,
        recounted=True)


def _map_not_read():
    """A map of a long name whose folder was not read (its state the longest a map has)."""
    from openexpress import maps as mp

    m = mp.UniversalMap(name="Made-up City Navigator Europe NTU", map_type="Universal", state=1,
                        is_reinstall=True, can_uninstall=False, version="2026.20", region="EU",
                        identifier={}, files=[], files_to_remove=[], hosts=[])
    m.unseen = True
    return m


def _fill(win, page: str) -> str:
    """Builds `page` of the device view as the window does; returns its section."""
    from openexpress import sync
    from openexpress.gui.app import MainWindow

    drive = page.endswith("-drive")
    model = (INREACH if drive else NAVIGATOR if page.endswith("-navigator")
             else EDGE if page.startswith(("device", "updates")) else FENIX)
    win.session = _session(_device(*model), drive=drive,
                           **({"space": NAVIGATOR_SPACE} if model is NAVIGATOR else {}))
    if model is NAVIGATOR:
        # Garmin Connect does not take its data (connect support: Disabled): no Sync.
        from openexpress import service

        win.session.sync_refusal = service.CONNECT_DISABLED
    if page == "device-refused-drive":
        # Not synced, with the longest of the reasons in place of the sync.
        win.session.drive_refusal = ("no-unit-info",
                                     "Device info: network error (made-up connection refused)")
    if page == "device-primary-other":
        # Another device of the account is its primary wearable: Set as Primary offered.
        win.session.account_devices = [
            {"unitid": UNIT, "primaryactivitytrackersettingcapable": True,
             "primaryactivitytrackerindicator": False},
            {"unitid": UNIT + 1, "productdisplayname": "Made-up Venu",
             "primaryactivitytrackerindicator": True}]
    if page == "device-readings":
        # The readings of the account at their fullest: three sensors, one low, their row
        # opened, and the device's solar charging; asked at once.
        win.session.account_devices[0].update({"solarpanelutilizationcapable": True,
                                               "deviceid": 91234567})
        win.session.client.account_sensors = lambda: [
            {"devicename": "Made-up Rear Light With a Long Name", "batterystatus": "CRITICAL",
             "lastconnected": "2026-10-19T08:00:00.0"},
            {"devicename": "Made-up Heart Rate Strap", "batterylevel": 80,
             "lastconnected": "2026-10-21T09:00:00.0"},
            {"devicename": "Made-up Speed Sensor", "batterystatus": "CHARGING"}]
        win.session.client.solar_gain = lambda device, start, end: [
            {"localconnectdate": end.isoformat(), "totalactivitytimegainedms": 15_000_000}]

        def at_once(fn, done, failed=None):
            try:
                result = fn()
            except Exception as e:  # noqa: BLE001 - as in_background
                if failed is not None:
                    failed(e)
                return
            done(result)
            if win.sensors_list is not None:
                win.sensors_list.set_expanded(True)

        win.in_background = at_once
    if page == "device-off-account":
        # Not on the account, no picture from unit-info: Get Picture From Account offered.
        from openexpress.connect import NotAccountDevice

        win.session.ownership_error = NotAccountDevice("not on the account")
        win.account_picture_offer = win.session
    win.update_state = "ready" if page == "device-update-copied" else "available"
    win.update_count = 1
    # The one update to install: the longest name of a component ("Device Software"), and so
    # none of the device's software.
    win.update_only = _updates(copied=False)[2]
    win.update_system = False
    win.map_state, win.map_update_count = "available", 1
    if page == "device-maps-noted":
        # The longest state a map is named with in the row "Maps", under the count of updates.
        win.maps_noted = [_map_not_read()]
    sync.SyncState(UNIT).save()  # synced here before
    record_sync(UNIT, uploaded=8, downloaded=4, skipped_known=3, errors=[], lines=[])
    for section in win.sections.values():
        section.clear()  # a page built before in this window goes
    key = {"device": "watch"}.get(page.split("-")[0], page.split("-")[0])
    shown = None
    if key == "watch":
        MainWindow.show_overview(win)
    elif page in ("updates-navigator", "updates-read-navigator", "updates-current-navigator"):
        current = page == "updates-current-navigator"
        if current:
            win.session.device.software_version_str = "9.00"
        MainWindow.show_updates(win, _navigator_updates(read="read" in page or current,
                                                        current=current))
    elif page == "updates-older-navigator":
        win.session.device.software_version_str = "9.00"
        MainWindow.show_updates(win, _navigator_updates(read=True, current=True)
                                + _navigator_older_vehicles())
    elif page == "updates-older":
        win.session.device.software_version_str = "33.21"
        MainWindow.show_updates(win, _edge_reinstalls())
    elif page == "updates-hidden-inside":
        MainWindow.show_updates(win, _hidden_inside_updates())
    elif page == "updates-hidden-writable":
        MainWindow.show_updates(win, _hidden_inside_updates(writable=True))
    elif key == "updates":
        MainWindow.show_updates(win, _updates(copied="copied" in page), beta=True)
    elif page == "maps-none":
        MainWindow.show_maps(win, ([], 0), None)
    elif page in ("maps-navigator", "maps-read-navigator"):
        MainWindow.show_maps(win, *_navigator_maps(read="read" in page), space=NAVIGATOR_SPACE)
    elif key == "maps":
        # With the row of the space, as the page has it once the maps are read.
        storage = win.session.storage
        MainWindow.show_maps(win, *_maps(), space=(storage.free_space(), storage.capacity()))
    elif key == "apps":
        MainWindow.show_apps(win, _apps())
    elif key == "music":
        MainWindow.show_music(win, _music(), free=win.session.storage.free_space())
    elif key == "activities":
        MainWindow.show_activities(win, _activities())
    elif key == "courses":
        MainWindow.show_courses(win, _courses(empty=page == "courses-empty",
                                              uncounted=page == "courses-uncounted"))
    elif page == "status-navigator":
        # Without diagnostic data: the page of information it names, as show_loaded shows it.
        shown = MainWindow.show_status(win, _navigator_status_facts())
    elif key == "status":
        MainWindow.show_status(win, _status_facts())
    win.sections[key].show(shown or "content")
    win._update_actions()
    win._update_banner()
    return key


def _waiting_gpx():
    """A file waiting for the device: a long track's name, a route and waypoints."""
    from pathlib import Path

    from openexpress import course_gpx

    data = gpx_file(gpx_track("Trójmiejski Park Krajobrazowy dookoła") + gpx_route()
                    + gpx_waypoint() + gpx_waypoint("Schronisko"))
    return course_gpx.parse(data.encode(), Path("Trojmiejski_Park_Krajobrazowy.gpx"))


def _courses(empty: bool, uncounted: bool = False):
    """Courses with long Polish names and both chips, one whose file says nothing, a file
    waiting and the saved locations (`uncounted`: they could not be counted); or none at
    all."""
    from openexpress import courses

    if empty:
        return courses.Overview("Garmin/NewFiles", [], [], 0)
    made = 1_761_000_000
    folder = "GARMIN/Courses"
    found = [
        courses.Course("Petla.fit", f"{folder}/Petla.fit", 5000,
                       "Pętla wokół Kamiennej Góry przez Przełęcz Kowarską", 154_800.0, 2_120,
                       made, courses.ORIGIN_OPENEXPRESS),
        courses.Course("Sopot.fit", f"{folder}/Sopot.fit", 5000,
                       "Sopot – Wejherowo przez Trójmiejski Park Krajobrazowy", 41_800.0, 310,
                       made, courses.ORIGIN_CONNECT),
        courses.Course("Bez_nazwy_kursu_zapisany_przez_urzadzenie.fit",
                       f"{folder}/Bez_nazwy_kursu_zapisany_przez_urzadzenie.fit", 5000, None,
                       None, None, None, None)]
    waiting = [courses.Waiting("Trojmiejski_Park_Krajobrazowy.GPX",
                               "GARMIN/NewFiles/Trojmiejski_Park_Krajobrazowy.GPX", 900,
                               _waiting_gpx())]
    if uncounted:
        return courses.Overview("Garmin/NewFiles", found, waiting, None, ("locations",))
    return courses.Overview("Garmin/NewFiles", found, waiting, 1234, locations_file=True)


@pytest.fixture
def narrow_window(monkeypatch, clock):
    """A function that gives the real window in the language asked for, folded (narrower than
    its breakpoint) unless a wider `width` is asked for; nothing is detected, loaded or asked.
    The window's words of time are told by the made-up clock. GTK's settings and the language
    are put back afterwards."""
    from gi.repository import Gtk

    from openexpress import i18n
    from openexpress.gui.app import MainWindow

    families = {f.get_name() for f in Gtk.Label().get_pango_context().get_font_map()
                .list_families()}
    if FONT.rsplit(" ", 1)[0] not in families:
        pytest.skip(f"the widths are measured in GNOME's font, {FONT}, not installed here")
    for name in ("_start", "_want_account", "_show_device_picture", "_check_updates_quietly",
                 "_check_maps_quietly", "_load_app_icons", "_fetch_account", "_on_mount_added",
                 "_on_mount_removed", "_remember_geometry"):
        monkeypatch.setattr(MainWindow, name, lambda self, *a, **kw: None)
    monkeypatch.setattr(MainWindow, "load_section", lambda self, key, force=False: None)
    monkeypatch.setattr(MainWindow, "_poll_usb", lambda self, clock=None: False)
    monkeypatch.setattr(MainWindow, "_background_enabled", lambda self: False)
    this_device = types.SimpleNamespace(unit_id=UNIT, is_this_device=True, name="")
    monkeypatch.setattr(MainWindow, "_show_primary_training", lambda self, row: row.set_subtitle(
        MainWindow._primary_training_text(this_device)))
    settings = Gtk.Settings.get_default()
    # Without animations a page that slides in is where it stops as soon as it is shown, so
    # what lies past the window is measured, not a page on its way.
    changed = {"gtk-font-name": FONT, "gtk-xft-dpi": 96 * 1024,
               "gtk-decoration-layout": DECORATION, "gtk-enable-animations": False}
    windows = []

    def make(language, width=400):
        i18n.setup(language)
        for name, value in changed.items():
            settings.set_property(name, value)
        program_style()
        win = MainWindow(None)
        windows.append(win)
        win.set_default_size(width, 800)
        win.present()
        # The hidden screen counts the window's frame into the size asked for (360 gave 350):
        # asked again with the difference, so that the window is as wide as asked, as the
        # narrowest real window is (MIN_WINDOW), and every frame of it too.
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline and win.get_width() <= 0:
            _iterate(0.01)
        if win.get_width() != width:
            win.set_default_size(width + (width - win.get_width()), 800)
            while time.monotonic() < deadline and win.get_width() != width:
                _iterate(0.01)
        assert win.get_width() == width, f"the window is {win.get_width()} px wide, not {width}"
        folded = width <= 620  # the window's breakpoint (620sp); wider, the side panel stays
        while time.monotonic() < deadline and win.split.get_collapsed() is not folded:
            _iterate(0.01)
        assert win.split.get_collapsed() is folded, "the window did not take its width"
        return win

    try:
        yield make
    finally:
        for win in windows:
            win.destroy()
        for name in changed:
            settings.reset_property(name)
        i18n.setup("en")


def _min_width(widget) -> int:
    from gi.repository import Gtk

    return widget.measure(Gtk.Orientation.HORIZONTAL, -1)[0]


def _resize(win, width: int, height: int) -> None:
    """The window made `width` px wide and `height` px tall, as narrow_window makes it: the
    hidden screen counts the window's frame into the size asked for, so it is asked again with
    the difference."""
    win.set_default_size(width, height)
    deadline = time.monotonic() + 5
    _iterate(0.05)
    if win.get_width() != width:
        win.set_default_size(width + (width - win.get_width()), height)
        while time.monotonic() < deadline and win.get_width() != width:
            _iterate(0.01)
    assert win.get_width() == width


def _scrolls_sideways(widget, root) -> bool:
    """`widget` is in a scroller (below `root`) that moves its content across: that content may
    be wider than the scroller."""
    from gi.repository import Gtk

    parent = widget.get_parent()
    while parent is not None and parent is not root:
        if isinstance(parent, Gtk.ScrolledWindow) and parent.get_policy()[0] != Gtk.PolicyType.NEVER:
            return True
        parent = parent.get_parent()
    return False


def _named(widget) -> str:
    """A widget by its kind and its words (its own, or the first label in it)."""
    from gi.repository import Gtk

    if isinstance(widget, Gtk.Label):
        words = widget.get_text()
    elif isinstance(widget, Gtk.Button) and widget.get_label():
        words = widget.get_label()
    else:
        label = next((w for w in descendants(widget) if isinstance(w, Gtk.Label) and w.get_text()),
                     None)
        words = label.get_text() if label is not None else ""
    return f"{type(widget).__name__} {words!r}"


CONTROLS = ("Button", "Switch", "CheckButton", "DropDown", "Entry", "MenuButton", "SpinButton")


def _widest_leaf(root, limit: int):
    """The widget most inside `root` whose least width is more than `limit` (none in it is):
    what makes `root` too wide; the widest of them."""
    wide = [w for w in descendants(root) if w.get_mapped() and _min_width(w) > limit]
    leaves = [w for w in wide if not any(_min_width(c) > limit for c in descendants(w)
                                         if c.get_mapped())]
    return max(leaves, key=_min_width) if leaves else None


def _assert_fits(root, win) -> None:
    """What `root` shows lies inside the window, as it is measured and as it is laid out: it
    needs no more than the window; no widget is given more width than the one it is in
    (Adw.BreakpointBin asks for its own least width, not its child's, and cuts the child it gives
    more; a scroller that scrolls down only does not pass its content's least width on); no
    button, switch or entry reaches past the window's right edge. What a scroller moves across
    is left out, and so is the title bar, 2 px wider than its box on every page (Adwaita's own).
    What does not fit is named, with its pixels: first what makes it need more than the window,
    if it does."""
    from gi.repository import Adw, Gtk

    from openexpress.gui.window_tasks import PAGE_SIDE

    width, over = win.get_width(), []
    least = _min_width(root)
    if least > width:
        leaf = _widest_leaf(root, width - 2 * PAGE_SIDE)
        pytest.fail(f"the page needs {least} px and has {width} px, {least - width} px too few; "
                    f"the widest in it: {_named(leaf) if leaf is not None else type(root).__name__}, "
                    f"{_min_width(leaf if leaf is not None else root)} px")
    for widget in descendants(root):
        if not widget.get_mapped() or _scrolls_sideways(widget, root):
            continue
        parent = widget.get_parent()
        if (parent is not None and parent.get_mapped() and parent.get_width() > 0
                and widget.get_width() > parent.get_width()
                and not isinstance(widget, (Adw.HeaderBar, Gtk.HeaderBar))):
            leaf = _widest_leaf(widget, max(parent.get_width() - 2 * PAGE_SIDE, 0))
            over.append(f"{type(widget).__name__} is {widget.get_width()} px wide in "
                        f"{type(parent).__name__} of {parent.get_width()} px, "
                        f"{widget.get_width() - parent.get_width()} px too few"
                        + (f"; the widest in it: {_named(leaf)}, {_min_width(leaf)} px"
                           if leaf is not None else ""))
        if any(isinstance(widget, getattr(Gtk, kind)) for kind in CONTROLS):
            box = widget.compute_bounds(win)[1]
            end = math.ceil(box.get_x() + box.get_width())
            if end > width:
                over.append(f"{_named(widget)} ends at {end} px of a window of {width} px, "
                            f"{end - width} px too few")
    assert not over, "; ".join(over)


def _cut(label, win, width: int) -> str | None:
    """What of a label as it is drawn has no room, in pixels, None when all of it is seen: its
    end (an ellipsis, or letters past its own width), its lines past its height, or its place
    past the window's `width`."""
    from gi.repository import Pango

    layout, text = label.get_layout(), label.get_text()
    if layout.is_ellipsized():
        whole = layout.copy()
        whole.set_ellipsize(Pango.EllipsizeMode.NONE)
        whole.set_width(-1)
        takes, has = whole.get_pixel_size()[0], label.get_width()
        return f"{text!r} takes {takes} px and has {has} px, {takes - has} px too few"
    wide, tall = layout.get_pixel_size()
    for takes, has, way in ((wide, label.get_width(), "wide"), (tall, label.get_height(), "tall")):
        if takes > has:
            return f"{text!r} is {takes} px {way} and has {has} px, {takes - has} px too few"
    box = label.compute_bounds(win)[1]
    end = math.ceil(box.get_x() + box.get_width())
    if end > width:
        return (f"{text!r} is {wide} px wide and ends at {end} px of a window of {width} px, "
                f"{end - width} px too few")
    return None


def _assert_drawn_whole(page, win, width: int) -> None:
    """Every label the page shows is seen whole in a window `width` px wide, and the page lies
    inside it (_assert_fits); what is not is named, with its pixels."""
    from gi.repository import Gtk

    labels = [w for w in descendants(page)
              if isinstance(w, Gtk.Label) and w.get_mapped() and w.get_text()]
    assert labels
    _assert_fits(page, win)  # first: a page that needs more pushes all its labels past the window
    cut = [said for label in labels if (said := _cut(label, win, width))]
    if cut:
        pytest.fail("; ".join(cut))


DEVICE_PAGES = ["device", "device-maps-noted", "device-update-copied", "device-off-account",
                "device-primary-other", "device-readings",
                "device-drive", "device-refused-drive", "updates-beta",
                "updates-beta-drive",
                "updates-beta-copied", "updates-beta-copied-drive", "updates-navigator",
                "updates-read-navigator", "maps-read-navigator", "status-navigator", "maps",
                "maps-none", "maps-navigator", "apps",
                "music", "activities", "courses", "courses-empty",
                "courses-uncounted", "status"]


@pytest.mark.parametrize("language", LANGUAGES)
@pytest.mark.parametrize("page", DEVICE_PAGES)
def test_every_page_of_the_device_view_fits_the_narrowest_window(narrow_window, language,
                                                                  page):
    """The page with its title bar, the side panel folded: no wider than the window can get
    (wider, and libadwaita cuts it off). What has to wrap for it: "No maps are available for
    this device.", the line of the software version ("· update ready to install"), the beta
    line of the Updates page and its row of buttons."""
    win = narrow_window(language)
    key = _fill(win, page)
    win.navigation.set_animate_transitions(False)
    win.navigation.push(win.device_view)
    win.select_section(key)
    _iterate(0.05)
    assert win.pages.get_visible_child_name() == key
    _assert_fits(win.device_view, win)


@pytest.mark.parametrize("language", LANGUAGES)
@pytest.mark.parametrize("page", ["device", "maps-read-navigator", "updates-beta"])
def test_the_age_of_an_answer_is_whole_in_the_narrowest_window(narrow_window, clock, language,
                                                               page):
    """An answer of Garmin's update server 59 minutes old (the longest age said: it is kept an
    hour): at the end of the state of the updates and of the maps on the device page; a line of
    its own, its first letter a capital, under the heading of the maps on the device (across the
    width, above the list, Check Again still on one line) and under the state on the Updates
    page. The page fits the window and every label of it is seen whole, on a second line if need
    be. The Maps page: one with its maps listed (the group On the Device)."""
    from gi.repository import Gtk

    from openexpress.gui.words import checked_text

    win = narrow_window(language, width=NARROWEST)
    at = (clock.current - timedelta(minutes=59)).timestamp()
    win.update_answer_at = win.map_answer_at = at
    key = _fill(win, page)
    win.navigation.set_animate_transitions(False)
    win.navigation.push(win.device_view)
    win.select_section(key)
    after = checked_text("", at, clock.current).lstrip("\u00a0· ")  # the words after a state
    line = after[:1].upper() + after[1:]  # those words as a line of their own
    stack = win.sections[key].stack

    def aged() -> list:
        return [w for w in descendants(stack) if isinstance(w, Gtk.Label) and w.get_mapped()
                and w.get_width() > 0 and (w.get_text().endswith(after) or w.get_text() == line)]

    assert turn_until(lambda: win.pages.get_visible_child_name() == key
                      and win.split.get_show_content() and _in_place(win) and aged(), 10), (
        f"{line!r} is never drawn on the page {page}")
    said = [w.get_text() for w in aged()]
    if page == "device":  # the rows of the updates and of the maps, at the end of their state
        assert len(said) == 2 and all(s.endswith("\u00a0· " + after) for s in said), said
    else:  # a line of its own, never at the end of another line
        assert said == [line], said
        (shown,) = aged()
    if page.startswith("maps"):
        (group,) = [g for g in win.sections[key].groups if g.get_title() == _("On the Device")]
        (listbox,) = [w for w in descendants(group) if isinstance(w, Gtk.ListBox)]
        assert shown.get_parent() is listbox.get_parent() and not group.get_description()
        above = shown.compute_bounds(group)[1]
        assert above.get_y() < listbox.compute_bounds(group)[1].get_y(), "the line not above"
        assert shown.get_width() == listbox.get_width(), (
            f"the line {shown.get_width()} px wide, the list {listbox.get_width()} px")
        (again,) = [w for w in descendants(group) if isinstance(w, Gtk.Label)
                    and w.get_text() == _("Check Again")]
        assert again.get_layout().get_line_count() == 1, f"{again.get_text()!r} wraps"
    if page.startswith("updates"):
        heading = shown.get_prev_sibling()
        assert isinstance(heading, Gtk.Label) and heading.has_css_class("title-1"), (
            "the line not under the state")
    _assert_drawn_whole(stack, win, NARROWEST)
    _assert_fits(win.device_view, win)


# The window's buttons in its title bar: three (as on Fedora's GNOME, DECORATION) or "close" alone
# (GNOME's own default).
CLOSE_ONLY = "appmenu:close"


def _bar_title(header):
    """The title of a header bar as it is drawn: its one label of the class "title" shown."""
    from gi.repository import Gtk

    (label,) = [w for w in descendants(header) if isinstance(w, Gtk.Label)
                and w.get_mapped() and w.has_css_class("title")]
    return label


def _missing(label) -> int:
    """The pixels an ellipsized label lacks to be drawn whole (0: none)."""
    from gi.repository import Pango

    layout = label.get_layout()
    if not layout.is_ellipsized():
        return 0
    whole = layout.copy()
    whole.set_ellipsize(Pango.EllipsizeMode.NONE)
    whole.set_width(-1)
    return whole.get_pixel_size()[0] - label.get_width()


def _in_place(win) -> bool:
    """The bar of the page shown is laid out at its place in the window (not sliding in)."""
    bounds = win.content_header.compute_bounds(win.split)[1]
    return bounds.get_width() > 0 and -2 < bounds.get_x() < 1


@pytest.mark.parametrize("buttons", [DECORATION, CLOSE_ONLY], ids=["three-buttons", "close-only"])
@pytest.mark.parametrize("language", LANGUAGES)
def test_the_title_of_each_page_is_whole_in_the_bar_of_the_narrowest_window(narrow_window, capfd,
                                                                           language, buttons):
    """Folded, the title bar of each page of the device view shows the page's title whole, on
    one line or two, and is as tall with a title of two lines as with one ("Maps"). What is cut
    is named, with the pixels it lacks. The bar of the list of pages, where Refresh is then,
    shows the program's name whole with "close" alone, and with the three buttons cut by 4 px
    at most. GTK says nothing of them on the terminal."""
    from gi.repository import Gtk

    win = narrow_window(language, width=NARROWEST)
    Gtk.Settings.get_default().set_property("gtk-decoration-layout", buttons)
    win.navigation.set_animate_transitions(False)
    win.navigation.push(win.device_view)
    _iterate(0.05)
    capfd.readouterr()  # what the window said as it was made
    listed = _bar_title(win.sidebar_header)
    lacks = _missing(listed)
    assert lacks <= (4 if buttons == DECORATION else 0), f"{listed.get_text()!r} lacks {lacks} px"
    cut, heights = [], {}
    for key in win.sections:
        win.select_section(key)
        # The page in front of the list slides in (the first time), then stays in its place.
        assert turn_until(lambda: win.split.get_show_content() and _in_place(win)), (
            "the page slid in")
        _iterate(0.05)
        if said := _cut(_bar_title(win.content_header), win, NARROWEST):
            cut.append(f"{key}: {said}")
        heights[key] = win.content_header.get_height()
    assert not cut, "; ".join(cut)
    assert set(heights.values()) == {heights["maps"]}, heights
    said = [line for line in capfd.readouterr().err.splitlines() if "-WARNING **" in line
            or "-CRITICAL **" in line]
    assert not said, said


def _words_end(label, header) -> float:
    """Where the drawn words of a label end, across its header bar."""
    from gi.repository import Graphene

    ink = label.get_layout().get_pixel_extents()[0]
    end = label.get_layout_offsets()[0] + ink.x + ink.width
    return label.compute_point(header, Graphene.Point().init(end, 0))[1].x


def _chip_drawn(win) -> bool:
    """The chip beside the title of the page shown is drawn."""
    chip = win.content_header.get_title_widget().get_last_child()
    return chip.get_child_visible() and chip.get_mapped()


@pytest.mark.parametrize("language", ["en", "pl"])
def test_the_title_of_courses_stands_where_the_bar_puts_a_title_when_its_chip_has_no_room(
        narrow_window, language):
    """Folded at the narrowest width with the three buttons of the window, the chip
    "Experimental" beside the title of Courses has no room: the title alone stands where the bar
    puts every other title (in the middle of the window, moved only as far as its room needs),
    so its words end as far from Sync as those of Maps. With "close" alone, and in a wide window,
    the chip has room and is drawn beside the title."""
    from gi.repository import Gtk

    win = narrow_window(language, width=NARROWEST)
    win.navigation.set_animate_transitions(False)
    win.navigation.push(win.device_view)
    _iterate(0.05)
    to_sync, drawn = {}, {}
    for buttons in (DECORATION, CLOSE_ONLY):
        Gtk.Settings.get_default().set_property("gtk-decoration-layout", buttons)
        for key in ("maps", "courses"):
            win.select_section(key)
            assert turn_until(lambda: win.split.get_show_content() and _in_place(win)), (
                "the page slid in")
            _iterate(0.1)
            header = win.content_header
            sync = win.sync_buttons.compute_bounds(header)[1].get_x()
            to_sync[buttons, key] = round(sync - _words_end(_bar_title(header), header), 1)
        drawn[buttons] = _chip_drawn(win)
    maps, courses = to_sync[DECORATION, "maps"], to_sync[DECORATION, "courses"]
    assert abs(courses - maps) <= 1, (
        f"the words end {courses} px before Sync on Courses, {maps} px on Maps")
    assert drawn == {DECORATION: False, CLOSE_ONLY: True}, drawn
    wide = narrow_window(language, width=1000)
    wide.navigation.set_animate_transitions(False)
    wide.navigation.push(wide.device_view)
    wide.select_section("courses")
    _iterate(0.3)
    assert _chip_drawn(wide), "in a wide window the chip is not drawn"


@pytest.mark.journal_answer
@pytest.mark.parametrize("language", LANGUAGES)
@pytest.mark.parametrize("answer", [None, True])
def test_the_card_and_the_lines_of_the_activity_journal_fit_the_narrowest_window(
        narrow_window, language, answer):
    """Not answered: the card on top of the Activities page, its words wrapped and its two
    buttons side by side, or one below the other when they do not fit; after the yes, a device
    on another account: its line at the bottom.
    (After the no, the line is on the page "activities" above: the tests answer no.)"""
    from openexpress.connect import NotAccountDevice
    from openexpress.gui.app import MainWindow
    from openexpress.settings import Settings

    if answer is not None:
        s = Settings.load()
        s.activity_journal = answer
        s.save()
    win = narrow_window(language)
    key = _fill(win, "activities")
    if answer:
        win.session.ownership_error = NotAccountDevice("made up: on another account")
        win.sections[key].clear()
        MainWindow.show_activities(win, win.activities)
    win.navigation.set_animate_transitions(False)
    win.navigation.push(win.device_view)
    win.select_section(key)
    _iterate(0.05)
    sec = win.sections[key]
    added = sec.groups[0] if answer is None else sec.groups[-1]
    assert added is not sec.groups[1 if answer is None else -2]
    assert (answer is None) == (win.activities_note is None)
    _assert_fits(win.device_view, win)


def _journal_of(unit_id: int, before) -> None:
    """A made-up activity journal of the device: five activities of the last days, with their
    shapes (none for the swim and the gym), and a connection before this one at `before` (a
    datetime; None: none, the journal's first reading)."""
    import json
    import math
    from datetime import datetime

    from openexpress import activity_journal

    loop = {"width": 900, "height": 600,
            "points": [[round(500 + 450 * math.cos(n / 10 * math.pi)),
                        round(300 + 280 * math.sin(n / 10 * math.pi))] for n in range(21)]}
    kinds = [(1, 3, 21_300.0, 10_260.0, 640, loop), (2, 46, 74_800.0, 11_100.0, 912, loop),
             (5, 18, 2_500.0, 3_000.0, None, None), (10, 20, None, 2_700.0, None, None),
             (17, None, 18_000.0, 21_600.0, 1_240, loop)]
    lines = []
    if before is not None:
        lines.append(activity_journal.connection(before, 4, None, None,
                                                 "the connection before"))
    for n, (sport, sub, metres, seconds, ascent, shape) in enumerate(kinds):
        start = int(datetime(2026, 10, 16 + n, 7, 0).timestamp())
        lines.append({"v": 1, "kind": "activity", "key": f"made up {n}",
                      "file": {"name": f"activity-{n}.fit", "size": 1000}, "from": "device",
                      "seen": "2026-10-21T12:00:00+02:00", "start": start, "utc_offset": 7200,
                      "sport": sport, "sub_sport": sub, "timer_time": seconds,
                      "elapsed_time": seconds, "distance": metres, "ascent": ascent,
                      "units": None, "shape": shape, "has_track": shape is not None})
    where = activity_journal.path(unit_id)
    where.parent.mkdir(parents=True, exist_ok=True)
    where.write_text("".join(json.dumps(line) + "\n" for line in lines))


@pytest.mark.journal_answer
@pytest.mark.parametrize("language", LANGUAGES)
@pytest.mark.parametrize("state", ["new", "none-new", "started", "reading", "error"])
def test_what_is_new_fits_the_narrowest_window(narrow_window, clock, language, state):
    """After the yes, the Activities page of what is new in each of its states: the heading,
    the card of numbers two by two, the trivia and the tiles one below the other, their words
    wrapped; the reading with its bar; the error with Try Again."""
    from datetime import datetime

    from gi.repository import Gtk

    from openexpress.gui import activities_page, words
    from openexpress.gui.app import MainWindow
    from openexpress.settings import Settings

    clock.current = datetime(2026, 10, 21, 12, 0)
    s = Settings.load()
    s.activity_journal = True
    s.save()
    win = narrow_window(language)
    key = _fill(win, "activities")
    before = {"started": None, "none-new": datetime(2026, 10, 21, 8, 0)}.get(
        state, datetime(2026, 10, 15, 9, 0))
    _journal_of(win.session.device.unit_id, before)
    win.session.journal_done = state != "reading"
    win.session.journal_progress = (3, 10) if state == "reading" else None
    win.sections[key].clear()
    if state == "error":
        activities_page._not_listed(win, win.activities, OSError("made up: not listed"))
    else:
        MainWindow.show_activities(win, win.activities)
    win.navigation.set_animate_transitions(False)
    win.navigation.push(win.device_view)
    win.select_section(key)
    _iterate(0.05)
    assert win.activities_note is None
    heading = {"new": words.new_activities_text(5), "none-new": words.new_activities_text(0),
               "started": words.journal_started_text(),
               "reading": words.reading_journal_text(), "error": "made up: not listed"}[state]
    shown = [w.get_label() for g in win.sections[key].groups for w in descendants(g)
             if isinstance(w, Gtk.Label)]
    assert heading in shown
    _assert_fits(win.device_view, win)


@pytest.mark.journal_answer
@pytest.mark.parametrize("language", LANGUAGES)
def test_what_is_new_in_a_wide_window_four_numbers_and_three_tiles_a_line(narrow_window, clock,
                                                                        language):
    """A window 1000 px wide: the four numbers of the new activities on one line, three tiles
    beside each other; the upload time's number kept with its word."""
    from datetime import datetime

    from gi.repository import Gtk

    from openexpress import service
    from openexpress.gui.app import MainWindow
    from openexpress.settings import Settings

    clock.current = datetime(2026, 10, 21, 12, 0)
    s = Settings.load()
    s.activity_journal = True
    s.save()
    win = narrow_window(language, width=1000)
    key = _fill(win, "activities")
    unit_id = win.session.device.unit_id
    _journal_of(unit_id, datetime(2026, 10, 15, 9, 0))
    record = {"time": datetime(2026, 10, 21, 11, 54).timestamp(), "unit_id": unit_id,
              "uploaded": 5, "errors": [], "lines": []}
    service.device_last_sync_path(unit_id).write_text(json.dumps(record))
    win.session.journal_done = True
    win.activities.storage = win.session.storage
    win.sections[key].clear()
    win.sections[key].loaded = True  # as the window has it once the page is shown
    MainWindow.show_activities(win, win.activities)
    win.navigation.set_animate_transitions(False)
    win.navigation.push(win.device_view)
    win.select_section(key)
    _iterate(0.2)
    card = win.sections[key].groups[1]
    named = [w for w in descendants(card) if isinstance(w, Gtk.Label)
             and w.has_css_class("dim-label")]
    assert len({round(w.compute_bounds(card)[1].get_y()) for w in named}) == 1
    (tiles,) = [w for g in win.sections[key].groups for w in descendants(g)
                if isinstance(w, Gtk.FlowBox)]
    ys, child = [], tiles.get_first_child()
    while child is not None:
        ys.append(child.compute_bounds(tiles)[1].get_y())
        child = child.get_next_sibling()
    assert len(set(ys[:3])) == 1
    labels = [w.get_label() for g in win.sections[key].groups for w in descendants(g)
              if isinstance(w, Gtk.Label)]
    assert any("6\u00a0min" in label for label in labels)


@pytest.mark.journal_answer
@pytest.mark.parametrize("language", _languages_but({"de": TILE_TOO_NARROW}))
def test_a_tile_its_title_its_numbers_then_its_state_and_day(narrow_window, clock, language):
    """A window 1000 px wide, three tiles a line: the title alone on its line, as wide as the
    tile; the numbers on one line under it, never broken; at the bottom the state at the start
    and the day at the end, the day alone at the end when there is no state."""
    from datetime import datetime

    from gi.repository import Gtk

    from openexpress import sync
    from openexpress.gui.app import MainWindow
    from openexpress.settings import Settings

    clock.current = datetime(2026, 10, 21, 12, 0)
    s = Settings.load()
    s.activity_journal = True
    s.save()
    win = narrow_window(language, width=1000)
    key = _fill(win, "activities")
    unit_id = win.session.device.unit_id
    _journal_of(unit_id, datetime(2026, 10, 15, 9, 0))
    state = sync.SyncState(unit_id)
    state.mark_completed(sync.ACTIVITY_TYPE, "activity-4.fit")
    state.save()
    win.session.journal_done = True
    win.activities.storage = win.session.storage
    win.sections[key].clear()
    win.sections[key].loaded = True
    MainWindow.show_activities(win, win.activities)
    win.navigation.set_animate_transitions(False)
    win.navigation.push(win.device_view)
    win.select_section(key)
    _iterate(0.3)
    (tiles,) = [w for g in win.sections[key].groups for w in descendants(g)
                if isinstance(w, Gtk.FlowBox)]
    shown, child = [], tiles.get_first_child()
    while child is not None:
        shown.append(child)
        child = child.get_next_sibling()
    assert len({c.compute_bounds(tiles)[1].get_y() for c in shown[:3]}) == 1
    with_state = 0
    for tile in shown[:3]:
        labels = [w for w in descendants(tile) if isinstance(w, Gtk.Label) and w.get_label()]
        title, numbers, *rest = labels
        # The title alone on its line: the numbers under it, as wide as the tile's words.
        assert title.get_parent() is numbers.get_parent()
        assert title.get_parent().get_orientation() == Gtk.Orientation.VERTICAL
        assert title.get_width() == title.get_parent().get_width()
        assert numbers.get_layout().get_line_count() == 1
        day = rest[-1]
        row = day.get_parent()
        right = day.compute_bounds(row)[1]
        assert abs(right.get_x() + right.get_width() - row.get_width()) <= 1
        if len(rest) == 2:  # a state at the start, the day at the end
            with_state += 1
            assert rest[0].is_ancestor(row)
            assert rest[0].compute_bounds(row)[1].get_x() < right.get_x()
    assert with_state == 1


STATES = {"uploaded": ["uploaded"] * 5, "waiting": ["waiting"] * 5,
          "mixed": ["waiting", "uploaded", "uploaded", "waiting", "uploaded"]}


def _tiles_of(narrow_window, clock, monkeypatch, language, width, states):
    """The tiles of the Activities page of a made-up watch (five activities since the connection
    before this one), with their upload states as `states` (STATES); the window, the grid of the
    tiles and the tiles."""
    from datetime import datetime

    from gi.repository import Gtk

    from openexpress import since_last
    from openexpress.gui.app import MainWindow
    from openexpress.settings import Settings

    clock.current = datetime(2026, 10, 21, 12, 0)
    s = Settings.load()
    s.activity_journal = True
    s.save()
    win = narrow_window(language, width=width)
    key = _fill(win, "activities")
    unit_id = win.session.device.unit_id
    _journal_of(unit_id, datetime(2026, 10, 15, 9, 0))
    order = [f"activity-{n}.fit" for n in range(4, -1, -1)]
    told = dict(zip(order, STATES[states], strict=True))
    monkeypatch.setattr(since_last.Since, "upload_state",
                        lambda self, a: told[a["file"]["name"]])
    win.session.journal_done = True
    win.activities.storage = win.session.storage
    win.sections[key].clear()
    win.sections[key].loaded = True
    MainWindow.show_activities(win, win.activities)
    win.navigation.set_animate_transitions(False)
    win.navigation.push(win.device_view)
    win.select_section(key)
    _iterate(0.4)
    (grid,) = [w for g in win.sections[key].groups for w in descendants(g)
               if isinstance(w, Gtk.FlowBox)]
    shown, child = [], grid.get_first_child()
    while child is not None:
        shown.append(child)
        child = child.get_next_sibling()
    return win, grid, shown


def _foot_of(tile):
    """The line at the bottom of a tile: its box, the label of the state (None without one) and
    the label of the day."""
    from gi.repository import Gtk

    labels = [w for w in descendants(tile) if isinstance(w, Gtk.Label) and w.get_label()]
    day = labels[-1]
    state = next((w for w in labels if w.has_css_class("success") or w.has_css_class("warning")),
                 None)
    return day.get_parent(), state, day


def _box_in(widget, outer):
    bounds = widget.compute_bounds(outer)[1]
    return (bounds.get_x(), bounds.get_y(), bounds.get_x() + bounds.get_width(),
            bounds.get_y() + bounds.get_height())


@pytest.mark.journal_answer
@pytest.mark.parametrize("states", list(STATES))
@pytest.mark.parametrize("language", LANGUAGES)
@pytest.mark.parametrize("width", [NARROWEST, 1000])
def test_the_tiles_of_a_line_are_as_tall_whatever_their_words(narrow_window, clock, monkeypatch,
                                                              language, width, states):
    """In every language and state: three tiles stand on a line in a wide window and one in the
    narrowest, those of a line as tall as each other, the day under the state or not; every word
    is seen whole, within its tile, and the state and the day stand apart."""
    from gi.repository import Gtk

    win, grid, shown = _tiles_of(narrow_window, clock, monkeypatch, language, width, states)
    places = [_box_in(tile, grid) for tile in shown]
    lines = {}
    for place in places:
        lines.setdefault(round(place[1]), []).append(place)
    per_line = [len(line) for _top, line in sorted(lines.items())]
    assert per_line[0] == (3 if width == 1000 else 1), per_line
    for line in lines.values():
        assert len({round(place[3] - place[1]) for place in line}) == 1
    for tile in shown:
        for label in (w for w in descendants(tile) if isinstance(w, Gtk.Label) and w.get_label()):
            assert _cut(label, win, width) is None, _cut(label, win, width)
        foot, state, day = _foot_of(tile)
        inside, at = _box_in(tile, grid), _box_in(foot, grid)
        assert at[0] >= inside[0] and at[2] <= inside[2] + 1 and at[3] <= inside[3] + 1
        if state is None:
            continue
        s, d = _box_in(state, foot), _box_in(day, foot)
        assert d[1] >= s[3] - 1 or d[0] >= s[2] + 1, (s, d)  # under it, or after it


@pytest.mark.journal_answer
@pytest.mark.parametrize("states", ["uploaded", "waiting"])
@pytest.mark.parametrize("language", LANGUAGES)
def test_the_state_of_a_tile_is_on_one_line_when_it_fits(narrow_window, clock, monkeypatch,
                                                         language, states):
    """In the narrowest window, where one tile fills the line and the state has room beside the
    day: on one line, not wrapped to the width of its longest word."""
    from gi.repository import Gtk

    _win, grid, shown = _tiles_of(narrow_window, clock, monkeypatch, language, NARROWEST, states)
    for tile in shown:
        _foot, state, day = _foot_of(tile)
        row = state.get_parent()
        alone = Gtk.Label(label=state.get_label())
        alone.add_css_class("caption")
        needed = alone.measure(Gtk.Orientation.HORIZONTAL, -1)[1] + 20 + 4 + day.get_width() + 4
        if needed <= row.get_parent().get_width():
            assert state.get_layout().get_line_count() == 1, (language, state.get_text())


@pytest.mark.journal_answer
@pytest.mark.parametrize("states", ["uploaded", "waiting"])
@pytest.mark.parametrize("language", LANGUAGES)
@pytest.mark.parametrize("width", [NARROWEST, 1000])
def test_the_day_of_a_tile_stands_beside_its_state_only_on_one_line(narrow_window, clock,
                                                                    monkeypatch, language, width,
                                                                    states):
    """The day is at the end, beside the state, when the state fits on one line next to it; else
    under it, at the start, and the state has the whole width of the tile and wraps only when it
    does not fit in that: never the state on two lines with the day beside it."""
    _win, _grid, shown = _tiles_of(narrow_window, clock, monkeypatch, language, width, states)
    for tile in shown:
        foot, state, day = _foot_of(tile)
        assert state is not None
        s, d, row = _box_in(state, foot), _box_in(day, foot), state.get_parent()
        one_line = state.get_layout().copy()
        one_line.set_width(-1)
        needed = one_line.get_pixel_size()[0] + (s[0] - _box_in(row, foot)[0])
        lines = state.get_layout().get_line_count()
        if d[1] >= s[3] - 1:
            assert abs(d[0] - _box_in(row, foot)[0]) <= 1, (s, d)
            assert needed + 4 + day.get_layout().get_pixel_size()[0] > foot.get_width()
            if needed <= foot.get_width():
                assert lines == 1, (language, state.get_text(), lines)
        else:
            assert lines == 1, (language, state.get_text(), lines)
            assert abs(d[2] - foot.get_width()) <= 1, (s, d)
            assert needed + 4 + day.get_layout().get_pixel_size()[0] <= foot.get_width() + 1


def _font_size(label) -> int:
    return label.get_pango_context().get_font_description().get_size()


@pytest.mark.journal_answer
@pytest.mark.parametrize("language", LANGUAGES)
@pytest.mark.parametrize("width", [NARROWEST, 1000])
def test_one_tile_a_line_has_its_numbers_state_and_day_at_the_page_s_size(narrow_window, clock,
                                                                           language, width):
    """The narrowest window, one tile a line: its numbers, its state and its day in the size of
    the page's words, as its title; three tiles a line in a wide window, smaller."""
    from datetime import datetime

    from gi.repository import Gtk

    from openexpress import sync
    from openexpress.gui.app import MainWindow
    from openexpress.settings import Settings

    clock.current = datetime(2026, 10, 21, 12, 0)
    s = Settings.load()
    s.activity_journal = True
    s.save()
    win = narrow_window(language, width=width)
    key = _fill(win, "activities")
    unit_id = win.session.device.unit_id
    _journal_of(unit_id, datetime(2026, 10, 15, 9, 0))
    state = sync.SyncState(unit_id)
    state.mark_completed(sync.ACTIVITY_TYPE, "activity-4.fit")
    state.save()
    win.session.journal_done = True
    win.activities.storage = win.session.storage
    win.sections[key].clear()
    win.sections[key].loaded = True
    MainWindow.show_activities(win, win.activities)
    win.navigation.set_animate_transitions(False)
    win.navigation.push(win.device_view)
    win.select_section(key)
    _iterate(0.3)
    (tiles,) = [w for g in win.sections[key].groups for w in descendants(g)
                if isinstance(w, Gtk.FlowBox)]
    shown, child = [], tiles.get_first_child()
    while child is not None:
        shown.append(child)
        child = child.get_next_sibling()
    columns = {round(c.compute_bounds(tiles)[1].get_x()) for c in shown[:3]}
    assert len(columns) == (1 if width == NARROWEST else 3)
    small = 0
    for tile in shown:
        title, *words_ = [w for w in descendants(tile) if isinstance(w, Gtk.Label)
                          and w.get_label()]
        assert words_
        for said in words_:
            if width == NARROWEST:
                assert _font_size(said) == _font_size(title), said.get_label()
            else:
                small += _font_size(said) < _font_size(title)
    assert width == NARROWEST or small == sum(
        len([w for w in descendants(t) if isinstance(w, Gtk.Label) and w.get_label()]) - 1
        for t in shown)


@pytest.mark.journal_answer
@pytest.mark.parametrize("language", LANGUAGES)
def test_the_card_of_numbers_is_four_in_a_row_or_two_by_two(narrow_window, clock, language):
    """The four numbers of the new activities: all four on one line, or two lines of two;
    never three and one, at the narrowest width and at the widths between."""
    from datetime import datetime

    from gi.repository import Gtk

    from openexpress.gui.app import MainWindow
    from openexpress.settings import Settings

    clock.current = datetime(2026, 10, 21, 12, 0)
    s = Settings.load()
    s.activity_journal = True
    s.save()
    seen = {}
    for width in (360, 480, 560, 640, 700, 760, 820, 880, 940, 1000, 1100, 1300):
        win = narrow_window(language, width=width)
        key = _fill(win, "activities")
        _journal_of(win.session.device.unit_id, datetime(2026, 10, 15, 9, 0))
        win.session.journal_done = True
        win.activities.storage = win.session.storage
        win.sections[key].clear()
        win.sections[key].loaded = True
        MainWindow.show_activities(win, win.activities)
        win.navigation.set_animate_transitions(False)
        win.navigation.push(win.device_view)
        win.select_section(key)
        _iterate(0.3)
        card = win.sections[key].groups[1]
        assert card.get_width() > 0
        cells = [w for w in descendants(card) if isinstance(w, Gtk.Label)
                 and w.has_css_class("dim-label")]
        rows = {}
        for named in cells:
            y = round(named.compute_bounds(card)[1].get_y())
            rows[y] = rows.get(y, 0) + 1
        seen[width] = sorted(rows.values())
        win.destroy()
    assert all(counts in ([4], [2, 2]) for counts in seen.values()), seen
    assert seen[360] == [2, 2]


def _keep_year(unit_id: int, oldest: datetime, count: int, **fields) -> None:
    """A made-up activity journal of the device: `count` activities a day from `oldest` on, and
    the connection that held them."""
    from datetime import timedelta

    from openexpress import activity_journal

    lines = [journal_activity(f"{n}.fit", oldest + timedelta(days=n), **fields)
             for n in range(count)]
    starts = [line["start"] for line in lines]
    # A longer ride than any other, new; a run the longest of its kind's name.
    if count > 3:
        lines.append(journal_activity("ride.fit", datetime(2026, 10, 17, 8, 0), sport=2,
                                      sub_sport=8, distance=1_234_567.0, ascent=99_999))
    lines.append(journal_connection(datetime(2026, 10, 15, 9, 0), "the connection before",
                                    min(starts), max(starts)))
    where = activity_journal.path(unit_id)
    where.parent.mkdir(parents=True, exist_ok=True)
    where.write_text("".join(json.dumps(line) + "\n" for line in lines))


def _year_groups(section) -> list:
    """The groups of the year's part as they are drawn: between the tiles and the bottom of the
    page with Show All."""
    from gi.repository import Gtk

    from openexpress.gui.activities_since import Tiles

    tiles = max(n for n, g in enumerate(section.groups)
                if any(isinstance(w, Tiles) for w in descendants(g)))
    return [g for g in section.groups[tiles + 1:]
            if not any(isinstance(w, Gtk.Button) and w.get_label() == _("Show All")
                       for w in descendants(g))]


def _cell_lefts_and_tops(calendar) -> tuple[set[int], set[int]]:
    """Where the cells of the calendar stand, from its pixels: the lefts and the tops of their
    squares, all of the size most of them have."""
    from collections import Counter

    from gi.repository import Adw

    under = (34, 34, 38) if Adw.StyleManager.get_default().get_dark() else (255, 255, 255)
    pixels = colours_of(calendar, "#" + "".join(f"{c:02x}" for c in under))
    runs = []  # (left, top, width) of each run of one colour that is not the background
    for top, row in enumerate(pixels):
        left = 0
        for x in range(1, len(row) + 1):
            if x == len(row) or row[x] != row[left]:
                if row[left] != under and x - left >= 4:
                    runs.append((left, top, x - left))
                left = x
    wide = Counter(w for *_at, w in runs).most_common(1)[0][0]
    lefts = {left for left, _top, w in runs if w == wide}
    tops = {top for left, top, w in runs if w == wide}
    return lefts, {top for top in tops if top - 1 not in tops}


# The year at its longest: numbers as large as a very full year's (29,000 km, 2900 hours, 391,500 m
# and 290 days), known from its first day and from a later one (its sentence under the heading),
# and none in the year yet.
FULL = {"distance": 99_999.0, "ascent": 1_350, "timer_time": 35_999.0, "sub_sport": 1}
YEARS = {"whole": (datetime(2026, 1, 1, 8, 0), 290, FULL),
         "since": (datetime(2026, 3, 14, 8, 0), 220, FULL),
         "both": (datetime(2025, 1, 1, 8, 0), 650, FULL),
         "none": (datetime(2025, 3, 1, 8, 0), 3, {})}


@pytest.mark.journal_answer
@pytest.mark.parametrize("language", LANGUAGES)
@pytest.mark.parametrize("width", [NARROWEST, 1000])
@pytest.mark.parametrize("year", list(YEARS))
def test_the_numbers_of_the_year_fit_the_narrowest_window(narrow_window, clock, language, width,
                                                          year):
    """The year's heading, its sentence, its four numbers, its calendar, also with a day read,
    and its records (a long kind, new, the largest values): nothing cut, the numbers two by two in the narrowest window and on one line in a wide one,
    the calendar two half-years in the one and a strip in the other, the page no wider than the
    window; drawn again, the same."""
    from gi.repository import Gtk

    from openexpress.gui.activities_calendar import Calendar
    from openexpress.gui.app import MainWindow
    from openexpress.settings import Settings

    clock.current = datetime(2026, 10, 21, 12, 0)
    s = Settings.load()
    s.activity_journal = True
    s.save()
    win = narrow_window(language, width=width)
    key = _fill(win, "activities")
    oldest, count, fields = YEARS[year]
    _keep_year(win.session.device.unit_id, oldest, count, **fields)
    win.session.journal_done = True
    win.activities.storage = win.session.storage
    sec = win.sections[key]
    win.navigation.set_animate_transitions(False)
    win.navigation.push(win.device_view)
    win.select_section(key)
    drawn = []
    for _time in range(2):
        sec.clear()
        sec.loaded = True
        MainWindow.show_activities(win, win.activities)
        _iterate(0.3)
        groups = _year_groups(sec)
        assert len(groups) == (2 if year == "none" else 4)
        of_calendar = groups[1 if year == "none" else 2]
        (calendar,) = [w for w in descendants(of_calendar) if isinstance(w, Calendar)]
        assert calendar.get_width() <= of_calendar.get_width()
        cells = _cell_lefts_and_tops(calendar)
        assert len(cells[1]) == (14 if width == NARROWEST else 7)  # rows of weekdays
        texts = []
        for group in groups:
            for label in (w for w in descendants(group)
                          if isinstance(w, Gtk.Label) and w.get_mapped() and w.get_text()):
                layout = label.get_layout()
                assert not layout.is_ellipsized(), label.get_text()
                assert layout.get_pixel_size()[0] <= label.get_width(), label.get_text()
                right = label.compute_bounds(win)[1]
                assert right.get_x() + right.get_width() <= win.get_width(), label.get_text()
                texts.append(label.get_text())
        drawn.append(texts)
        if year != "none":
            card = groups[1]
            named = [w for w in descendants(card) if isinstance(w, Gtk.Label)
                     and w.has_css_class("dim-label")]
            assert len(named) == 4
            lines = {}
            for w in named:
                y = round(w.compute_bounds(card)[1].get_y())
                lines[y] = lines.get(y, 0) + 1
            assert sorted(lines.values()) == ([2, 2] if width == NARROWEST else [4])
        if width == NARROWEST:
            _assert_fits(win.device_view, win)
    assert drawn[0] == drawn[1]
    # With the year before known, the switch of the two beside the heading, whole.
    buttons = [w for w in descendants(groups[0]) if isinstance(w, Gtk.ToggleButton)]
    assert [b.get_label() for b in buttons] == (
        ["2025", "2026"] if year in ("both", "none") else [])
    for button in buttons:
        box = button.compute_bounds(win)[1]
        assert box.get_x() + box.get_width() <= win.get_width()
        (digits,) = [w for w in descendants(button) if isinstance(w, Gtk.Label)]
        assert 0 < digits.get_layout().get_pixel_size()[0] <= digits.get_width()
    # A day read, with the mouse: its sentence whole within the window, which is no wider.
    (motion,) = [c for c in _controllers(calendar) if isinstance(c, Gtk.EventControllerMotion)]
    for x, y in ((min(cells[0]) + 3, max(cells[1]) + 3), (max(cells[0]) + 3, min(cells[1]) + 3)):
        motion.emit("motion", float(x), float(y))
        _iterate(0.2)
        (said,) = [w for w in descendants(of_calendar) if isinstance(w, Gtk.Label)
                   and w.get_mapped() and ":" in w.get_text()]
        assert said.get_layout().get_pixel_size()[0] <= said.get_width()
        right = said.compute_bounds(win)[1]
        assert right.get_x() + right.get_width() <= win.get_width() == width
        assert win.get_width() >= _min_width(win.device_view) or width != NARROWEST


def _year_page(win, year: str):
    """The Activities page of the window with the made-up year `year` (YEARS) of its device;
    returns its section and its calendar."""
    from openexpress.gui.activities_calendar import Calendar
    from openexpress.gui.app import MainWindow

    key = _fill(win, "activities")
    oldest, count, fields = YEARS[year]
    _keep_year(win.session.device.unit_id, oldest, count, **fields)
    win.session.journal_done = True
    win.activities.storage = win.session.storage
    sec = win.sections[key]
    win.navigation.set_animate_transitions(False)
    win.navigation.push(win.device_view)
    win.select_section(key)
    sec.clear()
    sec.loaded = True
    MainWindow.show_activities(win, win.activities)
    _iterate(0.3)
    (calendar,) = [w for g in sec.groups for w in descendants(g) if isinstance(w, Calendar)]
    return sec, calendar


def _journal_kept(clock) -> None:
    from openexpress.settings import Settings

    clock.current = datetime(2026, 10, 21, 12, 0)
    s = Settings.load()
    s.activity_journal = True
    s.save()


def _day_read(calendar) -> str | None:
    """The date of the day the card of the calendar says; None without one."""
    from gi.repository import Gtk

    from openexpress.gui.activities_calendar import CalendarCard

    said = [w.get_text() for w in descendants(calendar.get_ancestor(CalendarCard))
            if isinstance(w, Gtk.Label) and w.get_mapped() and ": " in w.get_text()]
    return said[0].split(":")[0] if said else None


@pytest.mark.journal_answer
@pytest.mark.parametrize("shown", [0.5, 0.65, 1.0])
@pytest.mark.parametrize("width", [NARROWEST, 1000])
def test_a_click_on_a_calendar_cut_by_the_window_s_edge_reads_its_day(narrow_window, clock,
                                                                     x_input, width, shown):
    """With a real pointer, a part of the calendar under the window's lower edge (and whole):
    the day clicked is read and stays read, the page does not scroll under the pointer, and the
    calendar has the focus for the keys."""
    from gi.repository import Gtk

    _journal_kept(clock)
    win = narrow_window("en", width=width)
    _sec, calendar = _year_page(win, "whole")
    lefts, tops = (sorted(places) for places in _cell_lefts_and_tops(calendar))
    page = calendar.get_ancestor(Gtk.ScrolledWindow)
    scroll = page.get_vadjustment()
    top = scroll.get_value() + calendar.compute_bounds(page)[1].get_y()
    scroll.set_value(top + calendar.get_height() * shown - scroll.get_page_size()
                     + (40 if shown == 1.0 else 0))
    _iterate(0.3)
    at = scroll.get_value()
    # A Tuesday in the first half of the year, above the window's edge: of the twentieth week.
    x, y = on_screen(calendar, lefts[19] + 3, tops[1] + 3)
    day = "2026-05-12"
    x_input.move(x, 5)
    _iterate(0.2)
    x_input.move(x, y)
    _iterate(0.3)
    assert _day_read(calendar) == day
    x_input.click()
    _iterate(0.6)  # also the time of a scroll's animation
    assert scroll.get_value() == at
    assert _day_read(calendar) == day
    x_input.move(x + 1, y)
    _iterate(0.2)
    assert _day_read(calendar) == day
    assert calendar.has_focus()
    x_input.key("Down")
    assert _day_read(calendar) == "2026-05-13" and scroll.get_value() == at
    # The focus from the keyboard shows the whole calendar, as that of any widget.
    win.set_focus(None)
    assert calendar.grab_focus()
    _iterate(0.6)
    box = calendar.compute_bounds(page)[1]
    assert box.get_y() >= 0 and box.get_y() + box.get_height() <= page.get_height() + 1


@pytest.mark.journal_answer
@pytest.mark.parametrize("width", [NARROWEST, 1000])
def test_the_window_s_keys_work_with_the_focus_on_the_calendar(narrow_window, clock, x_input,
                                                               width):
    """Real keys: an arrow reads another day, Tab and Shift+Tab leave the calendar, Alt and an
    arrow are the window's, and Alt+Left goes back, as from any other widget."""
    _journal_kept(clock)
    win = narrow_window("en", width=width)
    _sec, calendar = _year_page(win, "whole")
    x_input.move(*on_screen(win, win.get_width() / 2, 20))  # the keys go to the window there
    _iterate(0.3)
    assert calendar.grab_focus()
    _iterate(0.6)
    today = _day_read(calendar)
    assert today == "2026-10-21"
    x_input.key("Left")
    assert _day_read(calendar) == "2026-10-14"
    for held in (("Shift",), ()):
        x_input.key("Tab", *held)
        assert not calendar.has_focus()
        assert win.get_focus() is not None
        assert calendar.grab_focus()
    x_input.key("Right", "Alt")
    assert _day_read(calendar) == "2026-10-14" and calendar.has_focus()
    assert calendar.get_mapped()
    x_input.key("Left", "Alt")
    _iterate(0.8)  # also the time of the way back in a narrow window, to the list of the pages
    assert not calendar.get_mapped()


def _chart_page(narrow_window, monkeypatch, width):
    """The page of a made-up activity open over the list it was opened from, with its chart; the
    chart, its drawing and the window."""
    from openexpress.gui.activity_chart import ActivityChart

    page = _open_long_hike(narrow_window, monkeypatch, "en", width)
    (chart,) = [w for w in descendants(page) if isinstance(w, ActivityChart)]
    return page, chart, chart.get_root()


@pytest.mark.parametrize("width", [NARROWEST, 1000])
def test_the_window_s_keys_work_with_the_focus_on_the_chart(narrow_window, monkeypatch, x_input,
                                                            width):
    """Real keys: an arrow moves the cursor of the chart, Alt and an arrow are the window's, so
    that Alt+Left goes back to the list, as from any other widget."""
    page, chart, win = _chart_page(narrow_window, monkeypatch, width)
    area = chart.area
    x_input.move(*on_screen(win, win.get_width() / 2, 20))  # the keys go to the window there
    _iterate(0.3)
    assert area.grab_focus()
    _iterate(0.6)
    x_input.key("Right")
    first = chart.value_label.get_label()
    x_input.key("Right")
    said = chart.value_label.get_label()
    assert first and said and said != first
    x_input.key("Right", "Alt")
    assert chart.value_label.get_label() == said and area.has_focus()
    assert win.navigation.get_visible_page() is page
    x_input.key("Left", "Alt")
    _iterate(0.8)  # also the time of the way back
    assert win.navigation.get_visible_page() is not page
    assert chart.value_label.get_label() == said


@pytest.mark.parametrize("shown", [0.5, 0.65, 1.0])
@pytest.mark.parametrize("width", [NARROWEST, 1000])
def test_a_click_on_a_chart_cut_by_the_window_s_edge_does_not_scroll_the_page(
        narrow_window, monkeypatch, x_input, width, shown):
    """With a real pointer, a part of the chart under the window's lower edge (and whole): the
    place clicked is the cursor's and stays so, the page does not scroll under the pointer, and
    the chart has the focus for the keys."""
    page, chart, win = _chart_page(narrow_window, monkeypatch, width)
    area, scrolled = chart.area, _page_scroll(page)
    scroll = scrolled.get_vadjustment()
    area.place(area.series.times[0])  # its value said: the line of it is there before the click
    _iterate(0.3)
    top = scroll.get_value() + area.compute_bounds(scrolled)[1].get_y()
    scroll.set_value(top + area.get_height() * shown - scroll.get_page_size()
                     + (40 if shown == 1.0 else 0))
    _iterate(0.3)
    at, place = scroll.get_value(), area.compute_bounds(win)[1].get_y()
    x, y = on_screen(area, area.get_width() * 0.4, area.get_height() * min(shown, 0.3))
    x_input.move(x, y)
    _iterate(0.3)
    x_input.click()
    _iterate(0.6)  # also the time of a scroll's animation
    assert scroll.get_value() == at and area.compute_bounds(win)[1].get_y() == place
    said = chart.value_label.get_label()
    assert said and area.has_focus()
    x_input.move(x + 1, y)
    _iterate(0.2)
    assert chart.value_label.get_label() == said
    x_input.key("Right")
    assert chart.value_label.get_label() != said and scroll.get_value() == at
    # The focus from the keyboard shows the whole chart, as that of any widget.
    win.set_focus(None)
    assert area.grab_focus()
    _iterate(0.6)
    box = area.compute_bounds(scrolled)[1]
    assert box.get_y() >= 0 and box.get_y() + box.get_height() <= scrolled.get_height() + 1


def _controllers(widget) -> list:
    model = widget.observe_controllers()
    return [model.get_item(n) for n in range(model.get_n_items())]


@pytest.mark.parametrize("language", LANGUAGES)
def test_the_question_before_a_course_is_copied_fits_the_narrowest_window(narrow_window,
                                                                         language):
    """The question's content as wide as the narrowest window leaves it, the name of each of
    its lines on one line (its value wraps instead): a long course's name, its file's, a route
    and its warning."""
    from pathlib import Path

    from gi.repository import Gtk

    from openexpress import course_gpx, courses
    from openexpress.gui import courses_page

    narrow_window(language)  # the language and GNOME's font
    gpx = course_gpx.parse(gpx_file(gpx_route("Pętla wokół Kamiennej Góry przez Przełęcz "
                                              "Kowarską")).encode(), Path("petla.gpx"))
    plan = courses.AddPlan(gpx, gpx.lines[0].name, gpx.data,
                           "Petla_wokol_Kamiennej_Gory_przez_Przelecz_Kowarska.gpx",
                           "Garmin/NewFiles/Petla.gpx", 13_300_000_000)
    width = courses_page.question_width(NARROWEST)
    body = courses_page.question_body(plan, {}, width)
    holder = Gtk.Window(child=body)  # never shown
    assert _min_width(body) == width
    lines = [w for w in descendants(body) if isinstance(w, Gtk.Box)
             and w.get_orientation() == Gtk.Orientation.HORIZONTAL
             and isinstance(w.get_first_child(), Gtk.Label)]
    assert len(lines) == 3 and not any(line.get_first_child().get_wrap() for line in lines)
    holder.destroy()


@pytest.mark.parametrize("language", LANGUAGES)
def test_an_update_to_install_on_the_device_page_fits_the_narrowest_window(narrow_window,
                                                                          language):
    """The chip under the version and the name of the one update in the row "Device
    software": the page fits the narrowest window, the chip whole."""
    from gi.repository import Gtk

    win = narrow_window(language)
    _resize(win, NARROWEST, 800)
    _fill(win, "device")
    win.navigation.set_animate_transitions(False)
    win.navigation.push(win.device_view)
    win.select_section("watch")
    _iterate(0.3)
    assert win.update_chip.get_visible()
    assert win.update_chip.get_label() == pgettext("chip", "Component update")
    assert win.update_row.get_subtitle().startswith(_("Component update: {name} {version}").format(
        name="Wi-Fi, Bluetooth and ANT+ connectivity firmware", version="11.20"))
    assert win.device_view.get_width() <= NARROWEST
    _assert_fits(win.device_view, win)
    natural = win.update_chip.measure(Gtk.Orientation.HORIZONTAL, -1)[1]
    # The whole chip, its padding too (get_width() is the width inside the padding).
    ok, bounds = win.update_chip.compute_bounds(win)
    assert ok and bounds.get_width() >= natural


@pytest.mark.parametrize("language", LANGUAGES)
def test_the_row_of_the_primary_wearable_fits_the_narrowest_window(narrow_window, language):
    """Its title is long in Polish ("Podstawowe urządzenie noszone na ciele"); it wraps."""
    from gi.repository import Adw

    win = narrow_window(language)
    _resize(win, NARROWEST, 800)
    _fill(win, "device")
    win.navigation.set_animate_transitions(False)
    win.navigation.push(win.device_view)
    win.select_section("watch")
    _iterate(0.3)
    title = _("Primary Wearable")
    assert title in [w.get_title() for w in descendants(win.device_view)
                     if isinstance(w, Adw.ActionRow)]
    _assert_fits(win.device_view, win)


@pytest.mark.parametrize("language", [*LANGUAGES, "de"])
@pytest.mark.parametrize("hours", [22, 130, None], ids=["hours old", "days old", "not read"])
def test_the_row_of_the_satellite_data_fits_the_narrowest_window(narrow_window, clock, language,
                                                                  hours):
    """Its subtitle says how old the data on the device is, or when openExpress wrote it (in a
    language that has not translated these yet, in English); it wraps."""
    from datetime import timedelta

    from openexpress import satellite
    from openexpress.gui.device_page import show_satellite

    win = narrow_window(language)
    _resize(win, NARROWEST, 800)
    _fill(win, "device")
    s = win.session
    s.satellite = satellite.State(on=True, kind=satellite.RXNETWORKS,
                                  files={"GPE.bin": {"time": 0}, "GPES.bin": {"time": 0}},
                                  written_at=(clock.current - timedelta(hours=30)).timestamp())
    if hours is not None:
        stamp = int((clock.current - timedelta(hours=hours)).timestamp())
        s.satellite_times = {"GPE.bin": stamp, "GPES.bin": stamp}
    show_satellite(win)
    win.navigation.set_animate_transitions(False)
    win.navigation.push(win.device_view)
    win.select_section("watch")
    _iterate(0.3)
    assert win.satellite_row.get_visible() and win.satellite_row.get_subtitle()
    _assert_fits(win.device_view, win)


@pytest.mark.parametrize("language", LANGUAGES)
@pytest.mark.parametrize("on", [False, True], ids=["off", "on, nothing written yet"])
def test_the_row_of_the_satellite_data_off_or_not_written_fits_the_narrowest_window(
        narrow_window, language, on):
    """Its subtitle says what updates them: each sync or the button (off), the next sync or the
    button beside it (on, nothing written yet); it wraps."""
    from openexpress import satellite
    from openexpress.gui.device_page import show_satellite

    win = narrow_window(language)
    _resize(win, NARROWEST, 800)
    _fill(win, "device")
    win.session.satellite = satellite.State(on=on, kind=satellite.RXNETWORKS)
    show_satellite(win)
    win.navigation.set_animate_transitions(False)
    win.navigation.push(win.device_view)
    win.select_section("watch")
    _iterate(0.3)
    assert win.satellite_row.get_visible() and win.satellite_row.get_subtitle()
    _assert_fits(win.device_view, win)


@pytest.mark.parametrize("language", LANGUAGES)
def test_the_bar_with_stop_waiting_fits_the_narrowest_window(narrow_window, language):
    """The bar at the bottom while TrueUp waits, with Stop Waiting."""
    import threading

    from gi.repository import Gtk

    from openexpress.progress import TimedWait

    win = narrow_window(language)
    _resize(win, NARROWEST, 800)
    _fill(win, "device")
    win.session.stop_waiting = threading.Event()
    win.set_busy(True, "Sync", device=True)
    win._show_progress(TimedWait("Waiting 3 min 20 s for Garmin Connect to prepare TrueUp (the "
                                 "daily totals of all your devices)…", done=0.3))
    _iterate(0.1)
    assert win.stop_wait_button.get_visible()
    assert win.action_bar.measure(Gtk.Orientation.HORIZONTAL, -1)[0] <= NARROWEST


def _starts(label, anywhere=False) -> set[int]:
    """Where the lines of a label begin, but the first (offsets of its characters): as it is
    laid out, or `anywhere` it may be broken (its text laid out a pixel wide)."""
    from gi.repository import Pango

    layout = label.get_layout()
    if anywhere:
        layout = layout.copy()
        layout.set_width(1)
        layout.set_wrap(Pango.WrapMode.WORD)
    text, lines, starts = label.get_label().encode(), layout.get_iter(), set()
    while lines.next_line():
        starts.add(len(text[:lines.get_index()].decode()))
    return starts


HIKING, CYCLING, RUNNING = 17, 2, 1  # FIT sports: a pace, a speed, a pace
LONG_DETAILS = 15  # the rows of details of _long_hike; a ride has no steps


def _long_hike(sport=HIKING):
    """A hike (or a ride) with all five tiles at their longest (two by two in a narrow window)
    and the chart of three series (its switch: the longest names), its row a copy in a backup
    with positions (the GPX button in its header bar)."""
    from openexpress import activities, fit

    start = int(datetime(2026, 12, 31, 23, 59).timestamp())
    samples = tuple(fit.Sample(start + s, distance=s * 0.2, speed=0.2, heart_rate=200,
                               altitude=4000 + s, latitude=51.5 + s * 1e-7,
                               longitude=-0.17 + s * 1e-7) for s in range(0, 359_999, 60))
    zones = fit.HeartRateZones(times=(359_999,) * 6, bounds=(219, 229, 239, 249, 254, 255),
                               method="threshold", max_heart_rate=255,
                               threshold_heart_rate=249)
    data = fit.ActivityData(fit.FileState.DAMAGED, start=start, sport=sport,
                            timer_time=359_999.0, distance=123_456.0, avg_speed=0.2,
                            avg_heart_rate=200, max_heart_rate=220, calories=9_999,
                            ascent=9_999, samples=samples, zones=zones, aerobic_effect=4.9,
                            anaerobic_effect=1.9, training_load=9_999.0,
                            elapsed_time=999_999.0, descent=9_999, min_altitude=-400.0,
                            max_altitude=8_848.0, max_speed=0.2, avg_cadence=255.0,
                            max_cadence=255.0, cycles=61_728.0, min_heart_rate=30,
                            avg_temperature=-40.0, min_temperature=-40.0,
                            max_temperature=-40.0, avg_respiration=60.0, min_respiration=10.0,
                            max_respiration=60.0, active_time=359_000.0, rest_time=999.0)
    read = activities.Read(
        activities.Activity(activities.Source.BACKUP, "/backup/hike.fit", "hike.fit", 1, 1.0,
                            datetime(2026, 12, 31, 23, 59)),
        fit.ActivitySummary(fit.FileState.DAMAGED, start=start, sport=sport, has_positions=True))
    return read, data


def _zone_bounds_break_between_words(zones) -> None:
    """Each zone's bounds on one line, or broken between words: never inside a word."""
    from gi.repository import Gtk

    for row in zones.rows:
        _name, span, _share = [w for w in descendants(row) if isinstance(w, Gtk.Label)]
        bounds = span.get_label()
        spaces = {i + 1 for i, c in enumerate(bounds) if c == " "}
        dashes = {i + 1 for i, c in enumerate(bounds) if c == "–"}
        assert _starts(span) <= spaces, bounds  # a range on one line
        # Pango breaks after a dash whatever it is told; nowhere else in a word.
        assert _starts(span, anywhere=True) <= spaces | dashes, bounds


def _trail_run(sport=RUNNING):
    """A made-up run (15.80 km in 1:47:42, 6:49 /km, 431 m up) or ride, a record every 10 s, its
    heart rate, elevation and pace (or speed) changing, so that each colours the track with ends
    of its own: words of other widths in the legend under the map."""
    from openexpress import activities, fit

    start = int(datetime(2026, 11, 21, 9, 14).timestamp())
    total, distance, samples = 6462, 0.0, []
    for s in range(0, total, 10):
        phase = s / total
        speed = (7.0 + 2.0 * math.sin(phase * 17) if sport == CYCLING
                 else 2.45 + 0.4 * math.sin(phase * 23))
        distance += speed * 10
        samples.append(fit.Sample(start + s, distance=distance, speed=speed,
                                  heart_rate=round(140 + 18 * math.sin(phase * 11)),
                                  altitude=240 + 190 * math.sin(phase * 3),
                                  latitude=54.40 + 0.03 * math.sin(phase * 6.3),
                                  longitude=18.55 + 0.05 * math.cos(phase * 6.3)))
    data = fit.ActivityData(fit.FileState.WHOLE, start=start, sport=sport, timer_time=float(total),
                            distance=distance, avg_speed=distance / total, avg_heart_rate=140,
                            max_heart_rate=170, calories=900, ascent=431, samples=tuple(samples))
    read = activities.Read(
        activities.Activity(activities.Source.DEVICE, "GARMIN/Activity/run.fit", "run.fit", 1,
                            1.0, datetime(2026, 11, 21, 9, 14)),
        fit.ActivitySummary(fit.FileState.WHOLE, start=start, sport=sport, has_positions=True))
    return read, data


def _run_from_its_row(narrow_window, monkeypatch, language, sport, width):
    """The window in `language` at `width`, the page of the made-up run (or ride) opened as the
    user opens it, from its row on the Activities page, before the yes to the map's tiles (its
    note under the legend); its page and its map."""
    from fakes import RunNow

    from openexpress.gui import activities_page, activity_map, activity_page

    win = narrow_window(language, width=width)
    _fill(win, "activities")
    win.navigation.set_animate_transitions(False)
    win.navigation.push(win.device_view)
    win.select_section("activities")
    read, data = _trail_run(sport)
    monkeypatch.setattr(activity_page, "_data", lambda found, activity: data)
    monkeypatch.setattr(activity_map, "_fetch",
                        lambda url, etag: activity_map.Fetched(404, None, None, 0))
    activity_map.set_tiles(False)
    win.run_task = RunNow()
    activities_page.activity_row(win, read).activate()
    _iterate(0.3)
    page = win.navigation.get_visible_page()
    assert page.get_tag() == "activity"
    (shown,) = [w for w in descendants(page) if isinstance(w, activity_map.ActivityMap)]
    return page, shown


# The widths where a series wrapped its words otherwise in some language (measured before the
# legend took the room of its widest words), and the narrowest, the breakpoint and a wide one.
SERIES_WIDTHS = [360, 460, 560, 620, 700, 760, 840, 920, 1000, 1060]


@pytest.mark.parametrize("sport", [RUNNING, CYCLING])
@pytest.mark.parametrize("language", LANGUAGES)
def test_another_series_moves_nothing_under_the_map(narrow_window, monkeypatch, language, sport):
    """Each button of the series under the map clicked in turn, the first again at the end: the
    section under the map (Elevation) stays where it was after each click, at every width where
    the words of a series used to wrap otherwise, in every language, for a run and a ride."""
    from gi.repository import Gtk

    from openexpress.gui.activity_overview import ElevationSection

    moved = []
    for width in SERIES_WIDTHS:
        page, shown = _run_from_its_row(narrow_window, monkeypatch, language, sport, width)
        (below,) = [w for w in descendants(page) if isinstance(w, ElevationSection)]
        buttons = [w for w in descendants(shown.legend) if isinstance(w, Gtk.ToggleButton)]
        assert len(buttons) == 3, [b.get_label() for b in buttons]
        places = [round(below.compute_bounds(page)[1].get_y())]
        for button in [*buttons[1:], buttons[0]]:
            button.emit("clicked")
            _iterate(0.1)
            assert button.get_active()
            places.append(round(below.compute_bounds(page)[1].get_y()))
        if len(set(places)) > 1:
            moved.append(f"{width} px: {places}")
    assert moved == [], "the section under the map moved with the series: " + "; ".join(moved)


@pytest.mark.parametrize("sport", [RUNNING, CYCLING])
@pytest.mark.parametrize("language", LANGUAGES)
def test_nothing_of_the_map_and_its_row_sticks_out_of_the_narrowest_window(
        narrow_window, monkeypatch, language, sport):
    """At 360 px the column of the page keeps its margin on both sides, and the map, the buttons
    of the series, the legend, the switch "Colours" and the note about OpenStreetMap are all
    within it, in every language, for a run and a ride (their longest names of the series): the
    buttons one under the other when they have no room side by side, in their order."""
    from gi.repository import Gtk

    from openexpress.gui.activity_overview import Heading
    from openexpress.gui.words import chart_series_name

    page, shown = _run_from_its_row(narrow_window, monkeypatch, language, sport, NARROWEST)
    legend = shown.legend
    note = shown.note.get_first_child()  # the paragraph about OpenStreetMap
    assert isinstance(note, Gtk.Label) and "OpenStreetMap" in note.get_label()
    (heading,) = [w for w in descendants(page) if isinstance(w, Heading)]
    margin = heading.compute_bounds(page)[1].get_x()  # the column's, on the left
    assert margin >= 12
    parts = {"the column": heading, "the map": shown.overlay, "the buttons": legend.buttons,
             "the legend": legend, "the switch": legend.switch, "the note": note}
    out = []
    for name, part in parts.items():
        assert part.get_visible() and part.get_mapped(), name
        bounds = part.compute_bounds(page)[1]
        left, right = bounds.get_x(), bounds.get_x() + bounds.get_width()
        if left < margin - 0.5 or right > page.get_width() - margin + 0.5:
            out.append(f"{name} {left:.0f}–{right:.0f} px of {page.get_width()}")
    assert out == [], f"out of the column ({margin:.0f} px each side): " + "; ".join(out)
    buttons = [w for w in descendants(legend.buttons) if isinstance(w, Gtk.ToggleButton)]
    assert [b.get_label() for b in buttons] == [chart_series_name(kind) for kind in (
        "heart rate", "elevation", "speed" if sport == CYCLING else "pace")]
    boxes = [b.compute_bounds(page)[1] for b in buttons]
    across, down = ([round(getattr(b, f"get_{axis}")()) for b in boxes] for axis in "xy")
    one_line = len(set(down)) == 1 and across == sorted(across)
    stacked = len(set(across)) == 1 and down == sorted(down)
    assert one_line or stacked, (across, down)


@pytest.mark.parametrize("width", [NARROWEST, 1000])
def test_tab_goes_through_the_buttons_of_the_series_then_the_switch(narrow_window, monkeypatch,
                                                                   x_input, width):
    """Real keys: in the row under the map Tab goes through the buttons of the series in their
    order, then to the switch "Colours", also where the buttons have no room side by side
    (French at 360 px, the longest names of the series)."""
    from gi.repository import Gtk

    page, shown = _run_from_its_row(narrow_window, monkeypatch, "fr", RUNNING, width)
    legend = shown.legend
    buttons = [w for w in descendants(legend) if isinstance(w, Gtk.ToggleButton)]
    win = legend.get_root()
    x_input.move(*on_screen(win, win.get_width() / 2, 20))  # the keys go to the window there
    _iterate(0.3)
    assert buttons[0].grab_focus()
    _iterate(0.2)
    went = [win.get_focus()]
    for _step in range(len(buttons)):
        x_input.key("Tab")
        went.append(win.get_focus())
    assert [b.get_label() for b in buttons] == ["Fréquence cardiaque", "Altitude", "Allure"]
    assert went == [*buttons, legend.switch], [
        w.get_label() if isinstance(w, Gtk.Button) else type(w).__name__ for w in went]


def test_tab_leaves_the_buttons_of_the_chart(narrow_window, monkeypatch, x_input):
    """Real keys: Tab from the last button of the chart's series goes on to the chart."""
    from gi.repository import Gtk

    from openexpress.gui.activity_chart import ActivityChart

    page, _shown = _run_from_its_row(narrow_window, monkeypatch, "en", RUNNING, 1000)
    (chart,) = [w for w in descendants(page) if isinstance(w, ActivityChart)]
    buttons = [w for w in descendants(chart) if isinstance(w, Gtk.ToggleButton)]
    win = chart.get_root()
    x_input.move(*on_screen(win, win.get_width() / 2, 20))  # the keys go to the window there
    _iterate(0.3)
    assert buttons[-1].grab_focus()
    _iterate(0.2)
    x_input.key("Tab")
    went = win.get_focus()
    assert went not in buttons and went.is_ancestor(chart), type(went).__name__


@pytest.mark.parametrize("tiles", [False, True])  # the map before the yes, and after
@pytest.mark.parametrize("sport", [HIKING, CYCLING])
@pytest.mark.parametrize("language", LANGUAGES)
def test_the_page_of_an_activity_fits_the_narrowest_window(narrow_window, monkeypatch, language,
                                                           sport, tiles):
    """Its heading (the dot of its sport hidden), the damaged file said under it, the map with
    its note and button (or its attribution), its numbers two by two, its elevation, its heart
    rate with the bar of its zones and their rows, the chart with its switch and the value at
    its cursor, its kilometres, training effect, its details open (their longest values), the
    GPX button in the header bar."""
    from fakes import RunNow
    from gi.repository import Gtk

    from openexpress.gui import activity_map, activity_overview, activity_page
    from openexpress.gui.activity_chart import ActivityChart
    from openexpress.gui.activity_details import DetailsList
    from openexpress.gui.activity_effect import EffectList
    from openexpress.gui.activity_laps import LapList
    from openexpress.gui.activity_zones import ZoneList, ZoneShares
    from openexpress.gui.words import chart_series_name

    win = narrow_window(language)
    _resize(win, NARROWEST, 800)
    _fill(win, "activities")
    win.navigation.set_animate_transitions(False)
    win.navigation.push(win.device_view)
    win.select_section("activities")
    read, data = _long_hike(sport)
    monkeypatch.setattr(activity_page, "_data", lambda found, activity: data)
    monkeypatch.setattr(activity_map, "_fetch",
                        lambda url, etag: activity_map.Fetched(404, None, None, 0))
    activity_map.set_tiles(tiles)
    win.run_task = RunNow()
    activity_page.open_activity(win, read)
    _iterate(0.3)
    page = win.navigation.get_visible_page()
    assert page.get_tag() == "activity"
    shown = [w.get_text() for w in descendants(page) if isinstance(w, Gtk.Label)]
    assert {"99:59:59", "9999\u00a0m"} <= set(shown)
    (card,) = [w for w in descendants(page) if isinstance(w, activity_overview.NumbersCard)]
    lines = {round(c.compute_bounds(card)[1].get_y()) for c in card.cells}
    assert len(card.cells) == 4 and len(lines) == 2  # two by two
    assert [w for w in descendants(page) if isinstance(w, activity_overview.ElevationSection)]
    buttons = [w for w in descendants(page) if isinstance(w, Gtk.ToggleButton)]
    under_map = [b for b in buttons if b.get_ancestor(activity_map.ActivityMap) is not None]
    assert len(buttons) - len(under_map) == 2  # the chart's switch
    assert [b.get_label() for b in under_map] == [chart_series_name(kind) for kind in (
        "heart rate", "elevation", "speed" if sport == CYCLING else "pace")]
    (chart,) = [w for w in descendants(page) if isinstance(w, ActivityChart)]
    chart.area.place(180_000)
    assert chart.value_label.get_label()
    _iterate(0.1)
    value = chart.value_label.compute_bounds(chart)[1]
    switch = next(w for w in descendants(chart) if isinstance(w, Gtk.ToggleButton)).compute_bounds(
        chart)[1]
    assert value.get_y() >= switch.get_y() + switch.get_height()  # under the switch, narrow
    (shown,) = [w for w in descendants(page) if isinstance(w, activity_map.ActivityMap)]
    assert shown.legend.get_visible() and shown.legend.scale.get_visible()  # the track's colours
    assert shown.attribution.get_visible() is tiles
    assert shown.note.get_visible() is not tiles
    assert [w for w in descendants(page) if isinstance(w, LapList)]  # its kilometres: no laps kept
    (zones,) = [w for w in descendants(page) if isinstance(w, ZoneList)]  # the longest words
    _zone_bounds_break_between_words(zones)
    assert [w for w in descendants(zones) if isinstance(w, ZoneShares)]
    assert [w for w in descendants(page) if isinstance(w, EffectList)]  # the scale's longest words
    (details,) = [w for w in descendants(page) if isinstance(w, DetailsList)]  # open, every row
    details.expander.set_expanded(True)
    assert len(details.rows) == LONG_DETAILS - (sport == CYCLING)
    _iterate(0.2)
    (dot,) = [w for w in descendants(page) if w.has_css_class("oe-sport-dot")]
    assert not dot.get_visible()  # not in a narrow window: the title has the whole width
    (heading,) = [w for w in descendants(page) if isinstance(w, activity_overview.Heading)]
    assert all(not w.get_layout().is_ellipsized() for w in descendants(heading)
               if isinstance(w, Gtk.Label))
    _assert_fits(page, win)
    assert page.get_width() <= NARROWEST


def _run_through_four_zones():
    """A hike of 1:47:42 (made-up), a record every 6 s: its heart rate in waves from 97 to 170
    bpm, through zones 1 to 4 (zone 5 above the axis), its distance and elevation."""
    import math

    from openexpress import activities, fit

    start = int(datetime(2026, 12, 31, 9, 0).timestamp())
    samples = tuple(fit.Sample(start + s, distance=s * 1.5, speed=1.5,
                               heart_rate=round(133.5 + 36.5 * math.sin(2 * math.pi * s / 1800)),
                               altitude=200 + 150 * math.sin(math.pi * s / 6462))
                    for s in range(0, 6463, 6))
    zones = fit.HeartRateZones(times=(600, 1800, 1800, 1200, 1062, 0),
                               bounds=(120, 140, 155, 165, 178, 190), method="threshold",
                               max_heart_rate=190, threshold_heart_rate=165)
    data = fit.ActivityData(fit.FileState.WHOLE, start=start, sport=HIKING, timer_time=6462.0,
                            distance=9_693.0, avg_heart_rate=134, max_heart_rate=170,
                            samples=samples, zones=zones)
    read = activities.Read(
        activities.Activity(activities.Source.DEVICE, "GARMIN/Activity/hike.fit", "hike.fit", 1,
                            1.0),
        fit.ActivitySummary(fit.FileState.WHOLE, start=start, sport=HIKING, has_positions=False))
    return read, data


@pytest.mark.parametrize("dark", [False, True])
@pytest.mark.parametrize("language", LANGUAGES)
@pytest.mark.parametrize(("width", "times"), [(NARROWEST, (0, 1800, 3600, 5400)),
                                              (1000, tuple(range(0, 6001, 600)))])
def test_the_chart_of_heart_rate_keeps_its_times_beside_the_names_of_the_zones(
        narrow_window, monkeypatch, width, times, language, dark):
    """The names of the four bands on the chart's right narrow its plot, not its times: every
    half hour in the narrowest window, every ten minutes at 1000 px, as on the plot's full
    width; each name after its square, whole in the chart, the margin no wider than the widest
    of the four names in the window's language needs; drawn again, the chart is the same.
    Pace then has the whole width, and heart rate, shown again, is drawn as at first."""
    from fakes import RunNow, plot_without_zones, zone_marks, zone_marks_misplaced
    from gi.repository import Adw, Gtk

    from openexpress.gui import activity_chart, activity_page, words
    from openexpress.gui.activity_chart import ActivityChart

    win = narrow_window(language, width=width)
    style = Adw.StyleManager.get_default()
    style.set_color_scheme(Adw.ColorScheme.FORCE_DARK if dark else Adw.ColorScheme.FORCE_LIGHT)
    try:
        _fill(win, "activities")
        win.navigation.set_animate_transitions(False)
        win.navigation.push(win.device_view)
        win.select_section("activities")
        read, data = _run_through_four_zones()
        monkeypatch.setattr(activity_page, "_data", lambda found, activity: data)
        win.run_task = RunNow()
        activity_page.open_activity(win, read)
        _iterate(0.3)
        page = win.navigation.get_visible_page()
        (chart,) = [w for w in descendants(page) if isinstance(w, ActivityChart)]
        area = chart.area
        background = "#222226" if dark else "#fafafb"

        def drawn():
            marks = zone_marks(monkeypatch, area, background)
            return activity_chart._plot(area, area.get_width(), area.get_height()), marks

        plot, marks = drawn()
        assert plot.times.ticks == times
        assert sorted(marks["names"]) == sorted(words.zone_name(zone) for zone in range(1, 5))
        assert zone_marks_misplaced(marks, plot, area.get_width()) == []
        again, marks_again = drawn()
        assert (again, marks_again["pixels"]) == (plot, marks["pixels"])
        buttons = [w for w in descendants(chart) if isinstance(w, Gtk.ToggleButton)]
        buttons[1].set_active(True)
        pace, _marks = drawn()
        assert area.series.kind == "pace"
        assert pace.right == plot_without_zones(area).right
        buttons[0].set_active(True)
        back, marks_back = drawn()
        assert (back, marks_back["pixels"]) == (plot, marks["pixels"])
    finally:
        style.set_color_scheme(Adw.ColorScheme.DEFAULT)


def _journal_line() -> dict:
    """A made-up line of the activity journal at its longest: a long kind, every zone, the
    largest numbers, its shape and profile."""
    start = int(datetime(2026, 12, 31, 23, 59).timestamp())
    return {"v": 1, "kind": "activity", "key": "made up", "file": {"name": "a.fit", "size": 1},
            "from": "device", "start": start, "utc_offset": 3600, "sport": 37, "sub_sport": None,
            "timer_time": 359_999.0, "elapsed_time": 359_999.0, "distance": 1_234_567.0,
            "ascent": 99_999, "min_altitude": -400.0, "max_altitude": 8_848.0,
            "avg_heart_rate": 200, "max_heart_rate": 255,
            "zones": [3600, 3600, 3600, 3600, 3600, 3600], "avg_speed": 0.2, "calories": 9_999,
            "has_track": True, "has_heart_rate": True,
            "units": {"distance": "metric", "elevation": "metric", "speed": "metric"},
            "shape": {"width": 900, "height": 400,
                      "points": [[0, 300], [250, 0], [600, 400], [1000, 100], [0, 300]]},
            "profile": [40, 80, 8848, 150, -400]}


@pytest.mark.parametrize("width", [NARROWEST, 1000])
@pytest.mark.parametrize("language", LANGUAGES)
def test_the_page_of_an_activity_from_the_journal_fits_the_narrowest_window(narrow_window,
                                                                            language, width):
    """From the journal alone, at its longest: its heading and where it comes from wrapped, its
    shape, its numbers two by two (four on a line in a wide window), its elevation and its heart
    rate with the legend of every zone wrapped; no GPX button."""
    from gi.repository import Gtk

    from openexpress.gui import activity_overview, activity_page
    from openexpress.gui.activity_zones import ZoneList, ZoneShares

    win = narrow_window(language, width=width)
    _fill(win, "activities")
    win.navigation.set_animate_transitions(False)
    win.navigation.push(win.device_view)
    win.select_section("activities")
    activity_page.open_from_journal(win, _journal_line())
    _iterate(0.3)
    page = win.navigation.get_visible_page()
    assert page.get_tag() == "activity-journal"
    (card,) = [w for w in descendants(page) if isinstance(w, activity_overview.NumbersCard)]
    lines = {round(c.compute_bounds(card)[1].get_y()) for c in card.cells}
    assert len(card.cells) == 4 and len(lines) == (2 if width == NARROWEST else 1)
    assert [w for w in descendants(page) if isinstance(w, activity_overview.ShapeCard)]
    assert [w for w in descendants(page) if isinstance(w, activity_overview.ElevationSection)]
    (shares,) = [w for w in descendants(page) if isinstance(w, ZoneShares)]
    legend = [w for w in descendants(shares) if isinstance(w, Gtk.Label)]
    assert len(legend) == 6 and all(w.get_layout().get_line_count() == 1 for w in legend)
    assert not [w for w in descendants(page) if isinstance(w, Gtk.Button)
                and w.get_tooltip_text() and "GPX" in w.get_tooltip_text()]
    beside = [s.said for s in descendants(page)
              if isinstance(s, (activity_overview.ElevationSection, ZoneList))]
    assert len(beside) == 2
    if width == NARROWEST:
        _assert_fits(page, win)
        assert page.get_width() <= NARROWEST
    else:  # the words beside a title on one line, wrapped only when there is no room
        assert [w.get_layout().get_line_count() for w in beside] == [1, 1]


@pytest.mark.parametrize("language", LANGUAGES)
def test_the_page_of_an_activity_in_miles_fits_the_narrowest_window(narrow_window, monkeypatch,
                                                                    language):
    """A device set to miles and feet, the longest numbers: its splits in miles, its details
    and the chart in feet and miles; the page no wider than the narrowest window."""
    import dataclasses

    from fakes import RunNow
    from gi.repository import Adw

    from openexpress import fit
    from openexpress.gui import activity_map, activity_page
    from openexpress.gui.activity_details import DetailsList

    win = narrow_window(language)
    _resize(win, NARROWEST, 800)
    _fill(win, "activities")
    win.navigation.set_animate_transitions(False)
    win.navigation.push(win.device_view)
    win.select_section("activities")
    read, data = _long_hike()
    data = dataclasses.replace(data, units=fit.Units("statute", "statute", "statute"))
    monkeypatch.setattr(activity_page, "_data", lambda found, activity: data)
    activity_map.set_tiles(False)
    win.run_task = RunNow()
    activity_page.open_activity(win, read)
    _iterate(0.3)
    page = win.navigation.get_visible_page()
    rows = [w for w in descendants(page) if isinstance(w, Adw.ActionRow)]
    assert rows[0].get_title() == _("Mile {number}").format(number=1)
    (details,) = [w for w in descendants(page) if isinstance(w, DetailsList)]
    details.expander.set_expanded(True)
    _iterate(0.2)
    assert any(r.value.get_label().endswith(" ft") for r in details.rows)
    _assert_fits(page, win)
    assert page.get_width() <= NARROWEST


@pytest.mark.parametrize("kind", ["file", "journal"])
@pytest.mark.parametrize("language", LANGUAGES)
def test_the_whole_time_below_zone_1_fits_the_narrowest_window(narrow_window, monkeypatch,
                                                               language, kind):
    """All the time below zone 1: its one sentence (with where zone 1 begins from a file,
    without it from the journal) wraps in the narrowest window."""
    import dataclasses

    from fakes import RunNow
    from gi.repository import Gtk

    from openexpress.gui import activity_map, activity_page
    from openexpress.gui.activity_zones import ZoneList

    win = narrow_window(language, width=NARROWEST)
    _resize(win, NARROWEST, 800)
    _fill(win, "activities")
    win.navigation.set_animate_transitions(False)
    win.navigation.push(win.device_view)
    win.select_section("activities")
    activity_map.set_tiles(False)
    if kind == "file":
        read, data = _long_hike()
        data = dataclasses.replace(data, zones=dataclasses.replace(
            data.zones, times=(359_999, 0, 0, 0, 0, 0)))
        monkeypatch.setattr(activity_page, "_data", lambda found, activity: data)
        win.run_task = RunNow()
        activity_page.open_activity(win, read)
    else:
        activity_page.open_from_journal(win, {**_journal_line(),
                                              "zones": [359_999, 0, 0, 0, 0, 0]})
    _iterate(0.3)
    page = win.navigation.get_visible_page()
    (zones,) = [w for w in descendants(page) if isinstance(w, ZoneList)]
    said = [w.get_label() for w in descendants(zones) if isinstance(w, Gtk.Label)
            and not w.is_ancestor(zones.header)]
    assert said == [
        _("The whole time below Zone 1 (below {rate})").format(
            rate=_("{rate} bpm").format(rate=219)) if kind == "file"
        else _("The whole time below Zone 1")]
    _assert_fits(page, win)
    assert page.get_width() <= NARROWEST


PHONE_HEIGHT = 640  # a window as tall as a phone's screen, its header bar in it


@pytest.mark.parametrize("kind", ["file", "journal"])
@pytest.mark.parametrize("language", LANGUAGES)
def test_the_numbers_of_an_activity_are_seen_without_scrolling(narrow_window, monkeypatch,
                                                               language, kind):
    """The narrowest window, as tall as a phone: the card of numbers right under the heading
    (and the line of where the page comes from), the whole of it seen before the page is
    scrolled; the map, or the journal's shape, under it."""
    from fakes import RunNow

    from openexpress.gui import activity_map, activity_overview, activity_page

    win = narrow_window(language, width=NARROWEST)
    _resize(win, NARROWEST, PHONE_HEIGHT)
    _fill(win, "activities")
    win.navigation.set_animate_transitions(False)
    win.navigation.push(win.device_view)
    win.select_section("activities")
    activity_map.set_tiles(False)
    if kind == "file":
        read, data = _long_hike()
        monkeypatch.setattr(activity_page, "_data", lambda found, activity: data)
        win.run_task = RunNow()
        activity_page.open_activity(win, read)
    else:
        activity_page.open_from_journal(win, _journal_line())
    page = win.navigation.get_visible_page()
    _crossfaded(page)
    _iterate(0.1)
    scrolled = _page_scroll(page)
    (card,) = [w for w in descendants(page) if isinstance(w, activity_overview.NumbersCard)]
    below = activity_map.ActivityMap if kind == "file" else activity_overview.ShapeCard
    (under,) = [w for w in descendants(page) if isinstance(w, below)]
    assert card.get_next_sibling() is under
    assert scrolled.get_vadjustment().get_value() == 0
    _found, seen = card.compute_bounds(scrolled)
    assert seen.get_y() >= 0
    assert seen.get_y() + seen.get_height() <= scrolled.get_height()


def _page_stack(page):
    """The stack of an activity's page: its spinner, its content, its message."""
    from gi.repository import Gtk

    (stack,) = [w for w in descendants(page) if isinstance(w, Gtk.Stack)]
    return stack


def _page_scroll(page):
    """The scrolled window of an activity's page: its stack's child "content" (while the stack
    crossfades from the spinner, the spinner's status page is mapped too, with a scrolled
    window of its own)."""
    return _page_stack(page).get_child_by_name("content")


def _crossfaded(page) -> None:
    """The stack of an activity's page done with its crossfade (200 ms, longer on a loaded
    machine), however long it takes."""
    from fakes import turn_until

    stack = _page_stack(page)
    assert turn_until(lambda: not stack.get_transition_running())


def test_the_scroll_of_an_activity_s_page_while_its_spinner_fades(narrow_window, monkeypatch):
    """While the page's stack crossfades from its spinner to its content, two scrolled windows
    are mapped (the spinner's status page has one of its own): the page's is its content's.
    The crossfade made long, so that it is under way whatever the machine's load (animations on,
    which narrow_window turns off)."""
    from fakes import RunNow
    from gi.repository import Gtk

    from openexpress.gui import activity_map, activity_page

    win = narrow_window("en", width=NARROWEST)
    Gtk.Settings.get_default().set_property("gtk-enable-animations", True)
    _fill(win, "activities")
    win.navigation.set_animate_transitions(False)
    win.navigation.push(win.device_view)
    win.select_section("activities")
    activity_map.set_tiles(False)
    read, data = _long_hike()
    monkeypatch.setattr(activity_page, "_data", lambda found, activity: data)
    win.run_task = RunNow()
    activity_page.open_activity(win, read)
    page = win.navigation.get_visible_page()
    (stack,) = [w for w in descendants(page) if isinstance(w, Gtk.Stack)]
    stack.set_transition_duration(0)
    stack.set_visible_child_name("loading")
    _iterate(0.1)
    stack.set_transition_duration(60_000)
    stack.set_visible_child_name("content")
    _iterate(0.1)
    assert stack.get_transition_running()
    assert len([w for w in descendants(page) if isinstance(w, Gtk.ScrolledWindow)
                and w.get_mapped()]) == 2
    assert _page_scroll(page) is stack.get_child_by_name("content")


def _open_long_hike(narrow_window, monkeypatch, language, width):
    """The window of this width with the page of _long_hike open (no tiles under its map)."""
    from fakes import RunNow

    from openexpress.gui import activity_map, activity_page

    win = narrow_window(language, width=width)
    _resize(win, width, 800)
    _fill(win, "activities")
    win.navigation.set_animate_transitions(False)
    win.navigation.push(win.device_view)
    win.select_section("activities")
    activity_map.set_tiles(False)
    read, data = _long_hike()
    monkeypatch.setattr(activity_page, "_data", lambda found, activity: data)
    win.run_task = RunNow()
    activity_page.open_activity(win, read)
    _iterate(0.3)
    return win.navigation.get_visible_page()


@pytest.mark.parametrize(("language", "width", "under"), [
    ("es", NARROWEST, True), ("es", 1000, False), ("en", 1000, False)])
def test_the_bounds_of_a_zone_go_under_its_name_only_where_they_do_not_fit_beside_it(
        narrow_window, monkeypatch, language, width, under):
    """The hike at its largest values: the bounds of the time below zone 1 beside its name, its
    time and share at the end of their line; under the name where they do not fit beside it (in
    Spanish in the narrowest window), the time still at the end of the first line."""
    from gi.repository import Gtk

    from openexpress.gui.activity_zones import ZoneRow
    from openexpress.gui.words import zone_name

    page = _open_long_hike(narrow_window, monkeypatch, language, width)
    (row,) = [w for w in descendants(page) if isinstance(w, ZoneRow) and w.get_mapped()
              and any(isinstance(d, Gtk.Label) and d.get_text() == zone_name(0)
                      for d in descendants(w))]
    name, bounds, share = [w for w in descendants(row) if isinstance(w, Gtk.Label)]
    tops = [round(w.compute_bounds(row)[1].get_y()) for w in (name, bounds, share)]
    below = tops[1] >= name.compute_bounds(row)[1].get_y() + name.get_height()
    assert below == under, tops
    ends = [w.compute_bounds(row)[1] for w in (name, share)]
    assert ends[1].get_x() > ends[0].get_x() + ends[0].get_width()  # the time beside the name
    _assert_fits(page, win=page.get_root())


def _beside_or_under(section, title: str) -> str:
    """How the header of a section shows the words beside its title (section.said): "beside"
    its title and description, none of them wrapped nor cut; or "under" them, at their start,
    only when they do not fit on one line side by side."""
    from gi.repository import Gtk

    lead = [w for w in descendants(section.header.lead)
            if isinstance(w, Gtk.Label) and w.get_mapped()]
    head, said = lead[0], section.said
    assert head.get_label() == title

    def box(widget):
        return widget.compute_bounds(section)[1]

    assert not head.get_layout().is_ellipsized()
    words = box(said)
    if words.get_y() >= max(box(w).get_y() + box(w).get_height() for w in lead) - 0.5:
        assert abs(words.get_x() - box(head).get_x()) <= 1  # at the start
        natural = (max(w.measure(Gtk.Orientation.HORIZONTAL, -1)[1] for w in lead)
                   + said.measure(Gtk.Orientation.HORIZONTAL, -1)[1])
        assert natural > section.get_width() - 24  # no room for both, a gap between
        return "under"
    assert said.get_layout().get_line_count() == 1
    for w in lead:
        assert w.get_layout().get_line_count() == 1
        assert words.get_x() >= box(w).get_x() + w.get_layout().get_pixel_size()[0]
    return "beside"


@pytest.mark.parametrize("width", [NARROWEST, 480, 640])
@pytest.mark.parametrize("language", LANGUAGES)
def test_the_words_beside_a_section_s_title_go_under_it_without_room(narrow_window, monkeypatch,
                                                                     language, width):
    """The headers of the heart rate zones (how the bounds were worked out, and the average and
    highest heart rate) and of the elevation (its lowest and highest point): side by side while
    both fit on one line, else one under the other; never both wrapped side by side."""
    from openexpress.gui import activity_overview
    from openexpress.gui.activity_zones import ZoneList

    page = _open_long_hike(narrow_window, monkeypatch, language, width)
    (zones,) = [w for w in descendants(page) if isinstance(w, ZoneList)]
    (elevation,) = [w for w in descendants(page)
                    if isinstance(w, activity_overview.ElevationSection)]
    found = (_beside_or_under(zones, _("Heart Rate Zones")),
             _beside_or_under(elevation, pgettext("activity chart", "Elevation")))
    if width == NARROWEST:  # the bounds' words are long: under, in either language
        assert found[0] == "under"


@pytest.mark.parametrize("width", [NARROWEST, 480, 640])
@pytest.mark.parametrize("language", LANGUAGES)
def test_a_long_title_of_the_elevation_has_its_words_under_it(narrow_window, monkeypatch,
                                                              language, width):
    """A long translation of "Elevation" in the title of its section (the chart's switch keeps
    its own, which does not wrap): the title whole, wrapped when it must be, and its lowest
    and highest point under it unless both fit on one line (at 640 px in English)."""
    from openexpress.gui import activity_overview, words

    long_title = "Elevation above the sea along the whole of the track"
    real = words.chart_series_name
    monkeypatch.setattr(words, "chart_series_name",
                        lambda kind: long_title if kind == "elevation" else real(kind))
    page = _open_long_hike(narrow_window, monkeypatch, language, width)
    (elevation,) = [w for w in descendants(page)
                    if isinstance(w, activity_overview.ElevationSection)]
    found = _beside_or_under(elevation, long_title)
    if width < 640:
        assert found == "under"


@pytest.mark.parametrize("language", LANGUAGES)
def test_the_page_device_status_opened_fits_the_narrowest_window(narrow_window, language):
    """The page with its newest crash and its details open, the kinds of file listed, Show All
    as the last row of the crashes and updates."""
    from gi.repository import Adw

    win = narrow_window(language)
    _resize(win, NARROWEST, 800)
    _fill(win, "status")
    win.navigation.set_animate_transitions(False)
    win.navigation.push(win.device_view)
    win.select_section("status")
    expanders = [w for w in descendants(win.sections["status"].stack)
                 if isinstance(w, Adw.ExpanderRow)]
    for row in expanders:
        row.set_expanded(True)
    _iterate(0.3)
    assert win.status_history.get_header_suffix() is None
    assert win.status_history_rows[-1].get_title() == _("Show All")
    _assert_fits(win.device_view, win)


def _lines_of(legend) -> list:
    """The lines of the legend of the storage, one kind each."""
    lines, child = [], legend.get_first_child()
    while child is not None:
        lines.append(child)
        child = child.get_next_sibling()
    return lines


@pytest.mark.parametrize("language", LANGUAGES)
def test_the_names_of_the_legend_wrap_only_in_a_narrow_window(narrow_window, language):
    """In a wide window no kind's name wraps (the longest ones: "Updates and Satellite Data",
    "Aktualizacje i dane satelitarne"), its lines all as tall; in the narrowest one a name may."""
    from gi.repository import Gtk

    from openexpress.gui.status_page import kind_names

    win = narrow_window(language)
    _resize(win, 1000, 800)
    _fill(win, "status")
    win.navigation.set_animate_transitions(False)
    win.navigation.push(win.device_view)
    win.select_section("status")
    _iterate(0.3)
    names = set(kind_names().values())
    legend = next(w for w in descendants(win.sections["status"].stack)
                  if w.has_css_class("oe-status-legend"))
    shown = [w for w in descendants(legend) if isinstance(w, Gtk.Label) and w.get_label() in names]
    assert shown and all(w.get_layout().get_line_count() == 1 for w in shown)
    heights = {line.get_height() for line in _lines_of(legend)}
    assert len(heights) == 1


def test_a_name_of_the_legend_that_wraps_makes_only_its_line_taller(narrow_window):
    """The narrowest window in Polish, the updates as large as a bike computer's: "Aktualizacje
    i dane satelitarne" wraps; its line alone is taller, the others keep the height of one,
    and no room is left under the last one (Free)."""
    from dataclasses import replace

    from gi.repository import Gtk

    from openexpress.gui.app import MainWindow
    from openexpress.gui.status_page import kind_names

    win = narrow_window("pl")
    _resize(win, NARROWEST, 800)
    _fill(win, "status")
    made = _status_facts()
    win.sections["status"].clear()
    MainWindow.show_status(win, replace(made, categories={**made.categories,
                                                          "updates": 682_800_000}))
    win.sections["status"].show("content")
    win.navigation.set_animate_transitions(False)
    win.navigation.push(win.device_view)
    win.select_section("status")
    _iterate(0.3)
    names = set(kind_names().values())
    legend = next(w for w in descendants(win.sections["status"].stack)
                  if w.has_css_class("oe-status-legend"))
    lines = _lines_of(legend)

    def name(line):
        return next(w for w in descendants(line)
                    if isinstance(w, Gtk.Label) and w.get_label() in names)

    wrapped = [line for line in lines if name(line).get_layout().get_line_count() > 1]
    assert [name(line).get_label() for line in wrapped] == ["Aktualizacje i\u00a0dane satelitarne"]
    one_line = {line.get_height() for line in lines if line not in wrapped}
    assert len(one_line) == 1 and wrapped[0].get_height() > max(one_line)
    _found, last = lines[-1].compute_bounds(legend)
    assert legend.get_height() - (last.get_y() + last.get_height()) < 1


@pytest.mark.parametrize("language", [*LANGUAGES, "de"])
def test_the_copy_buttons_leave_their_subtitles_room(narrow_window, language):
    """In the narrowest window the buttons of Crash Logs and Memory Dumps say only "Copy" (their
    full names for screen readers and in their tooltips): their subtitles keep the room of a
    few words a line, not one or two."""
    from gi.repository import Adw, Gtk

    from openexpress.gui.window_tasks import row_label

    win = narrow_window(language)
    _resize(win, NARROWEST, 800)
    _fill(win, "status")
    win.navigation.set_animate_transitions(False)
    win.navigation.push(win.device_view)
    win.select_section("status")
    _iterate(0.3)
    rows = [w for w in descendants(win.sections["status"].stack)
            if isinstance(w, Adw.ActionRow) and w.get_title() in (_("Crash Logs"),
                                                                  _("Memory Dumps"))]
    assert len(rows) == 2
    for row in rows:
        assert row_label(row, "subtitle").get_width() >= 160, (row.get_title(),
                                                      row_label(row, "subtitle").get_width())
        (button,) = [w for w in descendants(row) if isinstance(w, Gtk.Button)]
        assert button.get_tooltip_text() and button.get_tooltip_text() != button.get_label()


@pytest.mark.parametrize("why", ["logged-out", "failed"])
@pytest.mark.parametrize("language", LANGUAGES)
def test_the_sentence_about_the_account_fits_the_narrowest_window(narrow_window, language,
                                                                  why):
    """The sentence under the tiles wraps."""
    from openexpress.gui.start_window import show_account_note

    win = narrow_window(language)
    win.start.show(_tiles(), False)
    win._account_why = why
    show_account_note(win, _tiles())
    _iterate(0.05)
    assert win.start.account_note.get_visible()
    _assert_fits(win.start.page, win)


@pytest.mark.parametrize("view", ["grid", "list"])
@pytest.mark.parametrize("language", LANGUAGES)
def test_the_start_page_in_the_view_chosen_fits_the_narrowest_window(narrow_window, language,
                                                                     view):
    """Nine connected (a list when automatic), three remembered, three on the account,
    all in the view chosen: the page fits the narrowest window."""
    win = narrow_window(language)
    win.start.view = view
    win.start.show(_tiles() * 3, False)
    _iterate(0.05)
    kinds = {type(item).__name__ for item in win.start.tiles()}
    assert kinds == ({"DeviceRow"} if view == "list" else {"FlowBoxChild"})
    _assert_fits(win.start.page, win)


@pytest.mark.parametrize("language", LANGUAGES)
def test_the_menu_of_the_start_page_fits_the_narrowest_window(narrow_window, language):
    """Open, with the row of the view's buttons on top: no wider than the window, the three
    buttons side by side."""
    from gi.repository import Gtk

    win = narrow_window(language)
    _resize(win, NARROWEST, 800)
    button = next(w for w in descendants(win.start.header) if isinstance(w, Gtk.MenuButton))
    popover = button.get_popover()
    button.popup()
    _iterate(0.1)
    try:
        assert popover.measure(Gtk.Orientation.HORIZONTAL, -1)[1] <= NARROWEST
        buttons = [w for w in descendants(popover) if isinstance(w, Gtk.ToggleButton)]
        assert len(buttons) == 3
        assert len({b.compute_bounds(popover)[1].get_y() for b in buttons}) == 1
    finally:
        button.popdown()
        _iterate(0.05)


@pytest.mark.parametrize("language", LANGUAGES)
def test_the_start_page_fits_the_narrowest_window(narrow_window, language):
    win = narrow_window(language)
    win.start.show(_tiles(), False)
    _iterate(0.05)
    _assert_fits(win.start.page, win)


def _texts(widget):
    """The texts of all labels under `widget` (the rows of an expander too, folded or not)."""
    from gi.repository import Gtk

    if isinstance(widget, Gtk.Label) and widget.get_text():
        yield widget.get_text()
    child = widget.get_first_child()
    while child is not None:
        yield from _texts(child)
        child = child.get_next_sibling()


SIZE_WITH_A_SPACE = re.compile(r"\d (B|kB|MB|GB)\b")


def _breaks_badly(texts) -> list[str]:
    """The texts that may break where they should not: a size between its number and its
    unit, a separator "·" before it (a plain space before the separator)."""
    return [t for t in texts if SIZE_WITH_A_SPACE.search(t) or " ·" in t]


@pytest.mark.parametrize("language", [*LANGUAGES, "de"])
def test_the_view_of_a_remembered_device_fits_the_narrowest_window(narrow_window, language):
    """The whole view: its title bar (Sync as an icon, as on the device view: its words would
    make it 375 px wide in Polish, 398 px in German) and its content, with the button "Forget
    Device" at the bottom."""
    from openexpress import known_devices

    known = known_devices.remember(UNIT, "Edge 1050", "006-B4440-00", "33.13", "mtp", now=1.0)
    win = narrow_window(language)
    fill_remembered(win, known)
    win.navigation.set_animate_transitions(False)
    win.navigation.push(win.remembered.page)
    _iterate(0.05)
    assert win.remembered.forget_group.get_visible()
    _assert_fits(win.remembered.page.get_child(), win)


@pytest.mark.parametrize("language", LANGUAGES)
@pytest.mark.parametrize("page", ["start", *DEVICE_PAGES])
def test_captions_break_only_where_they_should(narrow_window, language, page):
    """The window at 360 px: no "4,7 / GB", and no separator at the start of a line.
    A size keeps its number and unit together, and "·" stays with the part before it (a hard
    space before it, a plain one after)."""
    win = narrow_window(language)
    if page == "start":
        win.start.show(_tiles(), False)
        root = win.start.page
    else:
        key = _fill(win, page)
        win.navigation.set_animate_transitions(False)
        win.navigation.push(win.device_view)
        win.select_section(key)
        root = win.device_view
    texts = list(_texts(root))
    # The pages without a caption of several parts (the navigator's map, whose folder is not
    # read, says its type alone).
    assert any("\u00a0·" in t for t in texts) or page in (
        "maps-none", "music", "courses-empty", "device-off-account", "device-refused-drive",
        "status-navigator", "maps-navigator")
    assert _breaks_badly(texts) == []


@pytest.mark.parametrize("language", LANGUAGES)
def test_the_line_of_the_last_sync_keeps_its_separators_too(language, clock):
    """When the last sync was and its numbers, joined in the command line's words (service):
    in the window "·" stays with the part before it."""
    from openexpress.gui.words import last_sync_words

    with in_language(language):
        line = last_sync_words({"time": time.time() - 3 * 86400, "uploaded": 6,
                                    "downloaded": 7, "new_files": {"FIT_TYPE_4": 8}})
    assert line.count("\u00a0· ") == 2 and _breaks_badly([line]) == []


@pytest.mark.parametrize("language", LANGUAGES)
@pytest.mark.parametrize("page", [p for p in DEVICE_PAGES if p.startswith("updates")])
def test_with_an_older_libadwaita_the_updates_page_fits_too(narrow_window,
                                                            language, page, in_the_window):
    """Without Adw.WrapBox (libadwaita before 1.7) a FlowBox lets the beta line and the row of
    buttons go on to the next line."""

    in_the_window("WRAP_BOX", None)
    win = narrow_window(language)
    _fill(win, page)
    win.navigation.set_animate_transitions(False)
    win.navigation.push(win.device_view)
    win.select_section("updates")
    _iterate(0.05)
    _assert_fits(win.device_view, win)


@pytest.mark.parametrize("language", LANGUAGES)
def test_the_preferences_with_the_storage_group_fit_the_narrowest_window(narrow_window,
                                                                         monkeypatch, language):
    """The preferences of the real window, the parts of the cache counted with sizes of all
    kinds (gigabytes of maps, an empty part): no wider than the narrowest window."""
    from gi.repository import Adw

    from openexpress import cache

    sizes = {"maps": 6_657_384_448, "updates": 98_298_723, "pictures": 306_702, "temp": 0}
    files = {"maps": 128, "updates": 2, "pictures": 7, "temp": 0}
    monkeypatch.setattr(cache, "usage", lambda only=None: cache.CacheUsage(
        cache.paths.cache_dir(), dict(sizes), dict(files)))
    win = narrow_window(language)
    win.show_preferences()
    deadline = time.monotonic() + 5
    while win._storage.usage is None and time.monotonic() < deadline:
        _iterate(0.01)
    _iterate(0.05)
    dialog = win._preferences
    assert isinstance(dialog, Adw.PreferencesDialog)
    # The dialog itself measures nothing (it lays out a sheet): its page is what must fit.
    everything, _button = win._storage.everything
    (page,) = [w for w in descendants(dialog) if isinstance(w, Adw.PreferencesPage)
               and everything.is_ancestor(w)]
    texts = list(_texts(page))
    assert any(t.startswith(("6.7\u00a0GB", "6,7\u00a0GB")) for t in texts)
    assert _("Clear All") in texts
    _assert_fits(page, win)
    dialog.close()


def _tiles_with_chips():
    """Tiles with the longest pairs of chips: an update with a device off the account, with a
    drive, with activities to sync, with a device never synced (also of components alone), with
    the primary device and
    with a device synced; the primary device with a device synced; an update copied with a
    device never synced, and with a drive."""
    from openexpress.devicelist import Tile

    found = time.time()

    def tile(name, kind, on_account=True, primary=False, update=True, ready=False,
             components=False, **sync):
        return Tile(name, "006-B4440-00", "33.13", kind, True, on_account, primary, None,
                    "006-B4440-00", None, None, update_found=found if update else None,
                    update_ready=found if ready else None, update_components=components,
                    account_known=True, **sync)

    return [(tile("Edge 1050", "mtp", on_account=False), "Software 33.13"),
            (tile("Varia RTL515", "ums"), "Software 3.80"),
            (tile("Edge 1050", "mtp", to_sync=12, synced_at=found), "Software 33.13"),
            (tile("Edge 1050", "mtp", never_synced=True), "Software 33.13"),
            (tile("Edge 1050", "mtp", components=True, never_synced=True), "Software 33.13"),
            (tile("fēnix 8 - 47mm, Solar", "mtp", primary=True), "Software 23.39"),
            (tile("Edge 1050", "mtp", to_sync=0, synced_at=found), "Software 33.13"),
            (tile("fēnix 8 - 47mm, Solar", "mtp", primary=True, update=False, to_sync=0,
                  synced_at=found), "Software 23.39"),
            (tile("Edge 1050", "mtp", ready=True, never_synced=True), "Software 33.13"),
            (tile("Varia RTL515", "ums", ready=True), "Software 3.80")]


@pytest.mark.parametrize("language", LANGUAGES)
def test_the_longest_chips_fit_the_narrowest_window_whole(narrow_window, language):
    """Two chips on a tile, the longest pairs in either language: the page fits the
    narrowest window, and in it no chip is cut short (they may go on two lines)."""
    from gi.repository import Gtk

    win = narrow_window(language)
    _resize(win, NARROWEST, 800)
    win.start.show(_tiles_with_chips(), False)
    _iterate(0.3)
    assert win.start.page.get_width() <= NARROWEST
    _assert_fits(win.start.page, win)
    chips = []
    stack = [win.start.page]
    while stack:
        widget = stack.pop()
        if isinstance(widget, Gtk.Label) and widget.has_css_class("oe-chip"):
            chips.append(widget)
        child = widget.get_first_child()
        while child is not None:
            stack.append(child)
            child = child.get_next_sibling()
    assert len(chips) == 20
    assert [c.get_label() for c in chips if c.get_layout().is_ellipsized()] == []


@pytest.mark.parametrize("wrap_box", [True, False])
@pytest.mark.parametrize("language", LANGUAGES)
def test_a_list_with_the_longest_chips_fits_the_narrowest_window(narrow_window, monkeypatch,
                                                                 language, wrap_box):
    """Ten devices connected (a list) with the longest pairs of chips: the page fits the
    narrowest window and every chip stays inside its row; with Adw.WrapBox (libadwaita 1.7)
    no chip is cut short, before it they may get shorter."""
    from openexpress.gui import start

    if not wrap_box:
        monkeypatch.setattr(start, "Adw", _WithoutWrapBox())
    win = narrow_window(language)
    _resize(win, NARROWEST, 800)
    win.start.show(_tiles_with_chips(), False)
    _iterate(0.3)
    rows = win.start.tiles()
    connected_section = start_section(win.start, "connected")
    assert len(rows) == 10 and all(row.get_parent() is connected_section.list for row in rows)
    assert win.start.page.get_width() <= NARROWEST
    _assert_fits(win.start.page, win)
    chips = [(row, chip) for row in rows for chip in _chip_labels(row)]
    assert len(chips) == 20
    for row, chip in chips:
        ok, bounds = chip.compute_bounds(row)
        assert ok and bounds.get_x() >= 0 and bounds.get_y() >= 0
        assert bounds.get_x() + bounds.get_width() <= row.get_width() + 0.5
        assert bounds.get_y() + bounds.get_height() <= row.get_height() + 0.5
    if wrap_box:
        assert [c.get_label() for _r, c in chips if c.get_layout().is_ellipsized()] == []


# The longest pair of chips in either language: 271 px on one line in one measurement,
# 309 px in GNOME's font; more than a tile has at 700 and 1000 px. Its update is one copied
# ("Unplug to install"), not one found.
LONGEST_PAIR = ("Odłącz, aby zainstalować", "Nie zsynchronizowano")


def _tiles_per_line(page) -> int:
    from gi.repository import Graphene

    tops = [round(tile.compute_point(page.page, Graphene.Point())[1].y)
            for tile in page.tiles()]
    return tops.count(tops[0])


def _chip_labels(widget) -> list:
    from gi.repository import Gtk

    found = []
    for child in descendants(widget):
        if isinstance(child, Gtk.Label) and child.has_css_class("oe-chip") and child.get_label():
            found.append(child)
    return found


class _WithoutWrapBox:
    """libadwaita before 1.7, for the start page: everything but Adw.WrapBox."""

    def __getattr__(self, name):
        from gi.repository import Adw

        if name == "WrapBox":
            raise AttributeError(name)
        return getattr(Adw, name)


@pytest.mark.parametrize("wrap_box", [True, False])
@pytest.mark.parametrize("width", [700, 1000])
def test_chips_never_change_how_many_tiles_share_a_line(narrow_window, monkeypatch, width,
                                                        wrap_box):
    """A tile asks for no more width than its chips need at least: with the longest pair (an
    update copied, a device never synced) as many tiles share a line as without chips, and
    the chips go on two lines, whole (libadwaita 1.7: Adw.WrapBox; before it, on one line,
    shorter)."""
    from openexpress.devicelist import Tile
    from openexpress.gui import start

    if not wrap_box:
        monkeypatch.setattr(start, "Adw", _WithoutWrapBox())
    win = narrow_window("pl")
    _resize(win, width, 800)
    per_line, widths = [], []
    for chips in ({}, {"update_ready": time.time(), "never_synced": True}):
        entries = [(Tile(name, "006-B4532-00", "23.39", "mtp", True, True, False, None,
                         "006-B4532-00", None, None, account_known=True, **chips),
                    "Wersja oprogramowania 23.39")
                   for name in ("fēnix 8 - 47mm, Solar", "Edge 1050", "Venu 2")]
        win.start.show(entries, False)
        _iterate(0.5)
        per_line.append(_tiles_per_line(win.start))
        widths.append(win.start.tiles()[0].get_width())
    chips = _chip_labels(win.start.tiles()[0])
    assert [c.get_label() for c in chips] == list(LONGEST_PAIR)
    room = widths[0] - 24  # a tile without chips, but its margins
    one_line = sum(c.measure(start.Gtk.Orientation.HORIZONTAL, -1)[1] for c in chips) + 6
    assert one_line > room  # the pair does not fit on one line of the tile
    # Asking for the pair's whole width, two tiles would share a line of 1000 px, one of 700 px.
    assert per_line[1] == per_line[0] and per_line[0] == (2 if width == 700 else 3)
    if wrap_box:
        assert [c.get_label() for c in chips if c.get_layout().is_ellipsized()] == []


def _bar_of(narrow_window, language, width):
    """The bar at the bottom of a device's view of a window `width` px wide, its task running."""
    win = narrow_window(language, width=width)
    _fill(win, "device")
    win.navigation.set_animate_transitions(False)
    win.navigation.push(win.device_view)
    if win.split.get_collapsed():
        win.split.set_show_content(True)
    win.set_busy(True, "", device=True)
    _iterate(0.4)
    return win


@pytest.mark.parametrize("width", [NARROWEST, 1400])
@pytest.mark.parametrize("language", LANGUAGES)
def test_the_bar_takes_the_whole_width_of_the_content(narrow_window, language, width):
    """The bar at the bottom begins at the left edge of the content and its progress goes to the
    right edge, or to Stop Waiting there, whatever the page above it shows."""
    import threading

    from openexpress.gui.window_tasks import PAGE_SIDE
    from openexpress.progress import Step, TimedWait

    win = _bar_of(narrow_window, language, width)
    win.session.stop_waiting = threading.Event()
    win.select_section("activities")

    def edges(widget):
        box = widget.compute_bounds(win.pages)[1]
        return round(box.get_x()), round(box.get_x() + box.get_width())

    left, right = PAGE_SIDE, win.pages.get_width() - PAGE_SIDE
    for state in ("loading", "waiting", "content", "info", "error"):
        win.sections["activities"].show(state)
        win.set_busy(True, _("Reading Activities…"), device=True)
        _iterate(0.1)
        assert edges(win.busy_spinner)[0] == left, state
        win._show_progress(Step(_("Reading Activities…"), 3, 8))
        _iterate(0.1)
        assert edges(win.progress_label)[0] == left, state
        assert edges(win.progress_bar) == (left, right), state
        win._show_progress(TimedWait("made up", done=0.3))
        _iterate(0.1)
        assert edges(win.progress_bar)[0] == left, state
        assert edges(win.stop_wait_button)[1] == right, state
    win.set_busy(False)


@pytest.mark.parametrize("width", [NARROWEST, 1400])
@pytest.mark.parametrize("language", LANGUAGES)
def test_the_caption_of_a_page_waiting_for_another_operation_fits(narrow_window, language, width):
    """A page waiting for the task on the bar says so under its name, whole."""
    from gi.repository import Gtk

    win = _bar_of(narrow_window, language, width)
    win.select_section("activities")
    sec = win.sections["activities"]
    sec.show("waiting")
    _iterate(0.2)
    page = win.pages.get_visible_child()
    said = [w.get_text() for w in descendants(page) if isinstance(w, Gtk.Label) and w.get_mapped()]
    assert said == [sec.title, _("Waiting for another operation to finish.")]
    _assert_drawn_whole(page, win, width)
    sec.show("content")
    win.set_busy(False)


def _amounts(total: int) -> list[int]:
    """Amounts of a step up to `total` bytes, from none to all of it: at every unit's edges and
    evenly between."""
    edges = [x * unit for unit in (1_000, 1_000_000, 1_000_000_000)
             for x in (1, 9, 10, 99, 100, 999) if x * unit < total]
    return sorted({0, total, *edges, *(round(total * k / 60) for k in range(61))})


@pytest.mark.parametrize("language, width, head, total, amounts", [
    ("es", NARROWEST, "extended", 999_900_000, (399_500_000, 400_000_000)),
    ("pl", 400, "region", 1_500_000_000, (1_000_000_000, 1_100_000_000)),
])
def test_the_bar_is_as_tall_whatever_the_numbers_of_its_step(narrow_window, language, width, head,
                                                             total, amounts):
    """Two amounts between which the words of the step took one line more, or less: the bar of the
    window is as tall for both, as it is drawn."""
    from openexpress.progress import Step, checking_text, downloading_text

    win = _bar_of(narrow_window, language, width)
    words = {"extended": checking_text("Audio Prompt Bundle, Extended Voices"),
             "region": downloading_text("TopoActive Central Europe")}[head]
    heights = []
    for amount in amounts:
        step = Step(words, amount, total, in_bytes=True)
        win._show_progress(step)
        _iterate(0.4)
        heights.append(win.action_bar.get_height())
        assert win.progress_label.get_text() == str(step)
        assert _cut(win.progress_label, win, width) is None
    assert len(set(heights)) == 1, heights


@pytest.mark.parametrize("width", [NARROWEST, 400, 480, 1000])
@pytest.mark.parametrize("language", LANGUAGES)
def test_the_words_of_a_step_keep_their_room_and_their_lines(narrow_window, language, width):
    """For every amount of a step the room for its words is as tall as for any other, and the
    words take the lines they take without it: in the largest of units too, at the width the
    words have in the window."""
    from gi.repository import Gtk, Pango

    from openexpress import updates
    from openexpress.gui import window_tasks
    from openexpress.progress import Step, checking_text, copying_text, downloading_text

    win = _bar_of(narrow_window, language, width)
    label, room = win.progress_label, win.progress_room
    win._show_progress(Step("made up", 1, 2))
    _iterate(0.4)
    at = room.get_width()
    plain = Gtk.Label(xalign=0, wrap=True, wrap_mode=Pango.WrapMode.WORD_CHAR)
    heads = [copying_text("Audio Prompt Bundle, Extended Voices"),
             checking_text("Made-up Audio Prompt Bundle, extended voices"),
             downloading_text("TopoActive Central Europe"), updates.checking_file_text()]
    for head in heads:
        for total in (12_300_000, 61_800_000, 147_000_000, 999_900_000, 1_500_000_000):
            heights = set()
            for amount in _amounts(total):
                step = Step(head, amount, total, in_bytes=True)
                window_tasks.show_label(win, step)
                heights.add(room.measure(Gtk.Orientation.VERTICAL, at)[1])
                plain.set_text(str(step))
                alone = plain.measure(Gtk.Orientation.VERTICAL, at)[1]
                ours = label.measure(Gtk.Orientation.VERTICAL, at)[1]
                assert ours == alone, (str(step), alone, ours)  # no line more than today
            assert len(heights) == 1, (head, total, sorted(heights))
    for step in (Step("Made-up files", 3, 8), Step("Made-up files", 250, 250)):
        window_tasks.show_label(win, step)
        assert room.measure(Gtk.Orientation.VERTICAL, at)[1] >= label.measure(
            Gtk.Orientation.VERTICAL, at)[1]


@pytest.mark.parametrize("language", LANGUAGES)
def test_the_caption_of_the_progress_wraps_in_the_narrowest_window(narrow_window, language):
    """The words of a task's progress on the bar at the bottom: in every language, whole, in the
    narrowest window, on as many lines as they take, the window no wider; the numbers of a file
    of any size, a component's long name and a file's long name among them."""
    from openexpress import hidden_folders, updates
    from openexpress.progress import Step, Waiting, checking_text, copying_text

    win = narrow_window(language, width=NARROWEST)
    _resize(win, NARROWEST, 800)
    _fill(win, "device")
    win.navigation.set_animate_transitions(False)
    win.navigation.push(win.device_view)
    win.split.set_show_content(True)
    win.set_busy(True, _("Sync"), device=True)
    long_name = "Made-up Audio Prompt Bundle, extended voices"
    file_name = "Trojmiejski_Park_Krajobrazowy_zachodnia_czesc_bez_spacji.GPX"
    mb = 1_000_000
    texts = [Step(updates.checking_file_text(), 154_300_000, 154_300_000, in_bytes=True),
             Step(hidden_folders.keeping_step_text(long_name), 70 * mb, 147 * mb, in_bytes=True),
             Step(copying_text(long_name), 90 * mb, 154 * mb, in_bytes=True),
             Step(checking_text(long_name), 40 * mb, 154 * mb, in_bytes=True),
             Step(copying_text(file_name), 40 * mb, 154 * mb, in_bytes=True),
             Waiting(_("Checking for Updates…")),
             _("Checking for Updates…") + " " + _("This can take a few minutes.")]
    lines = []
    for text in texts:
        win._show_progress(text)
        _iterate(0.2)
        label = win.progress_label
        assert label.get_text() == str(text)
        assert _cut(label, win, NARROWEST) is None, _cut(label, win, NARROWEST)
        assert 0 < win.get_width() <= NARROWEST
        _assert_fits(win.device_view, win)
        lines.append(label.get_layout().get_line_count())
    assert max(lines) >= 2  # some of the captions are longer than a line
    win.set_busy(False)


@pytest.mark.parametrize("language", LANGUAGES)
def test_the_wait_for_trueup_is_whole_in_the_narrowest_window(narrow_window, language):
    """The words of TrueUp's wait on the bar at the bottom, beside Stop Waiting, at the
    narrowest width: never cut short, also for the longest wait (4 min 59 s); why it waits
    is in the tooltip."""
    import threading

    from openexpress import trueup

    win = narrow_window(language)
    _resize(win, NARROWEST, 800)
    _fill(win, "device")
    # The device's view above the start page, folded: its page, not the side panel.
    win.navigation.set_animate_transitions(False)
    win.navigation.push(win.device_view)
    win.split.set_show_content(True)
    win.session.stop_waiting = threading.Event()
    win.set_busy(True, "Sync", device=True)
    seen = []
    trueup._wait(299, seen.append, Waits(), trueup.TrueUpResult())
    wait = seen[0]
    win._show_progress(wait)
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline and (win.get_width() > NARROWEST
                                           or not win.stop_wait_button.get_width()):
        _iterate(0.01)
    _iterate(0.1)
    assert 0 < win.get_width() <= NARROWEST  # its frame aside, no wider than the narrowest
    label = win.progress_label
    assert win.stop_wait_button.get_visible() and label.get_text() == wait.short
    assert "4 min 59 s" in label.get_text()
    assert label.get_width() > 0 and not label.get_layout().is_ellipsized(), label.get_text()
    assert label.get_tooltip_text() == wait.about


@pytest.mark.parametrize("language", LANGUAGES)
def test_old_map_files_and_a_map_not_in_the_answer_fit_the_narrowest_window(narrow_window,
                                                                            language):
    from openexpress import maps
    from openexpress.gui.app import MainWindow

    win = narrow_window(language, width=NARROWEST)
    _fill(win, "maps")
    title = "Made-up Trails of the Whole World 2026.20"
    MainWindow.show_maps(
        win, *_maps(), space=(10_748_362_752, 31_058_427_904),
        unlisted=[maps.UnlistedMap(title, "Garmin/D9007017A.img", 219_920_936)],
        old_files=[maps.OldFile("Garmin/D9005011A.img", 1_290_174_464),
                   maps.OldFile("Garmin/D9006019A.img", 2_117_566_464)])
    win.navigation.set_animate_transitions(False)
    win.navigation.push(win.device_view)
    win.select_section("maps")
    _iterate(0.3)
    rows = {row.get_title() for g in win.sections["maps"].groups for row in descendants(g)
            if hasattr(row, "get_subtitle")}
    assert title in rows and len(rows) > 3
    _assert_fits(win.device_view, win)


@pytest.mark.parametrize("language", LANGUAGES)
def test_the_try_of_an_activation_is_whole_in_the_narrowest_window(narrow_window, language):
    """The number of the try is at the end of the words, which the bar would cut first."""
    from openexpress import maps
    from openexpress.connect import ApiError

    def refused(_identifier):
        raise ApiError("made up")

    win = narrow_window(language)
    _resize(win, NARROWEST, 800)
    _fill(win, "device")
    win.navigation.set_animate_transitions(False)
    win.navigation.push(win.device_view)
    win.split.set_show_content(True)
    win.set_busy(True, "Maps", device=True)
    said = []
    (m,) = maps.parse_maps({"maps": [{"displayname": "Made-up", "installoptions": [{}]}]})
    with pytest.raises(maps.ActivationFailed):
        maps._activated(m, refused, said.append, lambda _s: None)
    assert len(said) == 3
    win._show_progress(said[-1])
    label = win.progress_label
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline and (win.get_width() > NARROWEST or not label.get_width()):
        _iterate(0.01)
    _iterate(0.1)
    assert 0 < win.get_width() <= NARROWEST
    assert label.get_text() == said[-1] and label.get_text().count("4") == 2
    assert label.get_width() > 0 and not label.get_layout().is_ellipsized(), label.get_text()


@pytest.mark.parametrize("language", LANGUAGES)
def test_the_banner_of_devices_that_stopped_responding_fits_the_narrowest_window(narrow_window,
                                                                                language):
    """Two devices named, the longest words: the banner on the start page and on the device
    view wraps, the pages no wider than the window."""
    from openexpress.device.gio_storage import GarminUsb
    from openexpress.gui import stalled

    win = narrow_window(language)
    win._stalled = [stalled.Stalled(GarminUsb("51b4", 3, 14), "fēnix 8 Pro – 47 mm, AMOLED"),
                    stalled.Stalled(GarminUsb("4e86", 3, 20), "Edge 1050")]
    stalled.show(win)
    _iterate(0.05)
    assert win.start.banner.get_revealed()
    _assert_fits(win.start.page, win)
    _fill(win, "device")
    win.navigation.set_animate_transitions(False)
    win.navigation.push(win.device_view)
    _iterate(0.05)
    assert win.banner.get_revealed() and "Edge 1050" in win.banner.get_title()
    _assert_fits(win.device_view, win)


@pytest.mark.needs_display
@pytest.mark.parametrize("language", LANGUAGES)
def test_the_notice_of_a_device_not_supported_fits_the_narrowest_window(narrow_window,
                                                                       monkeypatch, tmp_path,
                                                                       language):
    """On top of the start page and on a page of the device view (no device open), folded."""
    from fakes import garmin_on_usb

    from openexpress.device import gio_storage
    from openexpress.gui.app import MainWindow

    monkeypatch.setattr(gio_storage, "SYSFS_USB", tmp_path / "usb")
    garmin_on_usb(tmp_path / "usb", "1-4", "0b89", ("03",), product="Garmin USB inReach")
    from openexpress.gui.detection import notice_icon, start_notice

    win = narrow_window(language)
    words = MainWindow._usb_notice(gio_storage.UNSUPPORTED, 0)
    assert words[1].startswith("openExpress")
    icon = notice_icon(gio_storage.UNSUPPORTED)
    win.start.set_empty(*start_notice(gio_storage.UNSUPPORTED, words), icon=icon)
    win.start.show(_tiles(), True)
    for section in win.sections.values():
        section.set_empty(*words, icon=icon)
    _iterate(0.05)
    _assert_fits(win.start.page, win)
    win.navigation.set_animate_transitions(False)
    win.navigation.push(win.device_view)
    _iterate(0.05)
    _assert_fits(win.device_view, win)


@pytest.mark.needs_display
@pytest.mark.parametrize("language", LANGUAGES)
def test_the_report_dialog_fits_the_narrowest_window(narrow_window, device_root, language):
    """Its preview of the report as wide as the window leaves a dialog's content (at most
    420 px): the dialog is no wider than the narrowest window."""
    from openexpress.device.storage import LocalStorage
    from openexpress.device.xmldevice import parse
    from openexpress.gui.window_tasks import DIALOG_MARGINS

    storage = LocalStorage(device_root)
    win = narrow_window(language)
    _resize(win, NARROWEST, 800)
    win.session = device_session(device=parse(storage.read("GARMIN/GarminDevice.xml")),
                                 storage=storage, logged_in=False, space=(None, None))
    _iterate(0.3)
    win.show_report()
    _iterate(0.3)
    dialog = win.get_visible_dialog()
    assert _min_width(dialog.get_extra_child()) <= NARROWEST - DIALOG_MARGINS
    dialog.force_close()


# --- the page from the records -----------------------------------------------------------------


pytestmark = [pytest.mark.needs_display,
              pytest.mark.filterwarnings("ignore:'asyncio.*:DeprecationWarning")]


@pytest.mark.parametrize("language", LANGUAGES)
def test_the_page_from_the_records_fits_the_narrowest_window(narrow_window, language, clock):
    from openexpress import status
    from openexpress.crashes import Crash
    from openexpress.gui import status_page

    win = narrow_window(language)
    _resize(win, NARROWEST, 800)
    now = clock.current
    crashes = [Crash(now - timedelta(days=2), software="21.18", error="0x003",
                     program_counter="0x10000abc", screen="2301", sources={"device log"})]
    facts = status.Facts(
        free=12_400_000_000, capacity=31_100_000_000,
        categories={"maps": 17_200_000_000, "music": 410_000_000, "logs": 61_000_000,
                    "updates": 9_100_000, "courses": 305_000, "system": 930_000_000},
        counted_at=now - timedelta(days=3), crashes=crashes, errors_known=True, dumps=None,
        events=status.events(crashes, [], None), hidden_logs=False,
        copies=(12, 3_100_000, now - timedelta(hours=3)), connected=False,
        dumps_at_last=(6, 54_000_000), recounted=True)
    win.kept_status = status_page.KeptStatus(3000000001, facts)
    win.navigation.set_animate_transitions(False)
    status_page.show_kept_status(win)
    _iterate(0.3)
    width = _min_width(win.kept_status.page)
    assert width <= NARROWEST, width


# --- a device whose data Garmin Connect does not take: no sync in the window ------------------


@pytest.mark.parametrize("gate", ["mtp", "drive"])
@pytest.mark.parametrize("width", [NARROWEST, 1000], ids=["360", "wide"])
def test_behind_the_gate_there_is_no_sync_button_at_any_width(narrow_window, width, gate):
    """Neither the button nor its icon of the narrow window, also across the breakpoint, which
    switches the two; a device over MTP, and a drive that is not synced too."""
    from openexpress import service

    win = narrow_window("en")
    _resize(win, width, 800)
    key = _fill(win, "device")
    if gate == "mtp":
        win.session.sync_refusal = service.CONNECT_DISABLED
    else:
        win.session.mass_storage = True
        win.session.drive_refusal = (service.NO_UPLOAD_TYPES, "")
    win.navigation.set_animate_transitions(False)
    win.navigation.push(win.device_view)
    win.select_section(key)
    win._update_actions()
    _iterate(0.3)
    assert not win.sync_buttons.get_visible()
    assert not win.lookup_action("sync").get_enabled()
    _resize(win, 1000 if width == NARROWEST else NARROWEST, 800)
    _iterate(0.5)
    assert not win.sync_buttons.get_visible()
    # Another device in the window: the button again.
    win.session.sync_refusal = win.session.drive_refusal = None
    win.session.mass_storage = False
    win._update_actions()
    assert win.sync_buttons.get_visible()


@pytest.mark.parametrize("consumer", [True, False])
def test_behind_the_gate_no_sign_in_banner_the_setup_one_stays(narrow_window, consumer):
    from openexpress import service

    win = narrow_window("en")
    _fill(win, "device")
    win.session.logged_in = False
    win.session.client.consumer = object() if consumer else None
    win.session.sync_refusal = service.CONNECT_DISABLED
    win._update_banner()
    if consumer:
        assert not win.banner.get_revealed()
    else:
        assert win.banner.get_revealed() and win.banner.get_title().startswith("One-time setup")


def test_an_answer_that_comes_later_changes_the_page_once_and_keeps_the_page_shown(
        narrow_window):
    from openexpress import service

    win = narrow_window("en")
    _resize(win, 1000, 800)
    _fill(win, "device")
    s = win.session
    s.logged_in = False
    s.device.files = [types.SimpleNamespace(readable=True)]  # it declares activities
    s.client.unit_info = lambda unit, part: {"connectsupport": "Disabled"}
    win.show_overview()  # the device page, as built when the device is opened
    win.navigation.set_animate_transitions(False)
    win.navigation.push(win.device_view)
    win.select_section("maps")
    win._update_banner()
    win._update_actions()
    assert win.sync_buttons.get_visible() and win.banner.get_revealed()  # Sign In
    service.unit_info(s)  # the window's own request (the picture, the maps)
    _iterate(0.3)
    assert s.sync_refusal == service.CONNECT_DISABLED
    assert not win.sync_buttons.get_visible() and not win.banner.get_revealed()
    assert win.pages.get_visible_child_name() == "maps"
    titles = [g.get_title() for g in win.sections["watch"].groups]
    assert "Sync With Garmin Connect" in titles
# --- a car navigator that hides its .System from MTP --------------------------------------------

# A folder: a picture of each page of the made-up navigator goes there.
NAVIGATOR_SHOTS = os.environ.get("OPENEXPRESS_NAVIGATOR_SHOTS")


def _navigator_words(page: str) -> str:
    """What a page of the navigator says, in the window's language."""
    return {
        "updates-navigator": lambda: pgettext(
            "updates page", "openExpress cannot see the folder {folder}, where this device keeps "
            "its software, so it installs nothing there. Some devices, such as car navigators, "
            "hide it from the file manager.").format(folder=".System"),
        "maps-navigator": lambda: _("Cannot be read: openExpress cannot see the folder of its "
                                    "files on this device"),
        # Its folder read: installed there as on a watch.
        "updates-read-navigator": lambda: ngettext(
            "{count} update available", "{count} updates available", 2).format(count=2),
        "maps-read-navigator": lambda: _maps_not_into(".System"),
        "status-navigator": lambda: human_size(DRIVE_MAP["Map"]),  # its maps
        # Software 9.00 installed: its software and its time zone map among the reinstalls.
        "updates-current-navigator": lambda: ngettext(
            "{count} component already on the device; useful for troubleshooting",
            "{count} components already on the device; useful for troubleshooting",
            29).format(count=29),
    }[page]()


def _maps_not_into(folder: str) -> str:
    return _("openExpress does not install maps into the folder {folder} yet").format(
        folder=folder)


@pytest.mark.parametrize("language", LANGUAGES)
@pytest.mark.parametrize("width", [NARROWEST, 1000], ids=["360", "wide"])
@pytest.mark.parametrize("page", ["updates-navigator", "maps-navigator", "updates-read-navigator",
                                  "maps-read-navigator", "status-navigator",
                                  "updates-current-navigator"])
def test_a_navigator_page_says_why_nothing_is_done(narrow_window, language, width, page):
    """Its Updates page has no Install for what goes to .System and says why; its Maps page
    shows the City Navigator without a button and says why; once .System is read through
    openExpress's own session, the Updates page offers Install for what goes there, the Maps
    page says what was read, and Device Status counts its maps; in the narrowest window and a
    wide one. With OPENEXPRESS_NAVIGATOR_SHOTS, a picture of each."""
    from pathlib import Path

    from gi.repository import Gtk

    win = narrow_window(language, width=width)
    key = _fill(win, page)
    win.navigation.set_animate_transitions(False)
    win.navigation.push(win.device_view)
    win.select_section(key)
    _iterate(0.3)
    page_widgets = list(descendants(win.sections[key].stack))  # read three times below
    texts = [w.get_label() for w in page_widgets if isinstance(w, Gtk.Label) and w.get_label()]
    texts += [w.get_subtitle() for w in page_widgets if hasattr(w, "get_subtitle")
              and isinstance(w, Gtk.Widget) and w.get_subtitle()]
    assert any(_navigator_words(page) in t for t in texts)
    buttons = {w.get_label() for w in page_widgets if isinstance(w, Gtk.Button)}
    installs = buttons & {_("Install"), _("Install All"), _("Update")}
    # Only into the folder read, and only updates: never a map there.
    assert bool(installs) == (page == "updates-read-navigator")
    if page.startswith("maps-"):
        # What else its Maps page says, as on the device: its own maps' folder, where nothing is
        # added, and what its maps take once .System is read.
        assert any(_maps_not_into("Map") in t for t in texts)
        adds = [w for w in page_widgets if isinstance(w, Gtk.Button)
                and w.get_label() == _("Add Map…")]
        assert adds and not any(b.get_sensitive() for b in adds)
        uses = _("Maps use {size}").format(size=human_size(sum(DRIVE_MAP.values())))
        assert any(uses == t for t in texts) == (page == "maps-read-navigator")
    _assert_drawn_whole(win.sections[key].stack, win, width)
    if NAVIGATOR_SHOTS:
        window_picture(win, Path(NAVIGATOR_SHOTS)
                       / f"{page}-{language}-{'360' if width == NARROWEST else 'wide'}.png")


@pytest.mark.parametrize("kind", ["a button", "an ellipsis"])
def test_a_label_without_room_is_named_with_its_pixels(narrow_window, kind):
    """What the measure of the navigator's pages says of a made-up label too long for its
    Updates page: which one, how many pixels it takes and how many it has."""
    from gi.repository import Gtk, Pango

    long = "Made-up words that are much longer than the page of a narrow window has room for"
    win = narrow_window("en", width=NARROWEST)
    key = _fill(win, "updates-read-navigator")
    win.navigation.set_animate_transitions(False)
    win.navigation.push(win.device_view)
    win.select_section(key)
    _iterate(0.3)
    page = win.sections[key].stack
    _assert_drawn_whole(page, win, NARROWEST)
    if kind == "a button":
        next(w for w in descendants(page) if isinstance(w, Gtk.Button)
             and w.get_label() == _("Install")).set_label(long)
    else:
        win.sections[key].groups[0].add(Gtk.Label(label=long, ellipsize=Pango.EllipsizeMode.END))
    _iterate(0.3)
    with pytest.raises((AssertionError, pytest.fail.Exception)) as raised:
        _assert_drawn_whole(page, win, NARROWEST)
    said = str(raised.value)
    takes, has = (int(n) for n in re.search(r"(?:takes|needs) (\d+) px and has (\d+) px",
                                            said).groups())
    assert takes > has and f"{takes - has} px too few" in said
    assert said.count("'") == 2 and repr(long) in said  # this label and no other


HIDDEN_INSIDE_SHOTS = os.environ.get("OPENEXPRESS_HIDDEN_INSIDE_SHOTS")


def _hidden_inside_why(count: int) -> str:
    """Why a group of updates cannot be installed, in the window's language."""
    return ngettext(
        "{count} of these cannot be installed: the device keeps it in a folder it hides from the "
        "file manager, and openExpress cannot open a direct USB connection to this device (the "
        "Flatpak version needs access to USB devices for it, see the README). The others install "
        "as usual.",
        "{count} of these cannot be installed: the device keeps them in folders it hides from the "
        "file manager, and openExpress cannot open a direct USB connection to this device (the "
        "Flatpak version needs access to USB devices for it, see the README). The others install "
        "as usual.", count).format(count=count)


@pytest.mark.parametrize("language", LANGUAGES)
@pytest.mark.parametrize("width", [NARROWEST, 900], ids=["360", "900"])
def test_updates_the_device_hides_say_why_once_with_buttons_off(narrow_window, language, width):
    """Rows of updates whose folders the device hides inside a folder that is seen: their group
    says why once, each row in short, its button there and off; Install All for the others. In
    the narrowest window and a wide one. With OPENEXPRESS_HIDDEN_INSIDE_SHOTS, a picture of the
    page and of the components to reinstall expanded."""
    from pathlib import Path

    from gi.repository import Adw, Gtk

    win = narrow_window(language, width=width)
    key = _fill(win, "updates-hidden-inside")
    win.navigation.set_animate_transitions(False)
    win.navigation.push(win.device_view)
    win.select_section(key)
    _iterate(0.3)
    widgets = list(descendants(win.sections[key].stack))
    groups = [w.get_description() for w in widgets
              if isinstance(w, Adw.PreferencesGroup) and w.get_description()]
    assert groups == [_hidden_inside_why(3), _hidden_inside_why(1)]
    hidden = {"Made-up Audio Prompt Bundle, extended voices", "Made-up Speech Model",
              "Made-up Keyboard Model", "Made-up Font"}
    updates = {u.title for u in _hidden_inside_updates() if not u.is_system}
    rows = {w.get_title(): w for w in widgets
            if isinstance(w, Adw.ActionRow) and w.get_title() in updates}
    assert set(rows) == updates
    for title, row in rows.items():
        buttons = [b for b in descendants(row) if isinstance(b, Gtk.Button)]
        said = row.get_subtitle().splitlines()[-1] == _(
            "Cannot be installed without a direct USB connection")
        assert (said, [b.get_sensitive() for b in buttons]) == (
            (True, [False]) if title in hidden else (False, [True])), title
    win.set_busy(True)  # a task's end turns on its buttons, never these
    win.set_busy(False)
    _iterate(0.3)
    assert [b.get_sensitive() for t in hidden for b in descendants(rows[t])
            if isinstance(b, Gtk.Button)] == [False] * len(hidden)
    buttons = {w.get_label() for w in widgets if isinstance(w, Gtk.Button) and w.get_mapped()}
    assert _("Install All") in buttons
    if width == NARROWEST:
        _assert_fits(win.sections[key].stack, win)
    if HIDDEN_INSIDE_SHOTS:
        window_picture(win, Path(HIDDEN_INSIDE_SHOTS) / f"wiersz-{language}-{width}.png")
        (expander,) = [w for w in widgets if isinstance(w, Adw.ExpanderRow)]
        expander.set_expanded(True)
        _iterate(0.3)
        for scrolled in [w for w in descendants(win.sections[key].stack)
                         if isinstance(w, Gtk.ScrolledWindow)]:
            bar = scrolled.get_vadjustment()
            bar.set_value(bar.get_upper() - bar.get_page_size())  # down to the components
        _iterate(0.3)
        window_picture(win, Path(HIDDEN_INSIDE_SHOTS) / f"komponenty-{language}-{width}.png")


@pytest.mark.parametrize("language", LANGUAGES)
@pytest.mark.parametrize("width", [NARROWEST, 900], ids=["360", "900"])
def test_done_says_what_was_not_installed_and_why(narrow_window, language, width):
    """The message after Install All: the device's software copied, a file the device refused
    as it was written not: Done, the steps, the one not installed and why; it fits the narrowest
    window. With OPENEXPRESS_HIDDEN_INSIDE_SHOTS, a picture."""
    from pathlib import Path

    from gi.repository import Adw, Gtk

    from openexpress import updates
    from openexpress.gui.updates_page import tell_update_done

    win = narrow_window(language, width=width)
    key = _fill(win, "updates-hidden-inside")
    win.navigation.set_animate_transitions(False)
    win.navigation.push(win.device_view)
    win.select_section(key)

    items = _hidden_inside_updates()
    # The device refused one file as it was written (the error's words, in the language of the
    # session): the software was written all the same.
    (sid,) = [u for u in items if u.title == "Map support file"]
    report = updates.InstallReport(written=[items[0]])
    report.failed.append((sid, _("Cannot create the folder {path}").format(
        path="Garmin/SID") + ": made-up refusal"))
    tell_update_done(win, types.SimpleNamespace(device=win.session.device), report)
    _iterate(0.5)
    dialog = win.get_visible_dialog()
    assert isinstance(dialog, Adw.AlertDialog)
    assert ngettext("{count} update was not installed:", "{count} updates were not installed:",
                    1).format(count=1) in dialog.get_body()
    if width == NARROWEST:
        assert dialog.measure(Gtk.Orientation.HORIZONTAL, -1)[0] <= NARROWEST
    if HIDDEN_INSIDE_SHOTS:
        window_picture(win, Path(HIDDEN_INSIDE_SHOTS) / f"gotowe-{language}-{width}.png")
    dialog.force_close()


@pytest.mark.parametrize("language", LANGUAGES)
@pytest.mark.parametrize("width", [NARROWEST, 900], ids=["360", "900"])
def test_updates_written_through_its_own_session_are_as_any_other_and_told(narrow_window,
                                                                          language, width):
    """Updates whose folders the device hides, written through openExpress's own session: no note
    in their group, their rows as any other with Install on; the steps of such an install, told
    in the window, fit the narrowest one. With OPENEXPRESS_HIDDEN_INSIDE_SHOTS, pictures of the
    page and of each step."""
    from pathlib import Path

    from gi.repository import Adw, Gtk

    from openexpress import hidden_folders
    from openexpress.progress import Step, checking_text, copying_text

    win = narrow_window(language, width=width)
    key = _fill(win, "updates-hidden-writable")
    win.navigation.set_animate_transitions(False)
    win.navigation.push(win.device_view)
    win.select_section(key)
    _iterate(0.3)
    widgets = list(descendants(win.sections[key].stack))
    assert not [w for w in widgets if isinstance(w, Adw.PreferencesGroup) and w.get_description()]
    rows = {w.get_title(): w for w in widgets if isinstance(w, Adw.ActionRow)}
    for title in ("Made-up Audio Prompt Bundle, extended voices", "Made-up Speech Model"):
        assert [b.get_sensitive() for b in descendants(rows[title])
                if isinstance(b, Gtk.Button)] == [True], title
    if HIDDEN_INSIDE_SHOTS:
        window_picture(win, Path(HIDDEN_INSIDE_SHOTS) / f"sesja-{language}-{width}.png")
    name, mb = "Made-up Audio Prompt Bundle, extended voices", 1_000_000
    steps = [hidden_folders.probe_step_text("GARMIN/Prompts"),
             Step(hidden_folders.keeping_step_text(name), 70 * mb, 147 * mb, in_bytes=True),
             Step(copying_text(name), 90 * mb, 154 * mb, in_bytes=True),
             Step(checking_text(name), 40 * mb, 154 * mb, in_bytes=True)]
    win.set_busy(True, _("Install"), device=True)
    for n, step in enumerate(steps, 1):
        win._show_progress(step)
        _iterate(0.2)
        # A long name wraps, as every step of the bar: all of it is seen, in the narrowest window.
        assert win.progress_label.get_text() == str(step)
        assert _cut(win.progress_label, win, width) is None, _cut(win.progress_label, win, width)
        if width == NARROWEST:
            assert 0 < win.get_width() <= NARROWEST
        if HIDDEN_INSIDE_SHOTS:
            window_picture(win, Path(HIDDEN_INSIDE_SHOTS) / f"krok{n}-{language}-{width}.png")
    win.set_busy(False)


def _busy_reading(win, monkeypatch, key):
    """The page `key` of the device view reading a device another program keeps busy: (its
    section, look()). Its own timer never looks: look() is a look of it a second after the last
    one, on the test's clock; the device always busy."""
    from openexpress.device import gio_storage
    from openexpress.gui import device_page

    now = [1000.0]
    monkeypatch.setattr(gio_storage, "_clock", lambda: now[0])
    monkeypatch.setattr(device_page, "device_busy", lambda win: True)
    monkeypatch.setattr(device_page, "BUSY_LOOK_MS", 10**8)
    page = _fill(win, key)
    win.navigation.set_animate_transitions(False)
    win.navigation.push(win.device_view)
    win.select_section(page)
    sec = win.sections[page]
    sec.show("loading")

    def look():
        now[0] += 1.0
        sec._busy_look()

    return sec, look


@pytest.mark.parametrize("language", LANGUAGES)
def test_the_words_of_a_busy_device_under_a_reading_fit_the_narrowest_window(narrow_window,
                                                                              monkeypatch, language):
    """The words under the title of a page that reads a busy device are whole in the narrowest
    window."""
    from openexpress.gui import words

    win = narrow_window(language, width=NARROWEST)
    sec, look = _busy_reading(win, monkeypatch, "activities")
    for _second in range(5):
        look()
    assert busy_words(sec) == words.device_busy_text()
    _iterate(0.2)
    _assert_fits(win.get_content(), win)
    assert 0 < win.get_width() <= NARROWEST
    sec.show("content")


def test_the_words_go_before_the_page_read_is_shown(narrow_window, monkeypatch):
    """The reading ends: the words under its title go first, then what it read is shown; never
    the page read with the words still there."""
    win = narrow_window("en", width=NARROWEST)
    sec, look = _busy_reading(win, monkeypatch, "activities")
    for _second in range(5):
        look()
    assert busy_words(sec)
    seen = []  # at the moment the page read is shown: the words still under the title
    sec.stack.connect("notify::visible-child-name",
                      lambda stack, _p: seen.append((stack.get_visible_child_name(),
                                                     busy_words(sec))))
    sec.show("content")
    assert seen == [("content", "")]


def test_the_log_says_when_a_reading_is_on_the_screen(narrow_window, monkeypatch, caplog):
    """A reading on the screen, another page chosen, the reading chosen again, then read: the log
    says each change once, by the page's key (the trials judge the words by these lines)."""
    import logging

    caplog.set_level(logging.INFO, logger="openexpress.gui.device_page")
    win = narrow_window("en", width=900)
    sec, look = _busy_reading(win, monkeypatch, "activities")
    look()
    win.select_section("watch")
    _iterate(0.2)
    win.select_section("activities")
    _iterate(0.2)
    look()
    sec.show("content")
    said = [r.getMessage() for r in caplog.records
            if r.getMessage().startswith("activities: a reading")]
    assert said == ["activities: a reading is shown", "activities: a reading is no longer shown",
                    "activities: a reading is shown", "activities: a reading is no longer shown"]


@pytest.mark.parametrize("scheme", ["dark", "light"])
@pytest.mark.parametrize("key", ["activities", "courses"])
def test_the_words_of_a_busy_device_are_a_dimmed_caption_under_the_title(
        narrow_window, monkeypatch, key, scheme):
    """The words under the title of a reading are a caption, as the window's other captions
    (dim-label, caption): smaller than the title and fainter than it as drawn, in the dark and
    the light theme, on a page with a small title and one with a large one."""
    from gi.repository import Adw, Gtk
    from test_chip_looks import _drawn, _ink, _lightness

    from openexpress.gui import words

    manager = Adw.StyleManager.get_default()
    before = manager.get_color_scheme()
    manager.set_color_scheme(Adw.ColorScheme.FORCE_DARK if scheme == "dark"
                             else Adw.ColorScheme.FORCE_LIGHT)
    try:
        win = narrow_window("en", width=NARROWEST)
        sec, look = _busy_reading(win, monkeypatch, key)
        for _second in range(5):
            look()
        _iterate(0.3)
        labels = [w for w in descendants(sec.loading)
                  if isinstance(w, Gtk.Label) and w.is_visible()]
        title = next(w for w in labels if w.get_label() == sec.loading.get_title())
        said = next(w for w in labels if w.get_label() == words.device_busy_text())
        assert {"dim-label", "caption"} <= set(said.get_css_classes()), said.get_css_classes()

        def size(label):
            return label.get_pango_context().get_font_description().get_size()

        assert size(said) < size(title)
        raw, stride = _drawn(win)
        ok, page = sec.loading.compute_bounds(win)
        assert ok
        ground = _lightness(raw, stride, int(page.get_x()) + 4, int(page.get_y()) + 4)
        assert _ink(raw, stride, title, win, ground) > 1.2 * _ink(raw, stride, said, win, ground)
        sec.show("content")
    finally:
        manager.set_color_scheme(before)


@pytest.mark.parametrize("language", LANGUAGES)
@pytest.mark.parametrize("width", [NARROWEST, 900], ids=["360", "900"])
def test_the_check_of_a_file_on_the_device_says_how_far_it_is(narrow_window, language, width):
    """While the Updates page reads a file on the device whole to compare it with the server's,
    the bar says so and how far it is, in the narrowest window too. With
    OPENEXPRESS_HIDDEN_INSIDE_SHOTS, a picture."""
    from pathlib import Path

    from openexpress import updates
    from openexpress.progress import Step

    win = narrow_window(language, width=width)
    key = _fill(win, "updates")
    win.navigation.set_animate_transitions(False)
    win.navigation.push(win.device_view)
    win.select_section(key)
    win.sections[key].show("loading")
    win.set_busy(True, _("Checking for Updates…"), device=True, in_page=True)
    for done, total in ((154_300_000, 154_300_000), (12_300_000, 61_800_000)):
        step = Step(updates.checking_file_text(), done, total, in_bytes=True)
        win._show_progress(step)
        _iterate(0.3)
        label = win.progress_label  # the numbers whole, the largest file too
        assert label.get_text() == str(step)
        assert _cut(label, win, width) is None, _cut(label, win, width)
    if width == NARROWEST:
        assert 0 < win.get_width() <= NARROWEST
    if HIDDEN_INSIDE_SHOTS:
        window_picture(win, Path(HIDDEN_INSIDE_SHOTS) / f"sprawdzanie-{language}-{width}.png")
    win.set_busy(False)


# What the row of a component Garmin offers older than the device's says, and whether it has
# Reinstall: (title, the words, a button). With OPENEXPRESS_REINSTALL_SHOTS=FOLDER, a picture of
# each page, the rows unfolded.
REINSTALL_SHOTS = os.environ.get("OPENEXPRESS_REINSTALL_SHOTS")
SAME_FILE = "On the device {on_device} · Garmin offers {offered}, the same file"
OLDER = "On the device {on_device} · Garmin offers {offered}, an older version"
NOT_COMPARED = OLDER + "; the file on the device could not be compared"
OLDER_ROWS = {
    "updates-older": [
        ("Emoji Font, Twemoji Extended 20px RGB565", SAME_FILE, ("2.10", "2.00"), True)],
    "updates-older-navigator": [
        ("Vehicle, 3D Arrow-Blue", OLDER, ("2.40", "2.20"), False),
        ("Vehicle, Compact-Blue", SAME_FILE, ("2.40", "2.20"), True),
        ("Vehicle, Monster Truck-Blue", NOT_COMPARED, ("2.40", "2.20"), False)],
}


@pytest.mark.parametrize("language", LANGUAGES)
@pytest.mark.parametrize("page", ["updates-older", "updates-older-navigator"])
def test_a_component_offered_older_than_the_devices_says_both_numbers(narrow_window, language,
                                                                      page):
    """An Edge 1050's Emoji Font (the same file as Garmin's older one) and a Drive's default
    vehicles: each row says the version on the device and the one Garmin offers, and whether it
    is the same file; Reinstall only for the same file; in the narrowest window."""
    from pathlib import Path

    from gi.repository import Adw, Gtk

    win = narrow_window(language, width=NARROWEST)
    _fill(win, page)
    win.navigation.set_animate_transitions(False)
    win.navigation.push(win.device_view)
    win.select_section("updates")
    for row in descendants(win.sections["updates"].stack):
        if isinstance(row, Adw.ExpanderRow):
            row.set_expanded(True)
    _iterate(0.3)
    rows = {r.get_title(): r for r in descendants(win.sections["updates"].stack)
            if isinstance(r, Adw.ActionRow) and not isinstance(r, Adw.ExpanderRow)}
    for title, words, (on_device, offered), button in OLDER_ROWS[page]:
        row = rows[title]
        said = _(words).format(on_device=on_device, offered=offered)
        assert row.get_subtitle().startswith(said.replace(" ·", "\u00a0·"))
        labels = {w.get_label() for w in descendants(row) if isinstance(w, Gtk.Button)}
        assert (_("Reinstall") in labels) == button
    _assert_fits(win.device_view, win)
    if REINSTALL_SHOTS:
        _resize(win, NARROWEST, 1400 if page == "updates-older" else 2900)
        _iterate(0.5)
        if page == "updates-older-navigator":  # its vehicles are at the end of the list
            scrolled = rows[OLDER_ROWS[page][0][0]]
            while not isinstance(scrolled, Gtk.ScrolledWindow):
                scrolled = scrolled.get_parent()
            adjustment = scrolled.get_vadjustment()
            adjustment.set_value(adjustment.get_upper() - adjustment.get_page_size())
            _iterate(0.5)
        window_picture(win, Path(REINSTALL_SHOTS) / f"{page}-{language}-360.png")


# After a car navigator's software and time zone map were copied into .System: the message "Done"
# says to keep it powered, and its Updates page, once it was plugged in again without installing
# them, what it needs; in the narrowest window. With OPENEXPRESS_NAVIGATOR_SHOTS, a picture of
# each.
NAVIGATOR_AFTER_COPY = {
    "done": "Keep the device powered until it has installed its software: connect it to its car "
            "cable or a USB charger, or make sure its battery is well charged.",
    "untaken": "Unplug the device from the computer, connect it to its car cable or a USB charger, "
               "turn it on and wait until it has installed the update. If the update is still "
               "listed when you plug the device in again, a device report helps find out why.",
}


@pytest.mark.parametrize("language", LANGUAGES)
@pytest.mark.parametrize("shown", ["done", "untaken"])
def test_after_a_navigator_copy_the_window_says_what_it_needs(narrow_window, language, shown):
    from pathlib import Path

    from gi.repository import Gtk

    from openexpress import updates
    from openexpress.gui.app import MainWindow
    from openexpress.gui.updates_page import tell_update_done

    win = narrow_window(language, width=NARROWEST)
    _resize(win, NARROWEST, 900)
    _fill(win, "updates-read-navigator")
    win.navigation.set_animate_transitions(False)
    win.navigation.push(win.device_view)
    win.select_section("updates")
    offered = _navigator_updates(read=True)
    copied = offered[:2]  # its software and its time zone map
    if shown == "done":
        win.updates_cache = offered[2:]  # both copied: nothing else to install is offered
        tell_update_done(win, win.session, updates.InstallReport(written=copied))
        _iterate(0.3)
        dialog = win.get_visible_dialog()
        texts = [dialog.get_body()]
    else:
        for u in copied:  # copied, unplugged since, their files still in .System
            u.copied_at = datetime(2026, 10, 30, 22, 5).timestamp()
            u.unplugged_since_copy, u.on_device = True, True
        win.sections["updates"].clear()
        MainWindow.show_updates(win, offered)
        _iterate(0.3)
        texts = [w.get_label() for w in descendants(win.sections["updates"].stack)
                 if isinstance(w, Gtk.Label) and w.get_label()]
    assert any(_(NAVIGATOR_AFTER_COPY[shown]) in t for t in texts)
    _assert_fits(win.device_view, win)
    if NAVIGATOR_SHOTS:
        window_picture(win, Path(NAVIGATOR_SHOTS) / f"after-copy-{shown}-{language}-360.png")
    if shown == "done":
        dialog.force_close()

@pytest.mark.parametrize("language", [*LANGUAGES, "de"])
@pytest.mark.parametrize("drive", [False, True], ids=["mtp", "drive"])
def test_the_advice_for_an_update_the_device_did_not_install_fits(narrow_window, language, drive):
    """Its file still on the device as copied: what to do on the device, which wraps (in a
    language that has not translated it yet, in English)."""
    from gi.repository import Gtk

    from openexpress.gui.app import MainWindow
    from openexpress.gui.words import not_installed_advice

    win = narrow_window(language, width=NARROWEST)
    _resize(win, NARROWEST, 900)
    _fill(win, "updates")
    win.session.mass_storage = drive
    u = _update("Map Region Grouping file", "2.31", "Garmin/MapRegionGrouping.db", 212_000)
    u.copied_at = datetime(2026, 10, 30, 22, 5).timestamp()
    u.unplugged_since_copy, u.on_device = True, True
    win.sections["updates"].clear()
    MainWindow.show_updates(win, [u])
    win.navigation.set_animate_transitions(False)
    win.navigation.push(win.device_view)
    win.select_section("updates")
    _iterate(0.3)
    texts = [w.get_label() for w in descendants(win.sections["updates"].stack)
             if isinstance(w, Gtk.Label) and w.get_label()]
    assert not_installed_advice(changed=False, mass_storage=drive) in texts
    _assert_fits(win.device_view, win)


@pytest.mark.parametrize("width", [NARROWEST, 400, 1280])
def test_the_window_is_as_wide_as_asked(narrow_window, width):
    """The frames and the measures of this module are of a window as wide as asked: at 360 px
    that of the narrowest real window (MIN_WINDOW), its frame not counted in."""
    from openexpress.gui.gui_settings import MIN_WINDOW

    win = narrow_window("en", width=width)
    assert win.get_width() == width
    assert MIN_WINDOW[0] == NARROWEST



# --- the answers of the questions ----------------------------------------------------------------

def _answer_labels() -> set[tuple[str | None, str]]:
    """Every label of an answer of a question in gui/, as (context, msgid): the second argument
    of Answer(…) and the cancel= of confirm() and inform(), a literal or the literals of the
    module's function that gives it; and the Cancel every question has."""
    import ast
    from pathlib import Path

    gui = Path(__file__).resolve().parent.parent / "openexpress" / "gui"
    found = {(None, "Cancel")}
    for path in sorted(gui.glob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        functions = {f.name: f for f in ast.walk(tree) if isinstance(f, ast.FunctionDef)}
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            name = node.func.id if isinstance(node.func, ast.Name) else getattr(node.func, "attr", "")
            pieces = node.args[1:2] if name == "Answer" else []
            if name in ("confirm", "inform"):
                pieces = [k.value for k in node.keywords if k.arg == "cancel"]
            for piece in pieces:
                if isinstance(piece, ast.Call) and isinstance(piece.func, ast.Name) \
                        and piece.func.id in functions:
                    piece = functions[piece.func.id]
                for call in ast.walk(piece):
                    if not (isinstance(call, ast.Call) and isinstance(call.func, ast.Name)):
                        continue
                    if call.func.id == "_" and call.args and isinstance(call.args[0], ast.Constant):
                        found.add((None, call.args[0].value))
                    if call.func.id == "pgettext" and len(call.args) > 1 \
                            and isinstance(call.args[1], ast.Constant):
                        found.add((call.args[0].value, call.args[1].value))
    return found


def test_the_answers_of_the_questions_are_found():
    """The labels the next test measures: those of the questions' code, also one given by a
    function (the removal of older memory dumps)."""
    labels = {msgid for _context, msgid in _answer_labels()}
    assert {"Cancel", "Remove From Account Too", "Upload New Data Only", "Copy and Remove"} <= labels
    assert len(labels) >= 20


@pytest.mark.parametrize("language", LANGUAGES)
def test_every_answer_of_a_question_fits_the_narrowest_window_whole(narrow_window, language):
    """A question's answer is a button that does not wrap: a label wider than the room of the
    narrowest window gets an ellipsis. Each label in each language, measured in the font of a
    question's button, is no wider than the room a label has there (a label far too wide, drawn,
    shows it), and the widest of them, drawn in a question, has no ellipsis."""
    from gi.repository import Gtk

    from openexpress.gui.window_tasks import Answer, confirm

    win = narrow_window(language, width=NARROWEST)
    texts = {_(msgid) if context is None else pgettext(context, msgid)
             for context, msgid in _answer_labels()}

    def drawn(dialog, text):
        def label():
            return next((w for w in descendants(dialog) if isinstance(w, Gtk.Label)
                         and w.get_mapped() and w.get_text() == text and w.get_width() > 0), None)
        assert turn_until(lambda: label() is not None, 10), f"{text!r} is never drawn"
        _iterate(0.2)  # the buttons settle side by side or one under another
        return label()

    far_too_wide = "W" * 80
    dialog = confirm(win, "probe", "Probe", "Probe.", Answer("probe", far_too_wide, lambda: None))
    shown = drawn(dialog, far_too_wide)
    room = shown.get_width()
    wide = {text: shown.create_pango_layout(text).get_pixel_size()[0] for text in texts}
    dialog.force_close()
    too_wide = {text: px for text, px in wide.items() if px > room}
    assert not too_wide, f"{language}: wider than the {room} px of a question at 360 px: {too_wide}"
    widest = max(wide, key=wide.get)
    dialog = confirm(win, "probe", "Probe", "Probe.", Answer("probe", widest, lambda: None))
    shown = drawn(dialog, widest)
    assert not shown.get_layout().is_ellipsized(), f"{language}: {widest!r} has an ellipsis"
    dialog.force_close()
