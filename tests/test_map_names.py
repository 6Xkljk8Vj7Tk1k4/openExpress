"""Install maps on a simulated UniversalDetect device. Check the names and bytes on
the device independently of the names in the catalog. All map data is made up."""
import re
from pathlib import Path

import pytest
from fakes import MapServer, offered_map, response

from openexpress.cli import main
from openexpress.device.storage import LocalStorage

NORTH = "Made-up North"
# The map as the server names it, and the file of the same map on the device: the beginning of
# the part number is the map's, its end the version.
IMAGE = ("Garmin/gmapprom7.img", "006-D9001-43", b"made-up image " * 40)
ON_THE_DEVICE = ("Garmin/gmapsup4.img", "006-D9001-20")
OTHER_MAP = ("Garmin/gmapdem9.img", "006-E1111-11")
# The terrain file of the map: another family of the part number, as Garmin's own files are.
SHARED = ("Garmin/gmapdem1.img", "006-D2222-30", b"made-up terrain " * 30)


def declare_maps(device_root: Path, *names: str, only: bool = False) -> None:
    """The data types of maps the device declares (its GarminDevice.xml): a watch the map
    service serves declares its family of preprogrammed maps, and where a map is written is read
    from the device for that family alone. `only`: the types declared before are taken out first,
    so a device of one family alone is what the device declares."""
    xml = (device_root / "GARMIN" / "GarminDevice.xml").read_text()
    if only:
        xml = re.sub(r"<DataType><Name>PreProgrammed[A-Za-z0-9]*</Name>.*?</DataType>", "",
                     xml, flags=re.DOTALL)
    said = "".join(
        f"<DataType><Name>{name}</Name>"
        f"<File><Location><Path>Garmin</Path><BaseName>{name.lower()}</BaseName>"
        f"<FileExtension>IMG</FileExtension></Location>"
        f"<TransferDirection>InputOutput</TransferDirection></File></DataType>"
        for name in names)
    (device_root / "GARMIN" / "GarminDevice.xml").write_text(
        xml.replace("</MassStorageMode>", said + "</MassStorageMode>"))


@pytest.fixture
def served(monkeypatch, xdg, device_root):
    """Use a local device and the fake HTTP session for both unit-info and the catalog."""
    from openexpress import cli, connect, settings

    declare_maps(device_root, "PreProgrammedMaps", "PreProgrammedMaps1")
    original = cli.open_storage
    monkeypatch.setattr(cli, "open_storage",
                        lambda args: original(args) if args.path else LocalStorage(device_root))
    settings.save_consumer(settings.Consumer("made-up-key", "made-up-secret", "madeupsalt"))

    def serve(server, kind="UniversalDetect"):
        server.routes["unit-info/"] = response(body={"mapUpdateType": kind})
        monkeypatch.setattr(connect, "user_agent_session", lambda: server)
        return server

    return serve


def install(server) -> int:
    result = main(["maps", "install", NORTH, "--apply"])
    assert any("unit-info/" in url for url in server.sent_to)
    return result


def test_a_map_is_written_over_the_file_of_the_same_map_on_the_device(served, device_root):
    """Garmin's server names a downloaded map under a name a watch has no slot for; the answer
    lists the older version of the same map among its files to remove, and the map is written
    over that file, so the watch takes it in."""
    server = served(MapServer([offered_map(NORTH, [IMAGE], state=1,
                                           remove=[ON_THE_DEVICE])]).holds(IMAGE))
    assert install(server) == 0
    garmin = device_root / "GARMIN"
    assert (garmin / "gmapsup4.img").read_bytes() == IMAGE[2]
    assert not (garmin / "gmapprom7.img").exists()


def test_the_unlock_file_takes_the_name_of_the_file_it_unlocks(served, device_root):
    """The unlock file takes the name of the map file it is written to; the activation
    names it after the name the server gives the map, so it goes under the other one."""
    offer = offered_map(NORTH, [IMAGE], state=1, remove=[ON_THE_DEVICE])
    answer = '{"unlocks": [{"filename": "Garmin/gmapprom7.gma", "gma": "VU5MT0NL"}]}'
    server = served(MapServer([offer], activations=[answer.encode()]).holds(IMAGE))
    assert install(server) == 0
    garmin = device_root / "GARMIN"
    assert (garmin / "gmapsup4.gma").read_bytes() == b"UNLOCK"
    assert not (garmin / "gmapprom7.gma").exists()


