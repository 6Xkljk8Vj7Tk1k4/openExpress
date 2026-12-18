"""The old files of Garmin's maps that several of them shared: a file goes with the update (or the
removal) of the last map that needs it, though Garmin's server goes on naming it among the files
to remove of the maps that no longer have it. Through `openexpress maps …` on a made-up watch in a
folder, with a made-up map service (fakes.MapServer). Every file, part number and size is made up."""
from datetime import timedelta

import pytest
from fakes import MapServer, listed_files, map_pauses, offered_map, on_the_device, xml_with

from openexpress import answers
from openexpress.cli import main

REGIONS = {"Made-up West": 1, "Made-up Centre": 2, "Made-up East": 3}
WEST, CENTRE, EAST = REGIONS
# The terrain the old versions share; the new ones have none.
TERRAIN = ("Garmin/D9005011A.img", "006-D9005-11", b"terrain of three maps " * 20)
NAMES_OLD = ("Garmin/DA900000.sid", "006-DA900-00", b"names of three maps, old " * 4)
NAMES_NEW = (*NAMES_OLD[:2], b"names of three maps, the new ones " * 5)


def _image(name: str, end: int) -> tuple[str, str, bytes]:
    n = REGIONS[name]
    return (f"Garmin/D901{n}0{end}A.img", f"006-D901{n}-{end}", f"{name} {end} ".encode() * 40)


def _unlock(name: str, end: int) -> str:
    return _image(name, end)[0].replace(".img", ".gma")


def _there(root, *files) -> None:
    for path, _part, data in files:
        (root / path.replace("Garmin", "GARMIN")).write_bytes(data)


def _outdated(name: str, root) -> dict:
    """`name` on the device in its old version, as the server offers the new one."""
    _there(root, _image(name, 19), TERRAIN, (_unlock(name, 19), "", b"unlock"))
    return offered_map(name, [_image(name, 20), NAMES_NEW], state=1, remove=[
        _image(name, 19)[0], NAMES_OLD[0], TERRAIN[0], _unlock(name, 19)])


def _current(name: str, root, *files) -> dict:
    """`name` on the device in its new version (with `files` too): the server names the old
    terrain among the files to remove all the same."""
    _there(root, _image(name, 20), NAMES_NEW, TERRAIN, (_unlock(name, 20), "", b"unlock"))
    out = offered_map(name, [_image(name, 20), NAMES_NEW, *files], state=1, remove=[
        _image(name, 20)[0], NAMES_NEW[0], TERRAIN[0], _unlock(name, 20)])
    out["isReinstall"] = True
    return out


@pytest.fixture
def maps_command(monkeypatch, xdg, device_root, capsys):
    """maps_command(catalog, *command, old_files): `openexpress maps …` on the watch, the server
    answering `catalog` and naming `old_files` to remove apart from the maps: its exit code and
    what it printed."""
    from openexpress import connect, settings

    _there(device_root, NAMES_OLD)
    on_the_device(monkeypatch, device_root)

    def command(catalog, *more, activations=(None,), old_files=()) -> tuple[int, str]:
        server = MapServer(catalog, activations=activations, old_files=old_files).holds(
            *(_image(name, 20) for name in REGIONS), NAMES_NEW, TERRAIN)
        monkeypatch.setattr(connect, "user_agent_session", lambda: server)
        settings.save_consumer(settings.Consumer("made-up-key", "made-up-secret", "madeupsalt"))
        answers.ANSWERS.clear()
        capsys.readouterr()
        code = main(["maps", *more])
        return code, capsys.readouterr().out

    return command


def _on_device(root, file) -> bool:
    return (root / file[0].replace("Garmin", "GARMIN")).exists()


def test_the_last_map_updated_takes_the_old_file_they_shared_with_it(maps_command, device_root):
    """The others updated and taken in by the device before: their new version has no such file,
    which is what counts, not that the server names it."""
    catalog = [_current(WEST, device_root), _current(CENTRE, device_root),
               _outdated(EAST, device_root)]
    code, plan = maps_command(catalog, "update")
    assert code == 0 and f"  - {TERRAIN[0]}" in plan and _on_device(device_root, TERRAIN)
    assert maps_command(catalog, "update", "--apply")[0] == 0
    assert not _on_device(device_root, TERRAIN) and not _on_device(device_root, _image(EAST, 19))
    for file in (*(_image(name, 20) for name in REGIONS), NAMES_NEW):
        assert (device_root / file[0].replace("Garmin", "GARMIN")).read_bytes() == file[2]


def test_one_update_of_every_map_takes_the_old_file_with_the_last(maps_command, device_root):
    """Written one after the other, none taken in by the device yet."""
    catalog = [_outdated(name, device_root) for name in REGIONS]
    code, out = maps_command(catalog, "update", "--apply")
    assert code == 0 and out.count("The map will be loaded after the device is unplugged.") == 3
    assert not _on_device(device_root, TERRAIN)
    assert (device_root / "GARMIN" / "DA900000.sid").read_bytes() == NAMES_NEW[2]


