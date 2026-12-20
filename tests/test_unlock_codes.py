"""On the tested fēnix 6S Pro Solar the authentication warning stopped after the
activation codes were written beside their map files. All test data is made up."""
import json

import pytest
from fakes import MapServer, offered_map
from test_map_names import declare_maps, device_lists, install
from test_map_names import served as served

from openexpress.cli import main

NORTH = "Made-up North"
IMAGE = ("Garmin/gmapprom7.img", "006-D9001-43", b"made-up image " * 40)
TERRAIN = ("Garmin/gmapdem1.img", "006-D2222-30", b"made-up terrain " * 30)
# The file of the same map on the device in an older version: a map written over it takes its
# name, and the unlock files take the name of the path written to.
OLDER = ("Garmin/gmapsup4.img", "006-D9001-20")
CODE = "MADEUPCODEMADEUPCODEMADEUP1"


def activation(*codes):
    """The answer of an activation with one unlock of a map and the codes given with it: each
    code with the part numbers of the files of the map it unlocks."""
    unlock = {"filename": "Garmin/gmapprom7.gma", "gma": "VU5MT0NL"}
    if codes:
        unlock["codes"] = [{"code": code, "partnumbers": [number]} for number, code in codes]
    return json.dumps({"unlocks": [unlock]})


def test_a_code_is_written_beside_the_file_it_unlocks(served, device_root):
    """The activation gives a code with the part number of the map's file: the code goes under
    that file's name, so the device can authenticate the map it was written to."""
    server = served(MapServer([offered_map(NORTH, [IMAGE], state=1)],
                              activations=[activation(
                                  ("006-D9001-43", CODE)).encode()]).holds(IMAGE))
    assert install(server) == 0
    garmin = device_root / "GARMIN"
    assert (garmin / "gmapprom7.unl").read_bytes() == CODE.encode()
    assert (garmin / "gmapprom7.gma").read_bytes() == b"UNLOCK"


def test_a_code_takes_the_name_of_the_file_written_over(served, device_root):
    """A map written over the file of an older version takes that file's name, and its code the
    name of the path written to, the unlock named after that path."""
    server = served(MapServer([offered_map(NORTH, [IMAGE], state=1, remove=[OLDER])],
                              activations=[activation(
                                  ("006-D9001-43", CODE)).encode()]).holds(IMAGE))
    assert install(server) == 0
    garmin = device_root / "GARMIN"
    assert (garmin / "gmapsup4.unl").read_bytes() == CODE.encode()
    assert not (garmin / "gmapprom7.unl").exists()


def test_every_file_of_a_map_has_its_own_code(served, device_root):
    """A map of two files is unlocked by a code of each of its files, by their part numbers:
    the device authenticates every file of the map, and one code for one file leaves the other
    without one."""
    offer = offered_map(NORTH, [IMAGE, TERRAIN], state=1)
    answer = activation(("006-D9001-43", CODE), ("006-D2222-30", "MADEUPCODE2"))
    server = served(MapServer([offer], activations=[answer.encode()]).holds(IMAGE, TERRAIN))
    assert install(server) == 0
    garmin = device_root / "GARMIN"
    assert (garmin / "gmapprom7.unl").read_bytes() == CODE.encode()
    assert (garmin / "gmapdem1.unl").read_bytes() == b"MADEUPCODE2"


def test_a_code_of_no_file_of_the_map_is_left_out(served, device_root):
    """A code whose part number is no file of this map has no file to go beside: nothing is
    written for it, rather than a file of its own beside the map."""
    other = ("006-E1111-11", "MADEUPCODE3MADEUPCODE3MADEU")
    server = served(MapServer([offered_map(NORTH, [IMAGE], state=1)],
                              activations=[activation(*[other]).encode()]).holds(IMAGE))
    assert install(server) == 0
    garmin = device_root / "GARMIN"
    assert not list(garmin.glob("*.unl"))
    assert (garmin / "gmapprom7.gma").read_bytes() == b"UNLOCK"