def test_a_file_that_replaces_nothing_keeps_the_name_the_server_gives(served, device_root):
    """A file of no other map on the device (another part number) is written under the name the
    server gives it, and the unlock file keeps the name of the activation."""
    server = served(MapServer([offered_map(NORTH, [IMAGE], state=1,
                                           remove=[OTHER_MAP])]).holds(IMAGE))
    assert install(server) == 0
    garmin = device_root / "GARMIN"
    assert (garmin / "gmapprom7.img").read_bytes() == IMAGE[2]
    assert (garmin / "UNLOCK.gma").read_bytes() == b"UNLOCK"


def test_a_file_newer_on_the_device_is_not_written_over(served, device_root):
    """Never over a newer version of a file: the answer lists a file of the same map in a later
    version than the one it offers, and the map keeps the name the server gives it."""
    offer = offered_map(NORTH, [IMAGE], state=1,
                        remove=[("Garmin/gmapsup4.img", "006-D9001-99")])
    offer["installOptions"][0]["files"][0]["partNumber"] = "006-D9001-20"
    older = ("Garmin/gmapprom7.img", "006-D9001-20", IMAGE[2])
    server = served(MapServer([offer]).holds(older))
    assert install(server) == 0
    garmin = device_root / "GARMIN"
    assert (garmin / "gmapprom7.img").read_bytes() == IMAGE[2]
    assert not (garmin / "gmapsup4.img").exists()


def test_a_file_the_device_has_under_that_name_is_written_over_as_it_stands(served, device_root):
    """A file the answer offers under a name the device has already is the version on the device:
    it is written over as it stands, and never under the name of another file of another map."""
    offer = offered_map(NORTH, [IMAGE, SHARED], state=1,
                        remove=[ON_THE_DEVICE, SHARED, ("Garmin/gmapdem1.gma", "")])
    server = served(MapServer([offer]).holds(IMAGE, SHARED))
    assert install(server) == 0
    garmin = device_root / "GARMIN"
    assert (garmin / "gmapsup4.img").read_bytes() == IMAGE[2]
    assert (garmin / "gmapdem1.img").read_bytes() == SHARED[2]
    assert not (garmin / "gmapprom7.img").exists()


def test_two_files_of_one_map_on_the_device_are_not_guessed(served, device_root):
    """Several files of the map on the device in older versions: the name the server gives,
    rather than one of them guessed."""
    other = ("Garmin/gmapsup5.img", "006-D9001-10")
    offer = offered_map(NORTH, [IMAGE], state=1, remove=[ON_THE_DEVICE, other])
    server = served(MapServer([offer]).holds(IMAGE))
    assert install(server) == 0
    garmin = device_root / "GARMIN"
    assert (garmin / "gmapprom7.img").read_bytes() == IMAGE[2]
    assert not (garmin / "gmapsup4.img").exists()
    assert not (garmin / "gmapsup5.img").exists()


def device_lists(device_root: Path, *entries: tuple[str, int, int, str, str]) -> None:
    """The device's own list of files (its GarminDevice.xml): each entry a part number, a
    version, a path and a file name, as the device lists what it holds."""
    xml = (device_root / "GARMIN" / "GarminDevice.xml").read_text()
    held = "".join(f"<UpdateFile><PartNumber>{pn}</PartNumber>"
                   f"<Version><Major>{major}</Major><Minor>{minor:02d}</Minor></Version>"
                   f"<Path>{path}</Path><FileName>{name}</FileName></UpdateFile>"
                   for pn, major, minor, path, name in entries)
    (device_root / "GARMIN" / "GarminDevice.xml").write_text(
        xml.replace("</MassStorageMode>", held + "</MassStorageMode>"))


def test_a_file_the_device_lists_goes_where_the_device_lists_it(served, device_root):
    """The device lists a file of the map under its part number, under a name the server does
    not give: the map is written where the device says, the path read from
    the device's own list, and not over an older file the answer lists."""
    device_lists(device_root, ("006-D9001-43", 0, 0, "Garmin", "gmapsup6.img"))
    offer = offered_map(NORTH, [IMAGE], state=1, remove=[ON_THE_DEVICE])
    server = served(MapServer([offer]).holds(IMAGE))
    assert install(server) == 0
    garmin = device_root / "GARMIN"
    assert (garmin / "gmapsup6.img").read_bytes() == IMAGE[2]
    assert not (garmin / "gmapprom7.img").exists()
    assert not (garmin / "gmapsup4.img").exists()