def _incomplete(name, root) -> dict:
    return {**_outdated(name, root), "installationState": 2}


def _newer(name, root) -> dict:
    return {**_outdated(name, root), "installationState": 3}


def _current_with_the_terrain(name, root) -> dict:
    return _current(name, root, TERRAIN)


@pytest.mark.parametrize("other", [_outdated, _incomplete, _newer, _current_with_the_terrain])
def test_the_file_stays_while_another_map_needs_it(maps_command, device_root, other):
    """A map not updated yet, one partly there, one newer than the server knows, and one whose
    version on the device does have the file."""
    catalog = [_current(WEST, device_root), other(CENTRE, device_root),
               _outdated(EAST, device_root)]
    assert maps_command(catalog, "install", EAST, "--apply")[0] == 0
    assert not _on_device(device_root, _image(EAST, 19))
    assert (device_root / "GARMIN" / "D9005011A.img").read_bytes() == TERRAIN[2]


def test_the_file_stays_when_the_last_map_is_not_activated(maps_command, device_root, monkeypatch):
    map_pauses(monkeypatch)
    catalog = [_current(WEST, device_root), _outdated(EAST, device_root)]
    assert maps_command(catalog, "update", "--apply", activations=[500])[0] == 1
    assert _on_device(device_root, TERRAIN) and _on_device(device_root, _image(EAST, 19))


def test_a_removed_map_takes_the_file_no_other_map_needs_and_waits(maps_command, device_root):
    """The file the others do have stays; the map is then gone once the device is unplugged."""
    catalog = [_current(WEST, device_root), _current(EAST, device_root)]
    code, plan = maps_command(catalog, "remove", WEST)
    assert code == 0 and f"  - {TERRAIN[0]}" in plan and NAMES_NEW[0] not in plan
    assert maps_command(catalog, "remove", WEST, "--apply")[0] == 0
    assert not _on_device(device_root, TERRAIN) and not _on_device(device_root, _image(WEST, 20))
    assert _on_device(device_root, NAMES_NEW) and _on_device(device_root, _image(EAST, 20))
    lines = {line.split("  ")[1]: line for line in maps_command(catalog)[1].splitlines()
             if line.startswith("  Made-up")}
    assert lines[WEST].endswith("will be removed after the device is unplugged")
    assert lines[EAST].endswith("up to date")


def test_a_map_removed_before_waits_though_the_old_file_is_still_there(maps_command, device_root):
    """Removed by a program that left the shared file: it is none of the map's own."""
    catalog = [_current(WEST, device_root), _current(EAST, device_root)]
    (device_root / "GARMIN" / "D9011020A.img").unlink()
    (device_root / "GARMIN" / "D9011020A.gma").unlink()
    (line,) = [x for x in maps_command(catalog)[1].splitlines() if WEST in x]
    assert line.endswith("will be removed after the device is unplugged")


# --- the old files left behind before -------------------------------------------------------------

NONE = "No old map files to remove."
ADDRESSES = ("Garmin/D9006019A.img", "006-D9006-19", b"addresses of three maps " * 30)


def _all_current(root) -> list[dict]:
    _there(root, ADDRESSES)
    return [_current(name, root) for name in REGIONS]


def test_the_old_files_no_map_uses_are_listed_and_removed_when_asked(maps_command, device_root):
    """Garmin's server names them apart from its maps. `openexpress maps` says how much they take;
    the cleanup lists them, and removes them with --apply alone."""
    catalog, old = _all_current(device_root), [TERRAIN, ADDRESSES]
    size = sum(len(data) for _path, _part, data in old)
    _code, out = maps_command(catalog, old_files=old)
    assert (f"Old map files no map on the device uses: {size / 1000:.1f} kB "
            "(openexpress maps cleanup)") in out.splitlines()
    code, plan = maps_command(catalog, "cleanup", old_files=old)
    assert code == 0 and plan.splitlines() == [
        "Old files Garmin asks to remove:", f"  - {TERRAIN[0]}  ({len(TERRAIN[2])} B)",
        f"  - {ADDRESSES[0]}  ({len(ADDRESSES[2])} B)",
        "Dry run: nothing was changed. Add --apply."]
    assert _on_device(device_root, TERRAIN) and _on_device(device_root, ADDRESSES)
    code, out = maps_command(catalog, "cleanup", "--apply", old_files=old)
    assert code == 0 and out.splitlines()[-1] == "Removed 2 files."
    assert not _on_device(device_root, TERRAIN) and not _on_device(device_root, ADDRESSES)
    for file in (*(_image(name, 20) for name in REGIONS), NAMES_NEW):
        assert _on_device(device_root, file)
    assert maps_command(catalog, "cleanup", "--apply", old_files=old) == (0, NONE + "\n")
    assert "Old map files" not in maps_command(catalog, old_files=old)[1]


