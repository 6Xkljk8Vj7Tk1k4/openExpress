"""Garmin's map service answers from an older and a newer catalog by turns: `openexpress maps`
keeps the answer it got for an hour, whatever is asked meanwhile, so that its list stands still,
as Garmin Express does; and a map on the device in the version of the newer catalog, which the
older one does not know, is told by its part number in GarminDevice.xml. On a made-up watch in a folder, with a made-up map service
(fakes.MapServer). Every map, part number and version is made up."""
from datetime import timedelta

import pytest
from fakes import MapServer, listed_files, offered_map, xml_with

from openexpress import answers
from openexpress.cli import main

NORTH = "Made-up North"
OLD = [("Garmin/D9001019A.img", "006-D9001-19", b"old image " * 30)]
NEW = [("Garmin/D9001020A.img", "006-D9001-20", b"new image " * 50)]
OLD_CATALOG = [offered_map(NORTH, OLD, state=1, version=(2026, 11))]
NEW_CATALOG = [offered_map(NORTH, NEW, state=1, remove=[OLD[0][0]])]
OLD_CATALOG[0]["isReinstall"] = True  # what it offers is on the device


@pytest.fixture
def listed(monkeypatch, xdg, device_root, capsys):
    """listed(): what `openexpress maps` says of the maps, as a process of its own (not the free
    space of this computer's folder, which may change meanwhile); listed.server: the two catalogs
    by turns, the newer first."""
    from openexpress import connect

    (device_root / "GARMIN" / "D9001019A.img").write_bytes(OLD[0][2])

    def command(*more) -> str:
        answers.ANSWERS.clear()
        capsys.readouterr()
        assert main(["--path", str(device_root), "maps", *more]) == 0
        return "".join(line for line in capsys.readouterr().out.splitlines(keepends=True)
                       if not line.startswith("Free space on the device"))

    command.server = MapServer(*[NEW_CATALOG, OLD_CATALOG] * 4)
    monkeypatch.setattr(connect, "user_agent_session", lambda: command.server)
    return command


def test_the_list_of_maps_stands_still_for_an_hour(listed, clock):
    first = listed()
    assert "2026.20 available" in first
    clock.current += timedelta(minutes=59)
    assert listed() == first
    assert listed.server.asked == ["maps"]
    clock.current += timedelta(minutes=2)
    assert "2026.20 available" not in listed()
    assert listed.server.asked == ["maps", "maps"]


def test_another_garmin_device_xml_is_asked_about_anew(listed, device_root):
    listed()
    xml = device_root / "GARMIN" / "GarminDevice.xml"
    xml.write_text(xml.read_text().replace("<SoftwareVersion>2339", "<SoftwareVersion>2340"))
    listed()
    assert listed.server.asked == ["maps", "maps"]


def test_another_language_gets_the_answer_kept_and_another_server_is_asked(listed):
    """The language of Garmin's answers is no reason to ask again (Garmin Express keeps one
    answer for all); the servers of China are others."""
    from openexpress.settings import Settings

    first = listed()
    assert main(["setup", "--locale", "de_DE"]) == 0
    assert Settings.load().locale == "de_DE"
    assert listed() == first
    assert listed.server.asked == ["maps"]
    settings = Settings.load()
    settings.environment = "china"
    settings.save()
    listed()
    assert listed.server.asked == ["maps", "maps"]
    assert "omt.garmin.cn" in listed.server.sent_to[-1]


# --- a map newer on the device than the older catalog knows ---------------------------------------

NEWER = "newer than version 2026.11 Garmin offers"
TYPES = ("Garmin/D9001020B.typ", "006-D9002-20", b"new types " * 9)
SHARED = ("Garmin/DA900000.sid", "006-DA900-00", b"shared by two maps " * 5)
SOUTH = "Made-up South"
SOUTH_FILES = [("Garmin/D9003019A.img", "006-D9003-19", b"south image " * 40), SHARED]


def _put(root, *files) -> None:
    for path, _part, data in files:
        (root / path.replace("Garmin", "GARMIN")).write_bytes(data)