def test_the_version_the_device_holds_is_taken_before_the_one_without(served, device_root):
    """The device lists two files under one part number, one of them with no version: the one
    it holds a version of is written over, the version the device gives."""
    device_lists(device_root, ("006-D9001-43", 0, 0, "Garmin", "gmapprom7.img"),
                 ("006-D9001-43", 26, 20, "Garmin", "gmapsup8.img"))
    offer = offered_map(NORTH, [IMAGE], state=1, remove=[ON_THE_DEVICE])
    server = served(MapServer([offer]).holds(IMAGE))
    assert install(server) == 0
    garmin = device_root / "GARMIN"
    assert (garmin / "gmapsup8.img").read_bytes() == IMAGE[2]
    assert not (garmin / "gmapprom7.img").exists()
    assert not (garmin / "gmapsup4.img").exists()


def test_the_unlock_of_a_file_written_where_the_device_lists_it(served, device_root):
    """The unlock file takes the name of the path written to, whichever of them the device
    gave."""
    device_lists(device_root, ("006-D9001-43", 26, 20, "Garmin", "gmapsup6.img"))
    offer = offered_map(NORTH, [IMAGE], state=1)
    answer = '{"unlocks": [{"filename": "GARMIN/GMAPPROM7.GMA", "gma": "VU5MT0NL"}]}'
    server = served(MapServer([offer], activations=[answer.encode()]).holds(IMAGE))
    assert install(server) == 0
    garmin = device_root / "GARMIN"
    assert (garmin / "gmapsup6.gma").read_bytes() == b"UNLOCK"
    assert not (garmin / "gmapprom7.gma").exists()


def test_a_device_that_lists_nothing_of_the_map_leaves_the_answer_to_decide(served, device_root):
    """The device lists no file under the part numbers of the map: nothing of its own list is
    taken, and the map goes over the older file the answer lists."""
    device_lists(device_root, ("006-B0000-10", 23, 39, "Garmin", "GUPDATE.GCD"))
    offer = offered_map(NORTH, [IMAGE], state=1, remove=[ON_THE_DEVICE])
    server = served(MapServer([offer]).holds(IMAGE))
    assert install(server) == 0
    garmin = device_root / "GARMIN"
    assert (garmin / "gmapsup4.img").read_bytes() == IMAGE[2]
    assert not (garmin / "gmapprom7.img").exists()


def test_an_entry_of_the_device_with_no_folder_names_no_place(served, device_root):
    """An entry of the device's list with no folder of its own names a file, not a place: it
    says nothing of where the map goes, and the answer decides."""
    device_lists(device_root, ("006-D9001-43", 26, 20, "", "gmapsup6.img"))
    offer = offered_map(NORTH, [IMAGE], state=1, remove=[ON_THE_DEVICE])
    server = served(MapServer([offer]).holds(IMAGE))
    assert install(server) == 0
    garmin = device_root / "GARMIN"
    assert (garmin / "gmapsup4.img").read_bytes() == IMAGE[2]
    assert not (garmin / "gmapsup6.img").exists()
    assert not (device_root / "gmapsup6.img").exists()


def test_a_map_written_over_is_said_written(served, device_root, capsys):
    """A map written where the device says it holds one lies under that name, which the answer
    does not name at all: the next command reads the device by the name it writes to, and says
    the map is there to be taken in, not that its file will be removed."""
    device_lists(device_root, ("006-D9001-43", 26, 20, "Garmin", "gmapsup6.img"))
    server = served(MapServer([offered_map(NORTH, [IMAGE], state=1)]).holds(IMAGE))
    assert install(server) == 0
    assert (device_root / "GARMIN" / "gmapsup6.img").read_bytes() == IMAGE[2]

    capsys.readouterr()  # the install said its own words about the map
    assert main(["maps"]) == 0
    said = [line for line in capsys.readouterr().out.splitlines() if NORTH in line]
    assert said and said[0].endswith("will be loaded after the device is unplugged"), said


