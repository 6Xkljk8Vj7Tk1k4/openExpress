"""Each Garmin service gets the headers Garmin Express sends: OMT (updates, maps, upload
configuration) the Garmin-Client-* headers and the language as "de-DE" in
Garmin-Client-LocaleCode and Accept-Language, no X-garmin-client-id; the Connect API
Garmin-Client-* with X-garmin-client-id, no language; the Connect IQ Store X-garmin-client-id
only; all a User-Agent naming openExpress. The session ID of OMT is not that of the Connect API,
and the store, an upload and a download carry none. Requests are caught before they leave; key,
token and device are made up."""

import pytest
from conftest import DEVICE_XML
from fakes import caught_requests

import openexpress
from openexpress import ciq
from openexpress.auth.store import ConnectAuth
from openexpress.connect import GarminClient
from openexpress.device.xmldevice import parse
from openexpress.settings import Consumer, Settings, language_tag

UNIT = 1234567890  # the Id of DEVICE_XML
EXPRESS = "8.0.1.0"  # the version of Garmin Express the requests carry
OURS = f"openexpress/{openexpress.__version__} (Linux)"


@pytest.fixture
def sent(monkeypatch):
    """Every request the HTTP library would send."""
    return caught_requests(monkeypatch)


def _client() -> GarminClient:
    settings = Settings.load()
    settings.chosen_locale = "de_DE"
    client = GarminClient(settings, Consumer("made-up-key", "made-up-secret"),
                          ConnectAuth("made-up-token", "made-up-token-secret",
                                      settings.environment))
    client.verified_unit_id = UNIT
    return client


def test_the_language_tag_has_a_hyphen():
    assert language_tag("de_DE") == "de-DE" and language_tag("pl-PL") == "pl-PL"


def test_requests_to_the_update_and_map_service_carry_no_client_id(sent):
    client = _client()
    xml = DEVICE_XML.encode()
    client.upload_settings(UNIT)
    client.unit_info(UNIT, "006-B0000-00")
    client.software_updates(xml)
    client.universal_maps(xml)
    client.activate_maps(xml, [])
    assert len(sent) == 5
    for request in sent:
        url, h = request.url, request.headers
        assert url.startswith("https://omt.garmin.com/"), url
        assert "x-garmin-client-id" not in h, url
        assert h["garmin-client-localecode"] == h["accept-language"] == "de-DE", url
        assert h["garmin-client-name"] == "express" and h["user-agent"] == OURS
        assert h["garmin-client-version"] == EXPRESS, url


def test_requests_to_garmin_connect_and_the_store_carry_the_client_id(sent):
    client = _client()
    client.user_profile()
    ciq.StoreApi(client).account_apps(parse(DEVICE_XML.encode()), language_tag("de_DE"))
    to_connect, to_store = sent
    connect_url, connect = to_connect.url, to_connect.headers
    store_url, store = to_store.url, to_store.headers
    assert connect_url.startswith("https://connectapi.garmin.com/")
    assert connect["x-garmin-client-id"] == "EXPRESS" and connect["garmin-client-name"] == "express"
    assert connect["garmin-client-version"] == EXPRESS
    assert "garmin-client-localecode" not in connect and "accept-language" not in connect
    assert store_url.startswith("https://services.garmin.com/")
    assert store["x-garmin-client-id"] == "EXPRESS" and store["user-agent"] == OURS
    assert store["authorization"].startswith("OAuth ")
    # The store gets none of the Garmin-Client-* headers (as Garmin Express).
    assert not [k for k in store if k.startswith("garmin-client-")]


# --- the session IDs ----------------------------------------------------------------------------


def _session_ids(requests_sent) -> list:
    return [r.headers.get("garmin-client-sessionid") for r in requests_sent]


def test_the_device_services_and_garmin_connect_get_a_session_id_each(sent):
    """One client: every request to the update and map service (OMT) carries one session ID,
    every request to the Connect API another, so that a request without the account never
    carries the ID of one signed with it; the next client has two new ones."""
    from openexpress import answers

    xml = DEVICE_XML.encode()
    ids = []
    for _client_made in range(2):
        sent.clear()
        answers.ANSWERS.clear()  # each client asks Garmin itself
        client = _client()
        client.upload_settings(UNIT)
        client.unit_info(UNIT, "006-B0000-00")
        client.software_updates(xml)
        client.universal_maps(xml)
        client.user_profile()
        omt = [r for r in sent if r.url.startswith("https://omt.garmin.com/")]
        connect = [r for r in sent if r.url.startswith("https://connectapi.garmin.com/")]
        assert (len(omt), len(connect)) == (4, 1)
        assert not [r.url for r in omt if "authorization" in r.headers]
        assert connect[0].headers["authorization"].startswith("OAuth ")
        (device_services,), (garmin_connect,) = set(_session_ids(omt)), set(_session_ids(connect))
        assert device_services and garmin_connect and device_services != garmin_connect
        ids += [device_services, garmin_connect]
    assert len(set(ids)) == 4