def _older_catalog(*files, south=False) -> list:
    """The older catalog, which does not know the version of North on the device: not installed."""
    north = offered_map(NORTH, [*OLD, *files], version=(2026, 11))
    if not south:
        return [north]
    current = offered_map(SOUTH, SOUTH_FILES, state=1, version=(2026, 11),
                          remove=[path for path, _part, _data in SOUTH_FILES])
    current["isReinstall"] = True
    return [north, current]


@pytest.fixture
def asked(monkeypatch, xdg, device_root):
    """asked(catalog, *command): `openexpress maps …` on the watch, the server answering
    `catalog`; its exit code. asked.server: the server of the last one."""
    from openexpress import connect, settings

    def command(catalog, *more) -> int:
        command.server = MapServer(catalog).holds(*OLD, TYPES, *SOUTH_FILES)
        monkeypatch.setattr(connect, "user_agent_session", lambda: command.server)
        settings.save_consumer(settings.Consumer("made-up-key", "made-up-secret", "madeupsalt"))
        answers.ANSWERS.clear()
        return main(["--path", str(device_root), "maps", *more])

    return command


def _line(out: str, name: str) -> str:
    (line,) = [x for x in out.splitlines() if name in x]
    return " ".join(line.split()).removeprefix(name).strip()


@pytest.mark.parametrize("command", [(), ("--all",)], ids=["installed", "all"])
def test_a_map_newer_than_the_older_catalog_knows_is_on_the_device(asked, device_root, capsys,
                                                                   command):
    """Garmin's older catalog calls the map not installed; the device lists its image under the
    same part number with a higher end: newer there. A map of one file, no file of the older
    version on the device: not taken for one removed."""
    _put(device_root, *NEW)
    xml_with(device_root, listed_files(*NEW))
    assert asked(_older_catalog(), *command) == 0
    out = capsys.readouterr().out
    assert _line(out, NORTH) == NEWER
    assert command or "0 more maps are available" in out


def test_a_map_newer_than_the_older_catalog_knows_is_not_installed_or_removed(asked, device_root,
                                                                              capsys):
    """Installed, the older version would come beside the newer one; removed, only the files whose
    names did not change would go. Refused in the words there are, nothing asked or written."""
    _put(device_root, *NEW, TYPES)
    xml_with(device_root, listed_files(*NEW, TYPES))
    before = {p.name: p.read_bytes() for p in (device_root / "GARMIN").iterdir() if p.is_file()}
    assert asked(_older_catalog(TYPES), "install", NORTH, "--apply") == 1
    said = capsys.readouterr().err
    assert ("Map “Made-up North” cannot be installed: the device has a newer version than version "
            "2026.11 Garmin offers.") in said
    assert asked(_older_catalog(TYPES), "remove", NORTH, "--apply") == 1
    assert "Map “Made-up North” cannot be removed" in capsys.readouterr().err
    assert set(asked.server.asked) <= {"maps"}
    assert {p.name: p.read_bytes() for p in (device_root / "GARMIN").iterdir()
            if p.is_file()} == before


def test_the_removal_of_another_map_keeps_the_file_it_shares_with_the_newer_one(
        asked, device_root, capsys):
    _put(device_root, *NEW, *SOUTH_FILES)
    xml_with(device_root, listed_files(*NEW, *SOUTH_FILES))
    assert asked(_older_catalog(SHARED, south=True), "remove", SOUTH, "--apply") == 0
    garmin = device_root / "GARMIN"
    assert (garmin / "DA900000.sid").read_bytes() == SHARED[2]
    assert not (garmin / "D9003019A.img").exists() and (garmin / "D9001020A.img").exists()


@pytest.mark.parametrize("listed", [None, 18, 19], ids=["not-listed", "lower", "the-same"])
def test_a_map_the_device_does_not_list_in_a_higher_version_is_still_offered(asked, device_root,
                                                                             capsys, listed):
    """A map not on the device that shares a file with one that is, and a map whose image the
    device lists under a part number that is not higher: both are offered."""
    _put(device_root, *SOUTH_FILES)
    image = [] if listed is None else [(OLD[0][0], f"006-D9001-{listed}", b"")]
    xml_with(device_root, listed_files(*SOUTH_FILES, *image))
    assert asked(_older_catalog(SHARED, south=True), "--all") == 0
    assert _line(capsys.readouterr().out, NORTH).endswith(" available")