@pytest.mark.parametrize("second", ["a.img", "c.img"], ids=["swap", "chain"])
def test_a_target_can_be_the_next_files_download_name(served, device_root, second):
    # A is smaller, so it is written first. Its target is B's original download name.
    a = ("Garmin/a.img", "006-D9001-43", b"first")
    b = ("Garmin/b.img", "006-D9002-43", b"second file")
    device_lists(device_root, (a[1], 1, 0, "Garmin", "b.img"),
                 (b[1], 1, 0, "Garmin", second))
    server = served(MapServer([offered_map(NORTH, [b, a])]).holds(a, b))
    assert install(server) == 0
    garmin = device_root / "GARMIN"
    assert (garmin / "b.img").read_bytes() == a[2]
    assert (garmin / second).read_bytes() == b[2]


@pytest.mark.parametrize("second", ["slot.img", "SLOT.IMG"])
@pytest.mark.parametrize("apply", [False, True])
def test_conflicting_targets_are_refused_before_any_change(
        served, device_root, capsys, second, apply):
    device_lists(device_root, (IMAGE[1], 1, 0, "Garmin", "slot.img"),
                 (SHARED[1], 1, 0, "Garmin", second))
    garmin = device_root / "GARMIN"
    (garmin / "old.img").write_bytes(b"old map")
    offer = offered_map(NORTH, [IMAGE, SHARED], remove=["Garmin/old.img"])
    server = served(MapServer([offer]).holds(IMAGE, SHARED))

    def contents():
        return {p: p.read_bytes() for p in device_root.rglob("*") if p.is_file()}

    before = contents()
    assert main(["maps", "install", NORTH] + (["--apply"] if apply else [])) == 1
    assert "same path" in capsys.readouterr().err
    assert contents() == before
    assert server.asked == ["maps"]


def test_the_plan_names_the_actual_target_without_writing(served, device_root, capsys):
    device_lists(device_root, (IMAGE[1], 1, 0, "Garmin", "slot.img"))
    server = served(MapServer([offered_map(NORTH, [IMAGE])]).holds(IMAGE))
    assert main(["maps", "install", NORTH]) == 0
    plan = capsys.readouterr().out
    assert "+ Garmin/slot.img" in plan and IMAGE[0] not in plan
    assert server.asked == ["maps"]
    assert not (device_root / "GARMIN" / "slot.img").exists()


def test_a_hidden_destination_is_refused_even_when_the_server_names_a_visible_folder(
        served, device_root, capsys):
    device_lists(device_root, (IMAGE[1], 1, 0, "Garmin/RegionMaps", "slot.img"))
    server = served(MapServer([offered_map(NORTH, [IMAGE])]).holds(IMAGE))
    assert install(server) == 1
    assert "hides the folder Garmin/RegionMaps" in capsys.readouterr().err
    assert server.asked == ["maps"]
    assert not (device_root / "GARMIN" / "RegionMaps").exists()


def test_a_map_in_another_folder_is_found_at_its_destination(served, device_root, capsys):
    folder = device_root / "GARMIN" / "RegionMaps"
    folder.mkdir()
    device_lists(device_root, (IMAGE[1], 1, 0, "Garmin/RegionMaps", "slot.img"))
    server = served(MapServer([offered_map(NORTH, [IMAGE])]).holds(IMAGE))
    assert install(server) == 0
    assert (folder / "slot.img").read_bytes() == IMAGE[2]
    capsys.readouterr()
    assert main(["maps"]) == 0
    assert "will be loaded after the device is unplugged" in capsys.readouterr().out


def test_a_device_name_is_reserved_for_the_map(served, device_root, capsys):
    from openexpress import ownmaps
    from openexpress.device.xmldevice import parse

    declare_maps(device_root, "NMaps")
    device_lists(device_root, (IMAGE[1], 1, 0, "Garmin", "slot.img"))
    (device_root / "GARMIN" / "slot.img").write_bytes(IMAGE[2])
    # Even a stale record of a personal map must not allow removal of this file.
    device = parse((device_root / "GARMIN" / "GarminDevice.xml").read_bytes())
    ownmaps._record(device, {"filename": "slot.img", "size": len(IMAGE[2])})
    served(MapServer([offered_map(NORTH, [IMAGE])]))
    assert main(["maps", "remove", "--own", "slot.img", "--apply"]) == 1
    assert "named like one of Garmin's own maps" in capsys.readouterr().err
    assert (device_root / "GARMIN" / "slot.img").read_bytes() == IMAGE[2]