def test_a_file_named_among_those_of_a_map_alone_is_not_taken_for_one_left_behind(maps_command,
                                                                                  device_root):
    catalog = _all_current(device_root)
    assert maps_command(catalog, "cleanup", "--apply") == (0, NONE + "\n")
    assert _on_device(device_root, TERRAIN)


def _another_size(catalog, root):
    _there(root, (*TERRAIN[:2], b"another file of that name"))
    return catalog


def _needed_by_an_outdated_map(catalog, root):
    return [*catalog[:2], _outdated(EAST, root)]


def _with_state(state):
    return lambda catalog, root: [*catalog[:2], {**catalog[2], "installationState": state,
                                                 "filesToRemove": []}]


def _waiting(catalog, root):
    """One map written and not taken in yet: the server still has it as not installed."""
    return [*catalog[:2], {**catalog[2], "installationState": 0, "isReinstall": False}]


def _not_in_the_answer(catalog, root):
    image = ("Garmin/D9007017A.img", "006-D9007-17", b"a map the answer does not name " * 9)
    _there(root, image, ("Garmin/D9007017A.gma", "", b"unlock"))
    xml_with(root, listed_files(image))
    return catalog


def _a_map_nobody_names(catalog, root):
    """Nor GarminDevice.xml: a watch leaves files out of it for a while."""
    _there(root, ("Garmin/D9007017A.img", "", b"image"), ("Garmin/D9007017A.gma", "", b"unlock"))
    return catalog


@pytest.mark.parametrize("change", [
    _another_size, _needed_by_an_outdated_map, _with_state(2), _with_state(3), _waiting,
    _not_in_the_answer, _a_map_nobody_names],
    ids=["another-size", "needed", "incomplete", "newer", "waiting", "not-in-the-answer",
         "not-in-GarminDevice.xml"])
def test_nothing_is_taken_for_left_behind_while_it_may_be_used(maps_command, device_root, change):
    """The file in another size, a map that needs it, and any map on the device that the answer does
    not know in its version there: nothing is offered, and nothing removed."""
    catalog = change(_all_current(device_root), device_root)
    assert maps_command(catalog, "cleanup", "--apply", old_files=[TERRAIN]) == (0, NONE + "\n")
    assert _on_device(device_root, TERRAIN)


@pytest.mark.parametrize("path", ["GARMIN/GarminDevice.xml", "Garmin/Activity/D9005011A.img",
                                  "Garmin/../D9005011A.img", "Garmin/notes.txt"])
def test_only_a_map_file_in_a_folder_of_the_maps_is_taken(maps_command, device_root, path):
    """Whatever the server names."""
    there = device_root / path.replace("Garmin/", "GARMIN/", 1)
    if not there.exists():
        there.parent.mkdir(parents=True, exist_ok=True)
        there.write_bytes(b"not of a map")
    before = there.read_bytes()
    catalog = _all_current(device_root)
    assert maps_command(catalog, "cleanup", "--apply",
                        old_files=[(path, "006-D9005-11", before)]) == (0, NONE + "\n")
    assert there.read_bytes() == before


def test_the_log_names_the_files_left_behind_and_why_others_stay(maps_command, device_root,
                                                                 caplog, clock):
    from openexpress import applog

    def asked(answer, *more):
        maps_command(answer, *more, old_files=[TERRAIN])
        clock.current += timedelta(hours=2)  # the answer kept is then too old: asked anew

    catalog = _all_current(device_root)
    with caplog.at_level("INFO", logger="openexpress.maps"):
        asked(catalog, "cleanup", "--apply")
        for path in (_image(EAST, 20)[0], _unlock(EAST, 20)):
            (device_root / path.replace("Garmin", "GARMIN")).unlink()
        asked([*catalog[:2], _outdated(EAST, device_root)])
        for path in (_image(EAST, 19)[0], _unlock(EAST, 19)):
            (device_root / path.replace("Garmin", "GARMIN")).unlink()
        asked([*catalog[:2], {**_current(EAST, device_root), "installationState": 3}])
    said = [applog.redact(m) for m in caplog.messages if "old file" in m]
    size = applog.size(len(TERRAIN[2]))
    assert said == [
        f"maps: old files left behind: D9005_011A.img ({size})",
        "maps: old file left behind removed: D9005_011A.img",
        ("maps: 1 old files on Garmin's list, none left behind (a map needs it, or it is not there "
         "as listed)"),
        (f"maps: 1 old files on Garmin's list, not offered: {EAST} is not known in its version "
         "on the device")]
