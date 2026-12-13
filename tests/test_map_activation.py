"""The activation of a map on Garmin's server, as the user comes to it: `openexpress maps
install` and `maps update` on a made-up watch in a folder, with a made-up map service and file
server (fakes.MapServer). Every map, part number and code is made up."""
import logging

import pytest
import requests
from fakes import MapServer, map_pauses, offered_map

from openexpress import answers
from openexpress.cli import main

IMAGE = ("Garmin/D9001020A.img", "006-D9001-20", b"made-up image " * 40)
NAMES = ("Garmin/D9001020B.typ", "006-D9001-20", b"made-up names")
NORTH = "Made-up North"


@pytest.fixture
def served(monkeypatch, xdg):
    """served(server): the command line asks `server`, and is set up to download maps."""
    from openexpress import connect, settings

    def serve(server):
        monkeypatch.setattr(connect, "user_agent_session", lambda: server)
        settings.save_consumer(settings.Consumer("made-up-key", "made-up-secret", "madeupsalt"))
        return server

    return serve


# --- what the request says ----------------------------------------------------------------------


@pytest.mark.parametrize("from_disk", [False, True], ids=["asked-now", "from-disk"])
def test_an_activation_names_the_map_in_garmin_express_s_three_fields(served, device_root, capsys,
                                                                      from_disk):
    """The region, the image and the code of the map as the map check gave them, under the names
    Garmin Express sends; also when the map check was answered from the disk, where its names are
    in lower case."""
    server = served(MapServer([offered_map(NORTH, [IMAGE, NAMES])]).holds(IMAGE, NAMES))
    if from_disk:
        assert main(["--path", str(device_root), "maps", "--all"]) == 0
        answers.ANSWERS.clear()  # the next command is another process
        assert server.asked == ["maps"]
    assert main(["--path", str(device_root), "maps", "install", NORTH, "--apply"]) == 0
    assert server.asked.count("maps") == 1
    (body,) = server.activated
    assert body["installedMaps"] == [{"regionPartNumber": "region of Made-up North",
                                      "mapImagePartNumber": "006-D9001-20",
                                      "activationRequestCode": "code of Made-up North"}]
    assert body["garminDeviceXml"] == (device_root / "GARMIN/GarminDevice.xml").read_text()
    assert (device_root / "GARMIN" / "UNLOCK.gma").read_bytes() == b"UNLOCK"


def test_an_activation_leaves_out_an_empty_field_and_any_other(served, device_root, capsys):
    offer = offered_map(NORTH, [IMAGE])
    offer["installOptions"][0]["identifier"].update(activationRequestCode=None, somethingElse="x")
    server = served(MapServer([offer]).holds(IMAGE))
    assert main(["--path", str(device_root), "maps", "install", NORTH, "--apply"]) == 0
    (body,) = server.activated
    assert body["installedMaps"] == [{"regionPartNumber": "region of Made-up North",
                                      "mapImagePartNumber": "006-D9001-20"}]


# --- a server that fails ------------------------------------------------------------------------


NOT_ACTIVATED = ("Garmin's server did not activate the map ({}). Nothing on the device was changed, "
                 "and what was downloaded is kept. Try again later.")


def _files(root) -> dict:
    return {str(p.relative_to(root)): p.read_bytes() for p in sorted(root.rglob("*"))
            if p.is_file()}


def _install(root) -> int:
    return main(["--path", str(root), "maps", "install", NORTH, "--apply"])


def test_an_activation_that_fails_twice_is_tried_again_and_the_map_installed(
        served, device_root, monkeypatch, capsys, caplog):
    """As Garmin Express: after a pause of 5 seconds, whatever the server said; the user is told
    nothing of it, the log has a line of each."""
    pauses = map_pauses(monkeypatch)
    server = served(MapServer([offered_map(NORTH, [IMAGE, NAMES])],
                              activations=[500, 500, None]).holds(IMAGE, NAMES))
    with caplog.at_level(logging.INFO, logger="openexpress.maps"):
        assert _install(device_root) == 0
    assert len(server.activated) == 3 and pauses == [5, 5]
    assert server.activated[0] == server.activated[1] == server.activated[2]
    for path, _part, data in (IMAGE, NAMES):
        assert (device_root / path.replace("Garmin", "GARMIN")).read_bytes() == data
    said = capsys.readouterr()
    assert said.err.strip() == "" and "Unlock files written: 1" in said.out
    tries = [m for m in caplog.messages if "the activation of" in m]
    assert tries == [f"map install: the activation of Made-up North 2026.20 failed (try {n} of 4): "
                     "ApiError, HTTP 500" for n in (1, 2)]


@pytest.mark.parametrize("answer, why", [
    (500, "Map activation: server error (HTTP 500)"),
    (404, "Map activation: HTTP 404"),
    (401, "Map activation: the sign-in has expired (HTTP 401). Sign in again."),
    (b"not JSON", ("Map activation: Garmin's server gave an answer openExpress does not understand; "
                   "try again later")),
    (requests.ConnectionError("made up"), "Map activation: network error (no connection)"),
], ids=["500", "404", "401", "not-read", "no-network"])
def test_an_activation_that_always_fails_is_tried_four_times_and_changes_nothing(
        served, device_root, monkeypatch, capsys, answer, why):
    """Asked once the first file, the smallest, is here: the others are not downloaded, nothing
    on the device changes, and the one here stays for the next install."""
    pauses = map_pauses(monkeypatch)
    server = served(MapServer([offered_map(NORTH, [IMAGE, NAMES])],
                              activations=[answer]).holds(IMAGE, NAMES))
    before = _files(device_root)
    assert _install(device_root) == 1
    assert server.asked == ["maps", "get D9001020B.typ", *["activate"] * 4]
    assert pauses == [5, 5, 5]
    assert _files(device_root) == before
    assert capsys.readouterr().err.splitlines()[-1] == f"Error: {NOT_ACTIVATED.format(why)}"
    server.activations = [None]
    server.asked.clear()
    assert _install(device_root) == 0
    assert server.asked == ["activate", "get D9001020A.img"]