def test_a_map_without_codes_keeps_its_unlock_file_only(served, device_root):
    """A map whose activation gives no code (the base maps, as far as the server's answers
    show) is written as it always was: the map and its unlock file, nothing else."""
    server = served(MapServer([offered_map(NORTH, [IMAGE], state=1)],
                              activations=[activation().encode()]).holds(IMAGE))
    assert install(server) == 0
    garmin = device_root / "GARMIN"
    assert (garmin / "gmapprom7.gma").read_bytes() == b"UNLOCK"
    assert not list(garmin.glob("*.unl"))


@pytest.mark.parametrize("family", ["PreProgrammedMaps", "PreProgrammedMaps4"])
def test_the_device_says_where_a_map_with_its_code_goes(served, device_root, family):
    declare_maps(device_root, family, only=True)
    device_lists(device_root, (IMAGE[1], 26, 20, "Garmin", "gmapsup6.img"))
    answer = activation((IMAGE[1], CODE))
    server = served(MapServer([offered_map(NORTH, [IMAGE])],
                              activations=[answer.encode()]).holds(IMAGE), kind="universalDETECT")
    assert install(server) == 0
    garmin = device_root / "GARMIN"
    assert (garmin / "gmapsup6.img").read_bytes() == IMAGE[2]
    assert (garmin / "gmapsup6.gma").read_bytes() == b"UNLOCK"
    assert (garmin / "gmapsup6.unl").read_bytes() == CODE.encode()
    assert not list(garmin.glob("gmapprom7.*"))


def test_a_code_the_answer_repeats_is_written_once(served, device_root, capsys):
    """The answer may give the same code twice, with the unlock and on its own: one code is one
    file, and the count of the unlock files says so."""
    answer = {"unlocks": [{"filename": "Garmin/gmapprom7.gma", "gma": "VU5MT0NL", "codes": [
        {"code": CODE, "partnumbers": ["006-D9001-43"]}]}],
        "codes": [{"code": CODE, "partnumbers": ["006-D9001-43"]}]}
    server = served(MapServer([offered_map(NORTH, [IMAGE], state=1)],
                              activations=[json.dumps(answer).encode()]).holds(IMAGE))
    assert install(server) == 0
    assert (device_root / "GARMIN" / "gmapprom7.unl").read_bytes() == CODE.encode()
    assert "Unlock files written: 2" in capsys.readouterr().out


def test_a_code_on_its_own_in_the_answer_is_written(served, device_root):
    """Codes of their own in the answer, not with an unlock: they unlock the map the same way."""
    answer = {"codes": [{"code": CODE, "partnumbers": ["006-D9001-43"]}]}
    server = served(MapServer([offered_map(NORTH, [IMAGE], state=1)],
                              activations=[json.dumps(answer).encode()]).holds(IMAGE))
    assert install(server) == 0
    assert (device_root / "GARMIN" / "gmapprom7.unl").read_bytes() == CODE.encode()


def test_an_unlock_that_is_no_file_of_the_map_is_said(served, device_root, caplog):
    """An unlock whose name is no file of the map cannot take the name of the file an install
    writes to: it stays under the name the answer gives, and the log says so, naming the map."""
    unlock = {"filename": "Garmin/UNLOCK.gma", "gma": "VU5MT0NL",
              "codes": [{"code": CODE, "partnumbers": ["006-D9001-43"]}]}
    server = served(MapServer([offered_map(NORTH, [IMAGE], state=1)],
                              activations=[json.dumps({"unlocks": [unlock]}).encode()])
                    .holds(IMAGE))
    device_lists(device_root, ("006-D9001-43", 26, 20, "Garmin", "gmapsup6.img"))
    assert install(server) == 0
    assert (device_root / "GARMIN" / "gmapsup6.unl").read_bytes() == CODE.encode()
    said = [line for line in caplog.text.splitlines() if "no file of it" in line]
    assert said, "the log does not say it"
    assert NORTH in said[0] and "UNLOCK.gma" in said[0], said


