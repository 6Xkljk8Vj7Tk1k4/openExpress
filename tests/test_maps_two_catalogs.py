"""Garmin's map service answers from an older and a newer catalog by turns: `openexpress maps`
keeps the answer it got for an hour, whatever is asked meanwhile, so that its list stands still,
as Garmin Express does; and a map on the device in the version of the newer catalog, which the
older one does not know, is told by its part number in GarminDevice.xml, and the files it shares
with other maps stay. On a made-up watch in a folder, with a made-up map service
(fakes.MapServer). Every file, part number and size is made up."""
import re
from datetime import timedelta

import pytest
from fakes import MapServer, img_header, listed_files, offered_map, on_the_device, xml_with

from openexpress import answers, applog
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
    on_the_device(monkeypatch, device_root)

    def command(*more) -> str:
        answers.ANSWERS.clear()
        capsys.readouterr()
        assert main(["maps", *more]) == 0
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
    `catalog` (`holds`: files to download besides those of the maps above); its exit code.
    asked.server: the server of the last one."""
    from openexpress import connect, settings

    on_the_device(monkeypatch, device_root)

    def command(catalog, *more, holds=()) -> int:
        command.server = MapServer(catalog).holds(*OLD, TYPES, *SOUTH_FILES, *holds)
        monkeypatch.setattr(connect, "user_agent_session", lambda: command.server)
        settings.save_consumer(settings.Consumer("made-up-key", "made-up-secret", "madeupsalt"))
        answers.ANSWERS.clear()
        return main(["maps", *more])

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


def test_a_map_newer_than_the_older_catalog_knows_is_not_installed(asked, device_root, capsys):
    """The older version would come beside the newer one. Refused in the words there are, nothing
    asked or written."""
    _put(device_root, *NEW, TYPES)
    xml_with(device_root, listed_files(*NEW, TYPES))
    before = {p.name: p.read_bytes() for p in (device_root / "GARMIN").iterdir() if p.is_file()}
    assert asked(_older_catalog(TYPES), "install", NORTH, "--apply") == 1
    said = capsys.readouterr().err
    assert ("Map “Made-up North” cannot be installed: the device has a newer version than version "
            "2026.11 Garmin offers.") in said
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


# --- another map installed while the older catalog answers -----------------------------------------

EUROPE = ["TopoActive Western Europe", "TopoActive Central Europe", "TopoActive Eastern Europe"]
AFRICA = "TopoActive North Africa"
# The terrain file every one of them has: on the watch from the newer catalog, offered in the older.
NEWER_SHARED = (SHARED[0], SHARED[1], b"shared, of the newer catalog " * 7)
AFRICA_OLDER = ("Garmin/D9014018A.img", "006-D9014-18", b"africa " * 20)
AFRICA_IMAGE = ("Garmin/D9014019A.img", "006-D9014-19", b"africa image " * 30)


def _image(n: int, end: int) -> tuple[str, str, bytes]:
    return f"Garmin/D901{n}0{end}A.img", f"006-D901{n}-{end}", f"europe {n} {end} ".encode() * 25


@pytest.fixture
def europe_newer(asked, device_root, capsys):
    """europe_newer(*command, on_the_watch, africa, state): `openexpress maps …` on a watch that
    has the three maps of Europe in the newer catalog's version and the files `on_the_watch`, the
    older catalog answering: the maps of Europe in its own version (`state`: 0, as it calls a map
    whose files it does not know; 3, newer on the device) and `africa`, what it says of North
    Africa. What the command said."""
    _put(device_root, *(_image(n, 20) for n in (1, 2, 3)), NEWER_SHARED)
    xml_with(device_root, listed_files(*(_image(n, 20) for n in (1, 2, 3)), NEWER_SHARED))

    def command(*more, on_the_watch=(), africa=None, state=0) -> str:
        _put(device_root, *on_the_watch)
        catalog = [offered_map(name, [_image(n, 19), SHARED], state=state, version=(2026, 11))
                   for n, name in enumerate(EUROPE, 1)]
        catalog.append(offered_map(AFRICA, [AFRICA_IMAGE, SHARED], version=(2026, 11),
                                   **(africa or {})))
        catalog[-1]["isReinstall"] = AFRICA_IMAGE in on_the_watch
        capsys.readouterr()
        assert asked(catalog, *more, holds=[AFRICA_IMAGE]) == 0
        return capsys.readouterr().out

    command.garmin = device_root / "GARMIN"
    return command


def _africa_there_and_the_newer_file_kept(garmin) -> None:
    assert (garmin / "DA900000.sid").read_bytes() == NEWER_SHARED[2]
    assert (garmin / "D9014019A.img").read_bytes() == AFRICA_IMAGE[2]
    for n in (1, 2, 3):
        assert (garmin / f"D901{n}020A.img").read_bytes() == _image(n, 20)[2]


@pytest.mark.parametrize("state", [0, 3], ids=["not-known-to-it", "newer-as-it-says"])
def test_an_install_leaves_the_file_shared_with_a_map_newer_on_the_device(europe_newer, asked,
                                                                          state):
    """The answer knows only the older version of the file they share: not written over the newer
    one, not downloaded, not in the plan. North Africa then waits for the unplugging as any map
    written, though one of its files is of another size than the answer says."""
    plan = europe_newer("install", AFRICA, state=state)
    out = europe_newer("install", AFRICA, "--apply", state=state)
    _africa_there_and_the_newer_file_kept(europe_newer.garmin)
    assert asked.server.asked == ["get D9014019A.img", "activate"]
    for said in (plan, out):
        assert "  + Garmin/D9014019A.img" in said and "DA900000.sid" not in said
        assert f"Installing map {AFRICA} 2026.11: 1 file, download" in said
    assert "Wrote 1 map file." in out
    assert _line(europe_newer(state=state), AFRICA).endswith(
        "will be loaded after the device is unplugged")


@pytest.mark.parametrize("command", [("update",), ("install", AFRICA)], ids=["update", "install"])
def test_an_update_leaves_the_file_shared_with_a_map_newer_on_the_device(europe_newer, command):
    """North Africa on the watch in a version older than the older catalog's, which names the
    shared file among the old ones to remove too."""
    africa = {"state": 1, "remove": [AFRICA_OLDER[0], SHARED[0]]}
    out = europe_newer(*command, "--apply", on_the_watch=[AFRICA_OLDER], africa=africa)
    _africa_there_and_the_newer_file_kept(europe_newer.garmin)
    assert not (europe_newer.garmin / "D9014018A.img").exists()
    assert "DA900000.sid" not in out and "Wrote 1 map file." in out
    assert _line(europe_newer(africa=africa), AFRICA).endswith(
        "will be loaded after the device is unplugged")


def test_a_removal_leaves_the_file_shared_with_a_map_newer_on_the_device(europe_newer):
    out = europe_newer("remove", AFRICA, "--apply", on_the_watch=[AFRICA_IMAGE],
                       africa={"state": 1, "remove": [AFRICA_IMAGE[0], SHARED[0]]})
    assert (europe_newer.garmin / "DA900000.sid").read_bytes() == NEWER_SHARED[2]
    assert not (europe_newer.garmin / "D9014019A.img").exists()
    assert "DA900000.sid" not in out and "Removed 1 file." in out


def test_a_shared_file_the_device_does_not_have_is_written(europe_newer):
    """Left only where there is one to leave: without it the map would lack a file."""
    (europe_newer.garmin / "DA900000.sid").unlink()
    out = europe_newer("install", AFRICA, "--apply")
    assert (europe_newer.garmin / "DA900000.sid").read_bytes() == SHARED[2]
    assert "Wrote 2 map files." in out


def test_a_shared_file_is_left_when_the_files_on_the_device_could_not_be_listed(
        europe_newer, monkeypatch):
    """Whether it is there is then not known: GarminDevice.xml lists the newer map, so it is left
    rather than replaced by an older one."""
    from openexpress import maps

    top_folders = maps.hidden_folders.top_folders
    mark_waiting = maps.mark_waiting

    def not_listed(storage):
        raise OSError("not listed")

    def marked(*args, **kwargs):
        monkeypatch.setattr(maps.hidden_folders, "top_folders", not_listed)
        mark_waiting(*args, **kwargs)
        monkeypatch.setattr(maps.hidden_folders, "top_folders", top_folders)

    monkeypatch.setattr(maps, "mark_waiting", marked)
    europe_newer("install", AFRICA, "--apply")
    _africa_there_and_the_newer_file_kept(europe_newer.garmin)


# --- the files named in the log ------------------------------------------------------------------

TERRAIN = ("Garmin/D9005011A.img", "006-D9005-11", b"terrain of two maps " * 8)
OLD_UNLOCK = "Garmin/D9001019A.gma"


def _file_lines(caplog) -> list[str]:
    """What the log file says of the files of a map, as its filter leaves it."""
    return [applog.redact(r.getMessage()) for r in caplog.records
            if r.name == "openexpress.maps" and r.levelname == "INFO"
            and re.search(r"old file removed|list of old files|left on the device",
                          r.getMessage())]


@pytest.mark.parametrize("command", [("update",), ("install", NORTH)], ids=["update", "install"])
def test_the_log_names_the_old_files_removed_and_those_left_with_the_reason(
        asked, device_root, caplog, command):
    """Of the files Garmin's server lists to remove: the older map's own go; one that another map
    uses, one of the new version and one that is both stay. One the device does not have is
    neither."""
    _put(device_root, *OLD, TERRAIN, TYPES, SHARED, (OLD_UNLOCK, "", b"old unlock"))
    north = offered_map(NORTH, [*NEW, TYPES, SHARED], state=1, remove=[
        OLD[0][0], OLD_UNLOCK, TERRAIN[0], TYPES[0], SHARED[0], "Garmin/D9001018A.img"])
    south = offered_map(SOUTH, [*SOUTH_FILES, TERRAIN], state=1)
    south["isReinstall"] = True
    _put(device_root, SOUTH_FILES[0])
    with caplog.at_level("INFO", logger="openexpress.maps"):
        assert asked([north, south], *command, "--apply", holds=[*NEW, TERRAIN]) == 0
    assert _file_lines(caplog) == [
        ("map install: on Garmin's list of old files, not removed: "
         f"D9005_011A.img (shared with {SOUTH}), "
         "D9001_020B.typ (in the new version), "
         f"DA900000.sid (shared with {SOUTH}, in the new version)"),
        "map install: old file removed: D9001_019A.img",
        "map install: old file removed: D9001_019A.gma"]
    garmin = device_root / "GARMIN"
    assert not (garmin / "D9001019A.img").exists() and (garmin / "D9005011A.img").exists()


def test_the_log_names_a_file_left_for_a_map_newer_on_the_device(asked, device_root, caplog):
    _put(device_root, *NEW, TERRAIN)
    xml_with(device_root, listed_files(*NEW, TERRAIN))
    south = offered_map(SOUTH, [SOUTH_FILES[0], TERRAIN], version=(2026, 11))
    with caplog.at_level("INFO", logger="openexpress.maps"):
        assert asked([*_older_catalog(TERRAIN), south], "install", SOUTH, "--apply") == 0
    assert _file_lines(caplog) == [
        "map install: left on the device, shared with a map newer there: d9005_011a.img"]


# --- a map on the device the answer does not name at all ------------------------------------------

TRAILS = "Made-up Trails"
TRAILS_IMAGE = ("Garmin/D9007017A.img", "006-D9007-17", img_header(b"Made-up Trails 2026.20", size=7000))
TRAILS_UNLOCK = ("Garmin/D9007017A.gma", "", b"unlock" * 100)
NOT_LISTED = "not on Garmin's current list"


def _newer_catalog_with_trails() -> list:
    trails = offered_map(TRAILS, [TRAILS_IMAGE], state=1,
                         remove=[TRAILS_IMAGE[0], TRAILS_UNLOCK[0]])
    return [*_older_catalog(south=True), {**trails, "isReinstall": True}]


def _rows(out: str) -> list[str]:
    """The lines of `openexpress maps` that name a made-up map, their spaces put together."""
    return [" ".join(line.split()) for line in out.splitlines() if line.startswith("  Made-up")]


def test_a_map_the_older_catalog_does_not_name_stays_on_the_list(asked, device_root, capsys,
                                                                 clock):
    """Garmin's older catalog leaves out a map whose version on the device it does not know. It
    has an unlock file of its own, as maps do: named as the header of its image names it."""
    _put(device_root, *SOUTH_FILES, TRAILS_IMAGE, TRAILS_UNLOCK)
    xml_with(device_root, listed_files(TRAILS_IMAGE))
    assert asked(_newer_catalog_with_trails()) == 0
    newer = _rows(capsys.readouterr().out)
    assert [line for line in newer if TRAILS in line] == [f"{TRAILS} 2026.20 7.0 kB up to date"]
    clock.current += timedelta(hours=2)  # the answer kept is too old: asked anew
    assert asked(_older_catalog(south=True)) == 0
    older = _rows(capsys.readouterr().out)
    assert [line for line in older if TRAILS in line] == [f"{TRAILS} 2026.20 7.6 kB {NOT_LISTED}"]
    assert len(older) == len(newer)


def test_the_log_names_the_image_of_a_map_not_in_the_answer_once(asked, device_root, caplog):
    _put(device_root, TRAILS_IMAGE, TRAILS_UNLOCK)
    xml_with(device_root, listed_files(TRAILS_IMAGE))
    with caplog.at_level("INFO", logger="openexpress.maps"):
        assert asked(_older_catalog()) == 0
    said = [applog.redact(m) for m in caplog.messages if "does not name" in m]
    assert said == ["maps: on the device, Garmin's answer does not name it: D9007_017A.img"]


@pytest.mark.parametrize("files, listed", [
    ([TRAILS_IMAGE], [TRAILS_IMAGE]),
    ([TRAILS_IMAGE, TRAILS_UNLOCK], []),
    ([TRAILS_UNLOCK], [TRAILS_IMAGE]),
], ids=["no-unlock-file", "not-in-GarminDevice.xml", "no-image"])
def test_a_file_that_may_be_no_map_is_not_listed(asked, device_root, capsys, files, listed):
    """The time zones, a terrain or an address file have no unlock file of their own."""
    _put(device_root, *files)
    xml_with(device_root, listed_files(*listed))
    assert asked(_older_catalog()) == 0
    assert NOT_LISTED not in capsys.readouterr().out


def test_a_map_whose_image_the_answer_names_is_never_listed_twice(asked, device_root, capsys):
    """North in the version of the newer catalog, with its unlock file: one line, its own."""
    _put(device_root, *NEW, ("Garmin/D9001020A.gma", "", b"unlock"))
    xml_with(device_root, listed_files(*NEW))
    assert asked(_older_catalog()) == 0
    (line,) = _rows(capsys.readouterr().out)
    assert line == f"{NORTH} {NEWER}"


def test_a_map_not_in_the_answer_without_a_readable_name_is_called_by_its_file(asked, device_root,
                                                                              capsys):
    image = (*TRAILS_IMAGE[:2], b"not the header of a map " * 40)
    _put(device_root, image, TRAILS_UNLOCK)
    xml_with(device_root, listed_files(image))
    assert asked(_older_catalog()) == 0
    (line,) = [x for x in capsys.readouterr().out.splitlines() if NOT_LISTED in x]
    assert line.split()[0] == "D9007017A.img"


# --- a map newer than the older catalog knows, removed --------------------------------------------

# North and East in the newer catalog's version: an image and names of their own, and the file
# they share; the older catalog knows them under the same part numbers with lower ends.
EAST = "Made-up East"


def _own(n: int, end: int) -> list[tuple[str, str, bytes]]:
    return [(f"Garmin/D900{n}0{end}A.img", f"006-D900{n}-{end}", f"image {n} {end} ".encode() * 30),
            (f"Garmin/D905{n}0{end}A.sid", f"006-D905{n}-{end}", f"names {n} {end} ".encode() * 9)]


def _unlock_of(n: int, end: int) -> tuple[str, str, bytes]:
    return f"Garmin/D900{n}0{end}A.gma", "", b"unlock" * 9


@pytest.fixture
def two_newer(asked, device_root, capsys):
    """two_newer(*command, names, listed, catalog): `openexpress maps …` on a watch with the maps
    `names` in the newer catalog's version, of which GarminDevice.xml lists the files `listed`
    (all, when not given), the older catalog answering (`more`: what it says of each): its exit
    code and what it printed."""
    numbers = {NORTH: 1, EAST: 4}
    plain = (device_root / "GARMIN" / "GarminDevice.xml").read_text()

    def files(*names) -> list:
        return [f for name in names for f in _own(numbers[name], 20)] + [SHARED]

    def command(*more, names=(NORTH, EAST), listed=None, says=None) -> tuple[int, str]:
        (device_root / "GARMIN" / "GarminDevice.xml").write_text(plain)
        xml_with(device_root, listed_files(*(files(*names) if listed is None else listed)))
        catalog = [{**offered_map(name, [*_own(n, 19), SHARED], version=(2026, 11)), **(says or {})}
                   for name, n in numbers.items()]
        code = asked(catalog, *more)
        said = capsys.readouterr()
        return code, said.out + said.err

    command.files = files
    _put(device_root, *files(NORTH, EAST), _unlock_of(1, 20), _unlock_of(4, 20),
         ("Garmin/D9001016A.gma", "", b"unlock of a version long gone"))
    return command


def _names(root) -> set[str]:
    return {p.name for p in (root / "GARMIN").iterdir() if p.is_file()} - {"GarminDevice.xml"}


def test_a_map_newer_than_the_older_catalog_knows_is_removed_whole(two_newer, device_root):
    """Its files are those GarminDevice.xml lists under the part numbers of the map, and the unlock
    file named like its image, which it does not list; the file another map has stays. Removed,
    it waits for the unplugging, and is then one to install."""
    before = _names(device_root)
    own = {"D9001020A.img", "D9051020A.sid", "D9001020A.gma"}
    code, plan = two_newer("remove", NORTH)
    assert code == 0 and _names(device_root) == before
    assert {line.split()[1] for line in plan.splitlines() if line.startswith("  - ")} == {
        f"Garmin/{name}" for name in own}
    code, out = two_newer("remove", NORTH, "--apply")
    assert code == 0 and "Removed 3 files." in out
    assert _names(device_root) == before - own
    assert _line(two_newer()[1], NORTH).endswith("will be removed after the device is unplugged")
    unplugged = two_newer("--all", listed=two_newer.files(EAST))[1]
    assert _line(unplugged, NORTH).endswith("available")
    assert _line(unplugged, EAST) == NEWER


def test_the_last_map_with_the_shared_file_takes_it_too(two_newer, device_root):
    for name in (EAST, NORTH):
        assert two_newer("remove", name, "--apply", names=(NORTH,) if name == NORTH
                         else (NORTH, EAST))[0] == 0
    assert _names(device_root) == {"D9001016A.gma"}


@pytest.mark.parametrize("why", ["a-file-not-in-GarminDevice.xml", "not-to-be-removed",
                                 "files-not-listed"])
def test_a_newer_map_whose_files_are_not_all_known_is_not_removed(two_newer, device_root,
                                                                  monkeypatch, why):
    """A watch leaves files out of its GarminDevice.xml for a while after it is plugged in: part
    of the map would stay. Nor one Garmin's server says is not to be removed."""
    from openexpress import maps

    before, more = _names(device_root), {}
    if why == "a-file-not-in-GarminDevice.xml":
        more["listed"] = [f for f in two_newer.files(NORTH, EAST) if "D9051" not in f[0]]
    elif why == "not-to-be-removed":
        more["says"] = {"canUninstall": False}
    else:
        def not_listed(storage):
            raise OSError("not listed")

        monkeypatch.setattr(maps.hidden_folders, "top_folders", not_listed)
    code, out = two_newer("remove", NORTH, "--apply", **more)
    assert code == 1 and "Map “Made-up North” cannot be removed" in out
    assert _names(device_root) == before
