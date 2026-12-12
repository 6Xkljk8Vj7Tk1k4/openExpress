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


@pytest.mark.parametrize("answer, said", [
    (500, "Error: Map activation: server error (HTTP 500)"),
    (404, "Server error: Map activation: HTTP 404"),
    (401, "Error: Map activation: the sign-in has expired (HTTP 401). Sign in again."),
    (b"not JSON", "Server error: Map activation: Garmin's server gave an answer openExpress"),
    (requests.ConnectionError("made up"), "Network error: could not reach the Garmin server ("),
], ids=["500", "404", "401", "not-read", "no-network"])
def test_an_activation_that_always_fails_is_tried_four_times_and_changes_nothing(
        served, device_root, monkeypatch, capsys, answer, said):
    pauses = map_pauses(monkeypatch)
    server = served(MapServer([offered_map(NORTH, [IMAGE, NAMES])],
                              activations=[answer]).holds(IMAGE, NAMES))
    before = _files(device_root)
    assert _install(device_root) == 1
    assert len(server.activated) == 4 and pauses == [5, 5, 5]
    assert _files(device_root) == before
    assert said in capsys.readouterr().err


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