@pytest.mark.parametrize("folder, name", [
    ("Garmin/../Other", "slot.img"),
    ("Garmin", "Other/slot.img"),
    ("Garmin", r"Other\slot.img"),
])
def test_an_invalid_device_entry_names_no_destination(served, device_root, folder, name):
    device_lists(device_root, (IMAGE[1], 1, 0, folder, name))
    server = served(MapServer([offered_map(NORTH, [IMAGE])]).holds(IMAGE))
    assert install(server) == 0
    assert (device_root / "GARMIN" / "gmapprom7.img").read_bytes() == IMAGE[2]
    assert not list(device_root.rglob("slot.img"))


# Another map, whose files have another part number. The server offers it under the name the
# device uses for North; another case, the same file on the device.
SOUTH = "Made-up South"
TAKEN = ("Garmin/GMAPPROM7.IMG", "006-D9005-43", b"another map " * 60)
NORTH_OFFERED = ("Garmin/gmapprom5.img", IMAGE[1], IMAGE[2])
REFUSED = f"Map “{SOUTH}” cannot be installed: it would replace a file of another map on the device"


@pytest.mark.parametrize("old", [(), ("Garmin/gmapprom7.img",)], ids=["", "named as old"])
@pytest.mark.parametrize("apply", [False, True])
def test_a_map_never_replaces_a_file_of_another_map(served, device_root, capsys, apply, old):
    """The device keeps North in gmapprom7.img and the server offers South under that name: South
    is refused before anything is downloaded, and North stays, also when North has an update and
    the server names its file among the old ones of South."""
    device_lists(device_root, (IMAGE[1], 26, 20, "Garmin", "gmapprom7.img"))
    (device_root / "GARMIN" / "gmapprom7.img").write_bytes(IMAGE[2])
    server = served(MapServer([offered_map(NORTH, [NORTH_OFFERED], state=1),
                               offered_map(SOUTH, [TAKEN], remove=old)])
                    .holds(NORTH_OFFERED, TAKEN))
    assert main(["maps", "install", SOUTH] + (["--apply"] if apply else [])) == 1
    assert REFUSED in capsys.readouterr().err
    assert server.asked == ["maps"]
    assert (device_root / "GARMIN" / "gmapprom7.img").read_bytes() == IMAGE[2]


def test_a_map_never_replaces_a_map_written_before_the_device_is_unplugged(
        served, device_root, capsys):
    """North is written and waits for the device to take it in, so the device's list does not
    name it yet: South, offered under the same name, is refused all the same."""
    server = served(MapServer([offered_map(NORTH, [IMAGE]),
                               offered_map(SOUTH, [TAKEN])]).holds(IMAGE, TAKEN))
    assert install(server) == 0
    assert main(["maps", "install", SOUTH, "--apply"]) == 1
    assert REFUSED in capsys.readouterr().err
    assert (device_root / "GARMIN" / "gmapprom7.img").read_bytes() == IMAGE[2]


def test_two_updates_under_one_name_do_not_replace_each_other(served, device_root, capsys):
    """`maps update` writes North, then South under the same name: South is refused in the same
    run, before the device tells anything new."""
    served(MapServer([offered_map(NORTH, [IMAGE], state=1),
                      offered_map(SOUTH, [TAKEN], state=1)]).holds(IMAGE, TAKEN))
    assert main(["maps", "update", "--apply"]) == 1
    assert REFUSED in capsys.readouterr().err
    assert (device_root / "GARMIN" / "gmapprom7.img").read_bytes() == IMAGE[2]


def test_a_name_listed_for_a_map_that_is_not_there_can_be_used(served, device_root):
    """The device lists gmapprom7.img for another map without a version and has no such file:
    nothing is replaced, so the map is installed there."""
    device_lists(device_root, (IMAGE[1], 0, 0, "Garmin", "gmapprom7.img"))
    server = served(MapServer([offered_map(SOUTH, [TAKEN])]).holds(TAKEN))
    assert main(["maps", "install", SOUTH, "--apply"]) == 0
    assert server.asked[-1] == "activate"
    assert (device_root / "GARMIN" / "GMAPPROM7.IMG").read_bytes() == TAKEN[2]


