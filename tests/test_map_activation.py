"""The activation of a map on Garmin's server, as the user comes to it: `openexpress maps
install` and `maps update` on a made-up watch in a folder, with a made-up map service and file
server (fakes.MapServer). Every map, part number and code is made up."""
import pytest
from fakes import MapServer, offered_map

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
