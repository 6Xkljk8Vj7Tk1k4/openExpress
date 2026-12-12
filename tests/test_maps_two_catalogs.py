"""Garmin's map service answers from an older and a newer catalog by turns: `openexpress maps`
keeps the answer it got for an hour, whatever is asked meanwhile, so that its list stands still,
as Garmin Express does. On a made-up watch in a folder, with a made-up map service
(fakes.MapServer). Every map, part number and version is made up."""
from datetime import timedelta

import pytest
from fakes import MapServer, offered_map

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