@pytest.mark.parametrize("kind, types", [
    ("Universal", ("PreProgrammedMaps",)),
    ("UniversalDetect", ("PreProgrammedNamedMaps",)),
    ("UniversalDetect", ("PreProgrammedMaps", "PreProgrammedNamedMaps")),
    (None, ("PreProgrammedMaps",)),  # --path has no unit-info
])
@pytest.mark.parametrize("listed", [True, False], ids=["device-list", "older-file"])
def test_other_devices_keep_the_server_names_and_only_the_gma(
        served, device_root, kind, types, listed):
    declare_maps(device_root, *types, only=True)
    if listed:
        device_lists(device_root, (IMAGE[1], 26, 20, "Garmin", "gmapsup6.img"))
    offer = offered_map(NORTH, [IMAGE], remove=[OLDER])
    answer = activation((IMAGE[1], CODE))
    server = served(MapServer([offer], activations=[answer.encode()]).holds(IMAGE), kind=kind)
    if kind is None:
        # A folder given with --path is only checked: no unit-info is asked, so nothing of a
        # device is taken, and no file of the map is written there at all.
        before = sorted(p.name for p in (device_root / "GARMIN").iterdir())
        assert main(["--path", str(device_root), "maps", "install", NORTH, "--apply"]) == 1
        assert not any("unit-info/" in url for url in server.sent_to)
        assert sorted(p.name for p in (device_root / "GARMIN").iterdir()) == before
        return
    assert install(server) == 0
    garmin = device_root / "GARMIN"
    assert (garmin / "gmapprom7.img").read_bytes() == IMAGE[2]
    assert (garmin / "gmapprom7.gma").read_bytes() == b"UNLOCK"
    assert not list(garmin.glob("gmapsup[46].*"))
    assert not list(garmin.glob("*.unl"))


@pytest.mark.parametrize("filename", ["gmapdem1.img", "slot.img"])
def test_a_file_kept_for_a_newer_map_gets_no_code(served, device_root, filename):
    garmin = device_root / "GARMIN"
    device_lists(device_root, (TERRAIN[1], 1, 0, "Garmin", filename))
    (garmin / filename).write_bytes(b"newer terrain")
    current = offered_map(NORTH, [IMAGE, TERRAIN])
    newer = offered_map("Made-up South", [TERRAIN], state=3)
    answer = activation((IMAGE[1], CODE), (TERRAIN[1], "MADEUPCODE2"))
    server = served(MapServer([current, newer], activations=[answer.encode()]).holds(IMAGE))
    assert install(server) == 0
    assert (garmin / "gmapprom7.unl").read_bytes() == CODE.encode()
    assert (garmin / filename).read_bytes() == b"newer terrain"
    assert not (garmin / filename).with_suffix(".unl").exists()


@pytest.mark.parametrize("there", [True, False], ids=["code there", "code taken in"])
def test_removing_a_map_removes_its_code(served, device_root, capsys, there):
    """The code still beside the map goes with it, and the code of another map stays; a code the
    device has taken in is not named among the files."""
    garmin = device_root / "GARMIN"
    device_lists(device_root, (IMAGE[1], 26, 20, "Garmin", "gmapsup6.img"))
    for name in ("gmapsup6.img", "gmapsup6.gma", "gmapprom1.unl", *(["gmapsup6.unl"] * there)):
        (garmin / name).write_bytes(b"made up")
    served(MapServer([offered_map(NORTH, [IMAGE], state=1, remove=[
        ("Garmin/gmapsup6.img", IMAGE[1]), "Garmin/gmapsup6.gma"])]))
    assert main(["maps", "remove", NORTH, "--apply"]) == 0
    assert ("Garmin/gmapsup6.unl" in capsys.readouterr().out) is there
    assert [p.name for p in garmin.glob("gmap*")] == ["gmapprom1.unl"]