def test_the_store_an_upload_and_a_download_carry_no_session_id(sent, tmp_path):
    from openexpress import download
    from openexpress.errors import UserFacingError

    client = _client()
    ciq.StoreApi(client).account_apps(parse(DEVICE_XML.encode()), language_tag("de_DE"))
    client.upload_file("https://connectapi.garmin.com/upload-service/upload", b"FIT",
                       is_zip=False, last_file=True, authenticated=True)
    with pytest.raises(UserFacingError):  # the answer is not the file: only its request counts
        download.fetch(["https://download.garmin.com/made-up.gcd"], tmp_path / "made-up.gcd",
                       3, "0" * 32, session=client.http)
    hosts = [r.url.split("/")[2] for r in sent]
    assert set(hosts) == {"services.garmin.com", "connectapi.garmin.com", "download.garmin.com"}
    assert _session_ids(sent) == [None] * len(sent)
    assert not [r.url for r in sent if "garmin-client-version" in r.headers]


def test_a_command_sends_its_two_session_ids(device_root, xdg, monkeypatch, capsys):
    """`openexpress baseline` signed in asks the account's devices (Garmin Connect) and the
    upload configuration (OMT) with one client: each with its own session ID, the second not
    signed."""
    from fakes import make_client, response

    from openexpress import cli

    config = {"datatypes": [{"datatypename": "FIT_TYPE_4", "uploadlocations": [
        {"url": "https://up.example/activity", "requiresauthentication": True}]}]}
    client = make_client([{"unitid": UNIT}], UnitUploadSettings=response(body=config))
    monkeypatch.setattr(cli, "make_client", lambda settings, need_auth: client)
    assert cli.main(["--path", str(device_root), "baseline"]) == 0
    assert "Dry run" in capsys.readouterr().out
    sent = client.http.sent
    omt = [r["headers"] for r in sent if r["url"].startswith("https://omt.garmin.com/")]
    connect = [r["headers"] for r in sent
               if r["url"].startswith("https://connectapi.garmin.com/")]
    assert (len(omt), len(connect)) == (1, 1)
    assert "Authorization" not in omt[0] and "Authorization" in connect[0]
    ids = omt[0]["Garmin-Client-SessionId"], connect[0]["Garmin-Client-SessionId"]
    assert all(ids) and ids[0] != ids[1]


# --- the version of Garmin Express, and the settings ---------------------------------------------


def _version_sent(sent, device_root) -> str:
    """The version `openexpress maps` sends, as a command of its own: its answer is no list of
    maps here, only its request counts."""
    from openexpress import answers, cli

    sent.clear()
    answers.ANSWERS.clear()
    cli.main(["--path", str(device_root), "cache", "--clear", "--only", "answers", "--apply"])
    cli.main(["--path", str(device_root), "maps"])
    (request,) = sent
    return request.headers["garmin-client-version"]


def _kept() -> dict:
    import json

    from openexpress import paths

    return json.loads(paths.settings_file().read_text())


def test_settings_of_an_earlier_release_send_the_version_of_today(sent, device_root, capsys):
    """Earlier releases wrote their version into settings.json at the first start: that is no
    choice of the user's, and it goes once the settings are written."""
    from fakes import SETTINGS_BEFORE_THE_JOURNAL, settings_before_the_journal

    settings_before_the_journal()
    assert _version_sent(sent, device_root) == EXPRESS
    Settings.load().save()
    assert _kept() == {name: value for name, value in SETTINGS_BEFORE_THE_JOURNAL.items()
                       if name != "client_version"}
    assert _version_sent(sent, device_root) == EXPRESS


def test_a_version_the_user_wrote_is_sent_and_kept(sent, device_root, capsys):
    import json

    from openexpress import paths

    Settings.load()
    paths.settings_file().write_text(json.dumps({**_kept(), "client_version": "7.30.0.0"}))
    assert _version_sent(sent, device_root) == "7.30.0.0"
    Settings.load().save()
    assert _kept()["client_version"] == "7.30.0.0"
    assert _version_sent(sent, device_root) == "7.30.0.0"


def test_a_first_start_sends_the_version_and_does_not_write_it(sent, device_root, capsys):
    """Not written: the next change of it holds for every user at once."""
    from openexpress import paths

    assert not paths.settings_file().exists()
    assert _version_sent(sent, device_root) == EXPRESS
    assert _kept()["client_guid"] and "client_version" not in _kept()