def test_an_old_file_under_another_part_number_is_replaced(served, device_root):
    """The server offers the map under a new part number, in the place of its old file, and names
    that one to remove: no other map has it, so the update is written."""
    old = ("Garmin/gmapprom7.img", "006-D8000-10", b"old")
    device_lists(device_root, (old[1], 26, 10, "Garmin", "gmapprom7.img"))
    (device_root / "GARMIN" / "gmapprom7.img").write_bytes(old[2])
    served(MapServer([offered_map(NORTH, [IMAGE], state=1, remove=[old])]).holds(IMAGE))
    assert main(["maps", "update", "--apply"]) == 0
    assert (device_root / "GARMIN" / "gmapprom7.img").read_bytes() == IMAGE[2]


SKI = "Made-up Ski"
NEW_SKI = ("Garmin/gmapprom4.img", "006-D7672-15", b"made-up slopes " * 30)
OLD_SKI = [("006-D7672-14", 26, 20, "Garmin", "gmapski.img"),
           ("006-D7672-14", 0, 0, "Garmin", "gmapprom2.img")]


@pytest.mark.parametrize("entries", [OLD_SKI, OLD_SKI[::-1]], ids=["version first", "last"])
def test_an_update_goes_over_the_old_version_the_device_lists(served, device_root, entries):
    """The device lists the old version of the map twice, once without a version, and the server
    names both files to remove: the update is written over the file that has a version."""
    device_lists(device_root, *entries)
    garmin = device_root / "GARMIN"
    (garmin / "gmapski.img").write_bytes(b"old slopes")
    offer = offered_map(SKI, [NEW_SKI], state=1,
                        remove=[(f"Garmin/{e[4]}", e[0]) for e in entries])
    served(MapServer([offer]).holds(NEW_SKI))
    assert main(["maps", "update", "--apply"]) == 0
    assert (garmin / "gmapski.img").read_bytes() == NEW_SKI[2]
    assert not (garmin / "gmapprom4.img").exists() and not (garmin / "gmapprom2.img").exists()


def test_a_newer_version_the_device_lists_is_not_written_over(served, device_root):
    """The device lists the file in a later version than the one offered: it is left, and the map
    goes under the name the server gives."""
    newer = ("Garmin/gmapsup6.img", "006-D2222-40", b"newer terrain")
    device_lists(device_root, (newer[1], 26, 40, "Garmin", "gmapsup6.img"))
    garmin = device_root / "GARMIN"
    (garmin / "gmapsup6.img").write_bytes(newer[2])
    server = served(MapServer([offered_map(NORTH, [IMAGE, SHARED])]).holds(IMAGE, SHARED))
    assert install(server) == 0
    assert (garmin / "gmapsup6.img").read_bytes() == newer[2]
    assert (garmin / "gmapdem1.img").read_bytes() == SHARED[2]


def test_an_update_written_over_the_old_file_is_not_offered_again(served, device_root, capsys):
    """The update has the name of the file it replaced. Until the device is unplugged the server
    still offers it: the size of the file on the device tells that it is written already."""
    old = (*ON_THE_DEVICE, b"old image")
    device_lists(device_root, (old[1], 26, 10, "Garmin", "gmapsup4.img"))
    (device_root / "GARMIN" / "gmapsup4.img").write_bytes(old[2])
    server = served(MapServer([offered_map(NORTH, [IMAGE], state=1, remove=[old])]).holds(IMAGE))
    assert main(["maps"]) == 0
    assert "2026.20 available" in capsys.readouterr().out
    assert main(["maps", "update", "--apply"]) == 0
    asked = list(server.asked)
    capsys.readouterr()
    assert main(["maps"]) == 0
    assert "will be loaded after the device is unplugged" in capsys.readouterr().out
    assert main(["maps", "update", "--apply"]) == 0
    assert "All installed maps are up to date." in capsys.readouterr().out
    assert server.asked == asked


def test_the_log_says_a_map_is_written_over_only_when_it_is(served, device_root, caplog):
    device_lists(device_root, (IMAGE[1], 26, 20, "Garmin", "gmapsup6.img"))
    server = served(MapServer([offered_map(NORTH, [IMAGE], state=1)]).holds(IMAGE))

    def said():
        return [r.getMessage() for r in caplog.records if "written over" in r.getMessage()]

    caplog.set_level("INFO")
    assert main(["maps"]) == 0
    assert main(["maps", "install", NORTH]) == 0  # a dry run
    assert said() == []
    assert install(server) == 0
    over = "is written over the map on the device: gmapprom7.img -> gmapsup6.img"
    assert said() == [f"maps: {NORTH} {over}"]