def test_an_activation_that_fails_is_said_in_polish(served, device_root, monkeypatch, capsys):
    map_pauses(monkeypatch)
    served(MapServer([offered_map(NORTH, [IMAGE])], activations=[500]).holds(IMAGE))
    assert main(["--lang", "pl", "--path", str(device_root), "maps", "install", NORTH,
                 "--apply"]) == 1
    assert capsys.readouterr().err.splitlines()[-1] == (
        "Błąd: Serwer Garmina nie aktywował mapy (Aktywacja mapy: błąd serwera (HTTP 500)). Na "
        "urządzeniu nic się nie zmieniło, a to, co pobrano, zostaje. Spróbuj ponownie później.")


def test_ctrl_c_in_the_pause_between_two_tries_stops_at_once(served, device_root, monkeypatch,
                                                             capsys):
    pauses = map_pauses(monkeypatch, stopped_by=KeyboardInterrupt())
    server = served(MapServer([offered_map(NORTH, [IMAGE, NAMES])],
                              activations=[500]).holds(IMAGE, NAMES))
    before = _files(device_root)
    assert _install(device_root) == 130
    assert len(server.activated) == 1 and pauses == [5]
    assert _files(device_root) == before


def test_an_activation_without_an_unlock_file_is_not_tried_again(served, device_root, monkeypatch,
                                                                 capsys):
    pauses = map_pauses(monkeypatch)
    server = served(MapServer([offered_map(NORTH, [IMAGE])],
                              activations=[b'{"unlocks": []}']).holds(IMAGE))
    assert _install(device_root) == 0
    assert len(server.activated) == 1 and pauses == []


# --- several maps: `maps update` ------------------------------------------------------------------

SOUTH = "Made-up South"
NORTH_OLD = ("Garmin/D9001019A.img", "006-D9001-19", b"old image " * 30)
SOUTH_OLD = ("Garmin/D9003019A.img", "006-D9003-19", b"old south " * 30)
SOUTH_IMAGE = ("Garmin/D9003020A.img", "006-D9003-20", b"new south " * 60)


@pytest.fixture
def two_updates(served, device_root):
    """The server of two maps on the device, each with an update: North, then South."""
    for path, _part, data in (NORTH_OLD, SOUTH_OLD):
        (device_root / path.replace("Garmin", "GARMIN")).write_bytes(data)
    return served(MapServer([
        offered_map(NORTH, [IMAGE, NAMES], state=1, remove=[NORTH_OLD[0]]),
        offered_map(SOUTH, [SOUTH_IMAGE], state=1, remove=[SOUTH_OLD[0]])]).holds(
            IMAGE, NAMES, SOUTH_IMAGE))


def _update(root) -> int:
    return main(["--path", str(root), "maps", "update", "--apply"])


def test_an_update_of_every_map_goes_on_after_one_that_is_not_activated(
        two_updates, device_root, monkeypatch, capsys):
    """As in Garmin Express: the map that is not activated stays as it was, its error is said, the
    next map is updated; the exit code says not all went well."""
    map_pauses(monkeypatch)
    two_updates.activations = [500, 500, 500, 500, None]
    assert _update(device_root) == 1
    garmin = device_root / "GARMIN"
    assert (garmin / "D9001019A.img").read_bytes() == NORTH_OLD[2]
    assert not (garmin / "D9001020A.img").exists() and not (garmin / "D9001020B.typ").exists()
    assert (garmin / "D9003020A.img").read_bytes() == SOUTH_IMAGE[2]
    assert not (garmin / "D9003019A.img").exists()
    said = capsys.readouterr()
    assert said.err.splitlines() == [
        "Error: " + NOT_ACTIVATED.format("Map activation: server error (HTTP 500)")]
    assert said.out.count("The map will be loaded after the device is unplugged.") == 1
    assert two_updates.asked == ["maps", "get D9001020B.typ", *["activate"] * 4,
                                 "get D9003020A.img", "activate"]


def test_an_update_of_every_map_stops_at_any_other_error(two_updates, device_root, monkeypatch,
                                                         capsys):
    map_pauses(monkeypatch)
    two_updates.files["D9001020A.img"] = requests.ConnectionError("made up")
    before = _files(device_root)
    assert _update(device_root) == 1
    assert "Could not download the file" in capsys.readouterr().err
    assert _files(device_root) == before and "get D9003020A.img" not in two_updates.asked


def test_an_update_of_every_map_that_goes_well_has_the_exit_code_0(two_updates, device_root):
    assert _update(device_root) == 0
    assert two_updates.asked == ["maps", "get D9001020B.typ", "activate", "get D9001020A.img",
                                 "get D9003020A.img", "activate"]
