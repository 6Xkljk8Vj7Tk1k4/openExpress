"""Satellite data (experimental): the files that speed up the first GPS fix of a watch, written
as Garmin sends them, never changed, to a watch that already keeps them in a format known here:

* CPE.BIN in GARMIN/REMOTESW of the format of a Forerunner 45 (which the address URL gives, not
  a tar archive: whole blocks of 2,048 bytes, 31 or 32 of them so far, within SIZES), written
  when it differs from the device's and read back whole; a device that renames the file written
  to CPE_BAD.bin rejected it;
* GPE.bin and GPES.bin in GARMIN/RemoteSW of the rxnetworks kind (gzip as Garmin serves them;
  the watch keeps them unpacked: 01 00, the time of their data, then bytes 6-15 as in RX_HEADER),
  as a fēnix 8 keeps them, hidden from the ordinary MTP listing. Each is written only where it was
  found, in a PTP session of our own (a write through gvfs would land on the hidden file of that
  name and keep its size and the tail of its content): the old file deleted, ours written, its
  first bytes read back. Written only when the device's file is older than its RxFile.fresh and
  Garmin's is newer; the device unpacks the file once it is unplugged (a fēnix 8 within seconds,
  an Edge 1050 a few minutes later; plugged in again before, it waits);
* CPE.BIN in GARMIN/RemoteSW of the rxnetworks kind, as a Forerunner 970 keeps it: shown, and kept
  byte for byte as Garmin serves it. It is Garmin's file of GPE.bin under another name, written as
  GPE.bin is; as the watch changes nothing, ours seen as written in a later connection is taken
  (whether the watch uses it, nothing on the device tells).

A file is told by its content, never by its name: CPE.BIN is of either kind, or of one not written
here (u-blox, a tar archive). A file of another format in the place of one known is never replaced.

Only a device that had such a file of its own is offered it; seen once, it is remembered
(devices/<unit ID>/satellite.json in the data folder), also after the file is gone. Files of the
rxnetworks kind that the ordinary listing shows (an Edge 1050 keeps GPES.bin so) are found at an
opening, read through the file manager, on an MTP device (they are written in a PTP session of our
own, as the hidden ones). A device with GARMIN/RemoteSW and none of them shown is looked at in a
PTP session at a sync, at most once in RECHECK (the phone may give it the files later). The
feature is off until it is turned on for the device. Garmin's files are kept in the
cache for 4 hours, as the server says they may be; after its answer 429 nothing is asked of it
until the time it gave (blocked.json beside them). The requests carry no account and nothing of
the device.

Has: nothing of the window."""

from __future__ import annotations

import functools
import hashlib
import json
import logging
import re
import time
import zlib
from collections import Counter
from dataclasses import asdict, dataclass, fields, replace
from email.utils import parsedate_to_datetime

from openexpress import applog, cache, paths
from openexpress.device.storage import (
    DeviceBusy,
    DeviceError,
    DeviceNotResponding,
    connection,
    is_test_drive,
)

log = logging.getLogger(__name__)

URL = "https://api.gcs.garmin.com/ephemeris/cpe/sony?coverage=WEEKS_1"
FOLDER = "GARMIN/REMOTESW"
NAME = "CPE.BIN"
REJECTED = "CPE_BAD.bin"  # what a watch renames a file it does not take to
# Garmin's file is the length of its data rounded up to whole blocks, zeros after the data: 31
# blocks, then 32 as its data grew. Some blocks either way are taken as the same format; a size
# far from them is not known (and a device that does not take a file renames it, which turns the
# feature off).
BLOCK = 2_048
SIZES = (27 * BLOCK, 36 * BLOCK)  # the least and the most: 4 blocks around the sizes seen
START = bytes.fromhex("2a12a002")
KEPT = 4 * 3600  # the server's max-age
TIMEOUT = 30
FILE_NAME = "satellite.json"
CHECKED_NAME = "satellite-checked.json"  # when a device was last looked at for rxnetworks files

SONY, RXNETWORKS = "sony", "rxnetworks"
RX_FOLDER = "GARMIN/RemoteSW"
RX_HEADER = bytes.fromhex("12 00 00 00 00 00 00 00 80 00")  # bytes 6-15 of every file seen
RECHECK = 24 * 3600
BLOCKED_FOR = 3600  # after a 429 that gives no time


@dataclass(frozen=True)
class RxFile:
    """A file of the rxnetworks kind: its name as Garmin Express and the phone write it, its
    address, the sizes it may have unpacked (from, to: the last not included), how old the
    device's may be before it is written again, and its name in the cache, of two that are the
    same file of Garmin's the same."""

    name: str
    url: str
    sizes: tuple[int, int]
    fresh: int
    kept_as: str


KIB = 1024
RX_FILES = (
    # Its data cover 7 days; the phone was seen to leave it for more than 8 hours. 213,108 bytes
    # unpacked so far: taken from 64 KiB to 1 MiB, never in the range of GPES.bin.
    RxFile("GPE.bin", "https://api.gcs.garmin.com/ephemeris/cpe/rxnetworks/bytes?coverage=DAYS_7",
           (64 * KIB, 1024 * KIB), 24 * 3600, "GPE.bin"),
    # Its data cover 12 hours; the phone gives a new one every few hours. 15,976 bytes unpacked
    # so far: taken from 4 KiB to 64 KiB.
    RxFile("GPES.bin",
           "https://api.gcs.garmin.com/ephemeris/cpe/rxnetworks/bytes?coverage=HOURS_12",
           (4 * KIB, 64 * KIB), 4 * 3600, "GPES.bin"),
)
# The file of GPE.bin as a Forerunner 970 keeps it, by the name of the Sony kind.
RX_FILES += (replace(RX_FILES[0], name=NAME),)
# The time of the data of Garmin's file: made at most this long ago (Garmin makes them anew every
# few hours, kept 4 hours), at most this far ahead of this computer's clock.
RX_AGE = 2 * 24 * 3600
RX_AHEAD = 3600


def size_known(size: int | None) -> bool:
    """Whether a file of `size` bytes may be of the format known: whole blocks, within SIZES."""
    return size is not None and SIZES[0] <= size <= SIZES[1] and size % BLOCK == 0


def known_format(data: bytes) -> bool:
    """Whether `data` is a file of the format known: whole blocks of 2,048 bytes within SIZES
    that begin with 2a 12 a0 02, the length of their data (bytes 4-7, little-endian) within
    them, zeros after it."""
    if not size_known(len(data)) or not data.startswith(START):
        return False
    length = int.from_bytes(data[4:8], "little")
    return 8 < length <= len(data) and not any(data[length:])


def rx_time(data: bytes) -> int | None:
    """The time in the header of a file of the rxnetworks kind, gzip (as Garmin serves it) or
    unpacked (as a watch keeps it); None when it is not of that kind."""
    raw = data
    if data[:2] == b"\x1f\x8b":
        try:
            raw = zlib.decompressobj(wbits=31).decompress(data, 64)
        except zlib.error:
            return None
    if len(raw) < 16 or raw[:2] != b"\x01\x00" or raw[6:16] != RX_HEADER:
        return None
    return int.from_bytes(raw[2:6], "big")


def rx_served(data: bytes, spec: RxFile) -> bool:
    """Whether Garmin's `data` can be written as `spec`: one whole gzip stream (its own check of
    the bytes and their length), unpacked of the rxnetworks kind, of a size in spec.sizes, its
    data's time at most RX_AGE old and RX_AHEAD ahead of the clock. Never unpacked beyond the
    largest size taken."""
    if data[:2] != b"\x1f\x8b":
        return False
    stream = zlib.decompressobj(wbits=31)
    try:
        raw = stream.decompress(data, spec.sizes[1])
    except zlib.error:
        return False
    if not stream.eof or stream.unused_data or not spec.sizes[0] <= len(raw) < spec.sizes[1]:
        return False
    stamp = rx_time(raw)
    now = time.time()
    return stamp is not None and now - RX_AGE <= stamp <= now + RX_AHEAD


@dataclass
class State:
    """What is kept of a device that had a file of a format known."""

    on: bool = False  # turned on for it (off until then)
    written_at: float | None = None  # when this computer last wrote a file to it
    written_sha: str | None = None  # CPE.BIN: the SHA-256 of the file written, until rejected
    stopped: bool = False  # turned off because the device did not take a file written
    # Why the last sync with it on did not update it (Result.reason); None: it did.
    error: str | None = None
    kind: str = SONY  # SONY (CPE.BIN) or RXNETWORKS (GPE.bin, GPES.bin, CPE.BIN)
    # RXNETWORKS: of each file found on the device (by its name), what is known: "time" (in the
    # header of the device's file as last read, or of ours as written), "pending" (ours written
    # and not seen taken yet), "sha" and "raw" (of ours, as written and unpacked), "connection"
    # (history.connection_key at the write), "gone" (times in a row ours was not there).
    files: dict | None = None
    why: str | None = None  # why it turned itself off: NOT_TAKEN, GONE_TWICE; None: CPE_BAD.bin
    current: bool = False  # the last sync found the device's data current, nothing written


@dataclass(frozen=True)
class Result:
    """What a sync did of the satellite data: "updated" (written, `size` bytes), "current" (the
    device has Garmin's current file, or one young enough), "would" (the dry run: it would be
    written), "failed" (not updated: `reason`) or "stopped" (the device did not take a file
    written: turned off; `reason` NOT_TAKEN or GONE_TWICE, None for CPE_BAD.bin). A reason is
    put into words only when shown (gui/words.satellite_reason): FORMAT, WRITE, HIDDEN, WAIT
    followed by the time, or NETWORK followed by the words of the network error."""

    kind: str
    size: int = 0
    reason: str | None = None


FORMAT = "format"  # Garmin's file, or the device's in its place, is not of the format known
WRITE = "write"  # the file could not be written to the device
HIDDEN = "hidden"  # the device's hidden files cannot be reached (no PTP session here, or now)
WAIT = "wait:"  # Garmin's server asked to wait: then the time (a Unix time) until when
NETWORK = "network:"  # Garmin's file could not be had: then the words of the error
NOT_TAKEN = "not taken"  # the device left our file as written, or renamed it
GONE_TWICE = "gone twice"  # our file was not on the device twice in a row


class NotUpdated(Exception):
    """Garmin's file could not be had, or is not of the format known; `reason` as Result's."""

    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


def _path(unit_id: int):
    return paths.device_dir(unit_id) / FILE_NAME


def load(unit_id: int) -> State | None:
    """The state kept of a device; None: it never had a file of a format known here. A record
    that cannot be read is the state of a device just seen (off)."""
    try:
        data = json.loads(_path(unit_id).read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None
    except (OSError, ValueError):
        log.warning("satellite data: %s cannot be read; taken as off", FILE_NAME)
        return State()
    known = {f.name for f in fields(State)}
    values = {k: v for k, v in data.items() if k in known} if isinstance(data, dict) else {}
    try:
        state = State(**values)
    except TypeError:
        return State()
    if (not isinstance(state.on, bool) or not isinstance(state.stopped, bool)
            or not isinstance(state.current, bool) or state.kind not in (SONY, RXNETWORKS)
            or state.why not in (None, NOT_TAKEN, GONE_TWICE)):
        return State()
    if state.kind == RXNETWORKS and not (
            isinstance(state.files, dict) and state.files
            and all(isinstance(v, dict) for v in state.files.values())):
        log.warning("satellite data: %s holds no files; looked for again", FILE_NAME)
        return None  # the next sync looks for them as on a device not known
    return state


def save(unit_id: int, state: State) -> None:
    paths.make_dir(paths.device_dir(unit_id))
    paths.write_private(_path(unit_id), json.dumps(asdict(state)))


def set_on(unit_id: int, on: bool) -> State:
    """Turn it on or off for a device that had the format; turned on again after the device did
    not take a file, the next sync tries once more."""
    state = load(unit_id) or State()
    state.on = on
    if on:
        state.stopped = False
        state.error = None
        state.why = None
        for known in (state.files or {}).values():
            known["pending"], known["gone"] = False, 0
    save(unit_id, state)
    log.info("satellite data: turned %s", "on" if on else "off")
    return state


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _read(storage, name: str) -> bytes | None:
    """The file `name` of the folder, when it has a size of the format; None otherwise
    (absent, or another file of another size, which is never read)."""
    path = f"{FOLDER}/{name}"
    if not size_known(storage.size(path)):
        return None
    return storage.read(path)


def _of_another_format(storage) -> bool:
    """Whether the device keeps, as CPE.BIN, a file that does not begin as one of the Sony kind
    does (one cut short still does): never replaced."""
    path = f"{FOLDER}/{NAME}"
    if not storage.size(path):
        return False
    return storage.read_start(path, len(START)) != START


def _rejected(unit_id: int, state: State, storage, current: bytes | None,
              keep: bool = True) -> bool:
    """Whether the device rejected the file written last: CPE.BIN is gone and CPE_BAD.bin holds
    it. Then the state is turned off (stopped), and kept so unless `keep` is False."""
    if not state.written_sha or current is not None:
        return False
    bad = _read(storage, REJECTED)
    if bad is None or _sha(bad) != state.written_sha:
        return False
    state.on, state.stopped, state.written_sha = False, True, None
    if keep:
        save(unit_id, state)
        log.info("satellite data: the device renamed the file written to %s: turned off",
                 REJECTED)
    return True


def seen(device, storage) -> State | None:
    """At an opening: the state of a device that has, or had, a file of a format known (a device
    seen with CPE.BIN of the format now is remembered); None for any other device, and for a copy
    of a device's files (a test drive). Reads CPE.BIN of the format's size only, and CPE_BAD.bin
    after a file was written; files of the rxnetworks kind only when the ordinary listing shows
    them (_offer_shown). Hidden ones are looked for at a sync (update): the opening never opens
    a PTP session."""
    unit = getattr(device, "unit_id", None)
    if not unit or is_test_drive(storage):
        return None
    state = load(unit)
    if state is not None and state.kind == RXNETWORKS:
        return state
    current = _read(storage, NAME)
    if state is None:
        if current is None or not known_format(current):
            return _offer_shown(unit, device, storage)
        state = State()
        save(unit, state)
        log.info("satellite data: %s has %s in the format known: offered (off)",
                 getattr(device, "part_number", "?"), NAME)
    _rejected(unit, state, storage, current)
    return state


# --- Garmin's files -----------------------------------------------------------------------------

def _cache_folder():
    return paths.cache_dir() / "software" / "satellite"


def _cache_files(name: str):
    folder = _cache_folder()
    return folder, folder / name, folder / ("fetched.json" if name == NAME
                                            else f"{name}.fetched.json")


def _cached(name: str, valid) -> bytes | None:
    _folder, data_path, when_path = _cache_files(name)
    try:
        at = json.loads(when_path.read_text(encoding="utf-8")).get("at")
        data = data_path.read_bytes()
    except (OSError, ValueError, AttributeError):
        return None
    if not isinstance(at, (int, float)) or not 0 <= time.time() - at < KEPT:
        return None
    return data if valid(data) else None


def blocked_until() -> float | None:
    """Until when Garmin's server asked not to be asked again (its answer 429); None: it may be
    asked."""
    try:
        until = json.loads((_cache_folder() / "blocked.json").read_text(encoding="utf-8"))["until"]
    except (OSError, ValueError, KeyError, TypeError):
        return None
    return until if isinstance(until, (int, float)) and until > time.time() else None


def _note_blocked(retry_after: str | None) -> float:
    """The time the server's answer 429 gives (Retry-After: seconds or a date; BLOCKED_FOR
    without one), kept for every file of the server."""
    until = time.time() + BLOCKED_FOR
    if retry_after:
        try:
            until = time.time() + max(0, int(retry_after))
        except ValueError:
            try:
                until = parsedate_to_datetime(retry_after).timestamp()
            except (TypeError, ValueError):
                pass
    try:
        _cache_folder().mkdir(parents=True, exist_ok=True)
        (_cache_folder() / "blocked.json").write_text(json.dumps({"until": until}),
                                                     encoding="utf-8")
    except OSError as e:
        log.info("satellite data: the server's wait not kept (%s)", type(e).__name__)
    return until


def _fetch(url: str, name: str, valid) -> bytes:
    """Garmin's file at `url`: from the cache while it is fresh (KEPT), else asked unless the
    server asked to wait; raises NotUpdated when it cannot be had or is not `valid`."""
    import requests

    from openexpress import useragent

    with cache.using():
        data = _cached(name, valid)
        if data is not None:
            log.info("satellite data: Garmin's file from the cache")
            return data
        until = blocked_until()
        if until is not None:
            log.info("satellite data: not asked; the server asked to wait %d min more",
                     (until - time.time()) // 60 + 1)
            raise NotUpdated(f"{WAIT}{int(until)}")
        http = useragent.session()
        started = time.monotonic()
        try:
            r = http.get(url, headers={"Accept": "application/octet-stream"}, timeout=TIMEOUT)
            if r.status_code == 429:
                until = _note_blocked(r.headers.get("retry-after"))
                log.info("satellite data: the server asks to wait %d min (429)",
                         (until - time.time()) // 60 + 1)
                raise NotUpdated(f"{WAIT}{int(until)}")
            r.raise_for_status()
        except requests.RequestException as e:
            log.info("satellite data: not downloaded: %s", applog.network_error_detail(e))
            raise NotUpdated(NETWORK + applog.network_error_text(e)) from e
        log.info("HTTP GET %s -> %s in %.1f s", url, r.status_code, time.monotonic() - started)
        data = r.content
        kind = r.headers.get("content-type", "")
        if not kind.startswith("application/octet-stream") or not valid(data):
            log.info("satellite data: Garmin's file is not of the format known (%s, %s)",
                     kind or "no type", applog.size(len(data)))
            raise NotUpdated(FORMAT)
        folder, data_path, when_path = _cache_files(name)
        try:
            folder.mkdir(parents=True, exist_ok=True)
            data_path.write_bytes(data)
            when_path.write_text(json.dumps({"at": time.time()}), encoding="utf-8")
        except OSError as e:  # asked again next time: the file itself is good
            log.info("satellite data: not kept in the cache (%s)", type(e).__name__)
        return data


def download() -> bytes:
    """Garmin's current CPE.BIN: from the cache while it is fresh (KEPT), else asked; raises
    NotUpdated when it cannot be had or is not of the format known."""
    return _fetch(URL, NAME, known_format)


def _failed(unit_id: int, state: State, reason: str, apply: bool) -> Result:
    if apply:
        state.error = reason
        save(unit_id, state)
    return Result("failed", reason=reason)


def update(device, storage, apply: bool = True) -> Result | None:
    """The satellite data of a sync: None when it is not for this device or is off; else
    what was done (Result). `apply` False: the dry run, nothing written or kept, and the device
    never left to a PTP session."""
    unit = getattr(device, "unit_id", None)
    if not unit or is_test_drive(storage):
        return None
    state = load(unit)
    if state is None:
        if apply:
            try:
                _look_for_rx(unit, device, storage)  # offered when found, off: nothing written
            except DeviceNotResponding:
                raise
            except DeviceError as e:  # the sync is done; the next one looks again
                log.info("satellite data: not looked for (%s)", type(e).__name__)
        return None
    if state.kind == RXNETWORKS:
        return _rx_update(unit, device, storage, state, apply)
    current = _read(storage, NAME)
    if _rejected(unit, state, storage, current, keep=apply):
        return Result("stopped")
    if not state.on:
        return None
    if _of_another_format(storage):
        log.info("satellite data: %s on the device is of another format, left as it is", NAME)
        return _failed(unit, state, FORMAT, apply)
    try:
        data = download()
    except NotUpdated as e:
        return _failed(unit, state, e.reason, apply)
    if current is not None and _sha(current) == _sha(data):
        log.info("satellite data: %s on the device is the same file, nothing written", NAME)
        if apply and state.error is not None:
            state.error = None
            save(unit, state)
        return Result("current")
    if not apply:
        return Result("would", size=len(data))
    try:
        real = storage.write_checked(f"{FOLDER}/{NAME}", data)
        if storage.read_at(real) != data:
            storage.delete_quietly(real)
            raise DeviceError("the file read back differs from the one written")
    except DeviceNotResponding:
        raise
    except DeviceError as e:
        log.info("satellite data: %s not written (%s)", NAME, type(e).__name__)
        return _failed(unit, state, WRITE, apply)
    state.written_at, state.written_sha, state.error = time.time(), _sha(data), None
    save(unit, state)
    log.info("satellite data: %s written (%s), read back whole", NAME, applog.size(len(data)))
    return Result("updated", size=len(data))


# --- files of the rxnetworks kind -----------------------------------------------------------

def _checked_path(unit_id: int):
    return paths.device_dir(unit_id) / CHECKED_NAME


def _checked_lately(unit_id: int) -> bool:
    try:
        at = json.loads(_checked_path(unit_id).read_text(encoding="utf-8"))["at"]
    except (OSError, ValueError, KeyError, TypeError):
        return False
    return isinstance(at, (int, float)) and 0 <= time.time() - at < RECHECK


def _note_checked(unit_id: int) -> None:
    paths.make_dir(paths.device_dir(unit_id))
    paths.write_private(_checked_path(unit_id), json.dumps({"at": time.time()}))


def _rx_items(session):
    """The storage, GARMIN/RemoteSW and what Garmin's listing gives in it (hidden objects too);
    (None, None, []) when there is no such folder."""
    for store in session.storages():
        folder = session.lookup(store, RX_FOLDER)
        if folder is not None and folder.is_dir:
            return store, folder, session.all_children(store, folder.handle)
    return None, None, []


# The files of GARMIN/RemoteSW the log names; any other, whose name may hold a long number, is
# said by its kind alone. Each but nvstg.dat (the receiver's own state) is looked into for its
# format, up to the largest size a file of satellite data may have.
NAMED = {name.casefold() for name in (REJECTED, "EPO.BIN", "nvstg.dat",
                                      *(spec.name for spec in RX_FILES))}
LOOKED_INTO = NAMED - {"nvstg.dat"}
_KIND = re.compile(r"\.[A-Za-z][A-Za-z0-9]{0,3}$")


def format_words(data: bytes) -> str:
    """The format of a file of satellite data, for the log: those written here (sony, as a
    Forerunner 45 keeps it, and rxnetworks, with the age of its data), and those only told apart."""
    if not data:
        return "empty"
    stamp = rx_time(data)
    if stamp is not None:
        how = "unpacked"
        if data[:2] == b"\x1f\x8b":
            stream = zlib.decompressobj(wbits=31)
            try:
                stream.decompress(data, RX_FILES[0].sizes[1])
            except zlib.error:
                pass  # not whole either
            after = len(stream.unused_data)
            how = ("gzip, cut short" if not stream.eof
                   else f"gzip, {after} bytes after it" if after else "gzip")
        return f"rxnetworks ({how}), {_age(stamp, time.time())}"
    if data.startswith(START):
        return "sony" if known_format(data) else "sony, not of the form known"
    if data.startswith(b"\xb5\x62"):
        return "u-blox"
    if data[257:262] == b"ustar":
        return "tar"
    return f"unknown, starts with {data[:4].hex(' ')}"


def _files_words(files: list[tuple]) -> str:
    """The files of GARMIN/RemoteSW for the log (`files`: name, size, whether hidden, its
    reading), those in LOOKED_INTO with their format."""
    said, others = [], Counter()
    for name, size, hidden, read in sorted(files, key=lambda f: f[0].casefold()):
        if name.casefold() not in NAMED:
            kind = _KIND.search(name)
            others[kind.group() if kind else "of another kind"] += 1
            continue
        words = f"{name} {applog.size(size)}" + (" hidden" if hidden else "")
        if name.casefold() in LOOKED_INTO and size is not None and size < RX_FILES[0].sizes[1]:
            words += f", {format_words(read())}"
        said.append(words)
    if others:
        count = others.total()
        kinds = ", ".join(f"{n} {kind}" for kind, n in sorted(others.items()))
        said.append(f"{count} other file{'' if count == 1 else 's'} ({kinds})")
    return "; ".join(said) or "no files"


def note_files(storage) -> None:
    """At an opening: the files GARMIN/RemoteSW shows, into the log, once a connection and again
    when they changed; also of a test drive. It only lists and reads the device; one that cannot
    be read is only said."""
    try:
        _note_files(storage)
    except DeviceNotResponding:
        raise
    except DeviceError as e:
        log.info("satellite files in %s: not read (%s)", RX_FOLDER, type(e).__name__)


def _note_files(storage) -> None:
    if storage.resolve(RX_FOLDER) is None:
        return
    shown = [e for e in storage.listdir(RX_FOLDER) if not e.is_dir]
    if applog.unchanged("satellite files", connection(storage),
                        sorted((e.name, e.size) for e in shown)):
        return
    words = _files_words([
        (e.name, e.size, False, functools.partial(storage.read, f"{RX_FOLDER}/{e.name}"))
        for e in shown])
    log.info("satellite files in %s: %s%s", RX_FOLDER, words,
             "" if getattr(storage, "mass_storage", False) else "; hidden files not looked at")


def _note_session_files(items, read) -> None:
    """In a session of our own: what Garmin's listing of GARMIN/RemoteSW gives, hidden files
    too, into the log (`read`: the content of an object by its handle); one that cannot be read
    is only said."""
    try:
        words = _files_words([(i.name, i.size, i.hidden, functools.partial(read, i.handle))
                              for i in items if not i.is_dir])
    except DeviceNotResponding:
        raise
    except DeviceError as e:
        words = f"not read ({type(e).__name__})"
    log.info("satellite files in %s, the hidden ones too: %s", RX_FOLDER, words)


def _named(items, name: str) -> list:
    return [i for i in items if not i.is_dir and i.name.casefold() == name.casefold()]


def _shown_rx(storage, names=None) -> dict[str, dict]:
    """The files of the rxnetworks kind that the ordinary listing of GARMIN/RemoteSW shows, each of
    a size it may have and of the kind by its header: {name: {"time": the time in its header}};
    with `names`, those alone are read."""
    found: dict[str, dict] = {}
    if storage.resolve(RX_FOLDER) is None:
        return found
    shown = {e.name.casefold(): e.name for e in storage.listdir(RX_FOLDER) if not e.is_dir}
    for spec in RX_FILES:
        name = shown.get(spec.name.casefold())
        if name is None or (names is not None and spec.name not in names):
            continue
        path = f"{RX_FOLDER}/{name}"
        size = storage.size(path)
        if size is None or not spec.sizes[0] <= size < spec.sizes[1]:
            continue
        stamp = rx_time(storage.read(path))
        if stamp is not None:
            found[spec.name] = {"time": stamp}
    return found


def _offer_shown(unit_id: int, device, storage) -> State | None:
    """A device that shows its files of the rxnetworks kind (an Edge 1050 keeps GPES.bin so) is
    offered them (off), read through the file manager. Only over MTP: they are written in a PTP
    session of our own, and a USB drive has none."""
    if getattr(storage, "mass_storage", False):
        return None
    found = _shown_rx(storage)
    if not found:
        return None
    state = State(kind=RXNETWORKS, files=found)
    save(unit_id, state)
    log.info("satellite data: %s has %s of the rxnetworks kind, shown: offered (off)",
             getattr(device, "part_number", "?"), ", ".join(found))
    return state


def _look_for_rx(unit_id: int, device, storage) -> State | None:
    """At a sync of a device not known: GPE.bin and GPES.bin of the rxnetworks kind in
    GARMIN/RemoteSW. Shown by the ordinary listing: offered (_offer_shown). Else, at most once in
    RECHECK, a PTP session reads them hidden; found, the device is offered them (off). Not after
    the readings openExpress does by itself were refused as busy hidden_folders.BUSY_TRIES times
    in this connection."""
    from openexpress import hidden_folders

    if storage.resolve(RX_FOLDER) is None:
        return None
    state = _offer_shown(unit_id, device, storage)
    if state is not None:
        return state
    if getattr(storage, "mass_storage", False) or _checked_lately(unit_id):
        return None
    tries = hidden_folders.busy_failures(storage)
    if tries >= hidden_folders.BUSY_TRIES:
        if not applog.unchanged("satellite data busy", connection(storage), tries):
            log.info("satellite data: not looked for: the device was refused as busy %d times "
                     "this connection", tries)
        return None
    opener = storage.exclusive_ptp()
    if opener is None:
        return None
    try:
        with opener as session:
            found = {name: {"time": stamp} for name, stamp in times_in(session).items()}
    except DeviceBusy:
        hidden_folders.note_busy(storage)
        raise
    _note_checked(unit_id)
    if not found:
        log.info("satellite data: no file of the rxnetworks kind on the device; looked at "
                 "again in %d h", RECHECK // 3600)
        return None
    state = State(kind=RXNETWORKS, files=found)
    save(unit_id, state)
    log.info("satellite data: %s has %s of the rxnetworks kind: offered (off)",
             getattr(device, "part_number", "?"), ", ".join(found))
    return state


def _old(known: dict, spec: RxFile, now: float) -> bool:
    """Whether, by what is known, the device's file may be old enough to write anew."""
    stamp = known.get("time")
    return not isinstance(stamp, (int, float)) or now - stamp >= spec.fresh


def _age(stamp, now: float) -> str:
    """How old the data of the device's file are, for the log."""
    if not isinstance(stamp, (int, float)):
        return "not of the kind known"
    return f"its data {(now - stamp) / 3600:.1f} h old"


def _since_write(state: State, now: float) -> str:
    """How long ago our last write was, for the log."""
    if not isinstance(state.written_at, (int, float)):
        return ""
    return f", {max(0, round((now - state.written_at) / 60))} min after the write"


def sha_words(data: bytes) -> str:
    """A file's content for the log: the first 12 hexadecimal digits of its SHA-256, in groups of
    four, which the filter of the log leaves as they are (it hides longer runs and runs of
    digits); enough to tell the file written from another."""
    digest = _sha(data)
    return f"sha256 {digest[:4]} {digest[4:8]} {digest[8:12]}"


def _kept_as_written(spec: RxFile) -> bool:
    """Whether the device keeps the file of `spec` as it was written (CPE.BIN of a Forerunner
    970), rather than unpacking it (GPE.bin and GPES.bin of a fēnix 8 and an Edge 1050)."""
    return spec.name == NAME


def _taken_or_replaced(content: bytes, known: dict) -> str:
    """For the log, what is in the place of ours written before: ours as the device unpacked it,
    or another file, given to the device since. Either way ours no longer waits to be taken."""
    if _sha(content) == known.get("raw"):
        return "taken (ours unpacked)"
    return ("the phone or another program had put its own file in place of the one openExpress "
            "wrote")


def waits_to_be_taken(state: State | None, device, storage) -> bool:
    """Whether a file this computer wrote in this very connection waits for the device to take
    it in (to unpack it, as the device does once it is unplugged): the device page says so. One
    written in an earlier connection is not known taken until the next sync looks. A file the
    device keeps as written (CPE.BIN) has nothing to wait for."""
    if state is None or not state.on or not state.files:
        return False
    pending = [known for spec in RX_FILES if not _kept_as_written(spec)
               for known in [state.files.get(spec.name) or {}] if known.get("pending")]
    if not pending:
        return False
    key = _connection(device, storage)
    return key is not None and any(known.get("connection") == key for known in pending)


@dataclass(frozen=True)
class DeviceAge:
    """How old the satellite data a device keeps is, by the times in the headers of its files
    read in this connection: `current` when each is younger than its RxFile.fresh (the age from
    which a sync writes Garmin's newer file), else `seconds`, the age of the oldest of those
    that are not."""

    current: bool
    seconds: float | None = None


def device_age(times: dict[str, int] | None, now: float) -> DeviceAge | None:
    """The age of the data in `times` (the time in the header of each file read, by its name);
    None when none of them was read."""
    known = [(spec, times[spec.name]) for spec in RX_FILES if spec.name in (times or {})]
    if not known:
        return None
    old = [now - stamp for spec, stamp in known if now - stamp >= spec.fresh]
    return DeviceAge(not old, max(old) if old else None)


def times_of(state: State | None) -> dict[str, int]:
    """The time of each file as the last sync read it on the device (or of ours as it wrote
    it), by its name: what a sync of this connection read."""
    files = (state.files if state is not None else None) or {}
    return {name: known["time"] for name, known in files.items()
            if isinstance(known.get("time"), int)}


def shown_times(storage, state: State) -> dict[str, int]:
    """The time in the header of each file known of the device (`state`, of the rxnetworks kind)
    that the ordinary listing shows (an Edge 1050 keeps GPES.bin so), read through the file
    manager: no session."""
    return {name: known["time"] for name, known in _shown_rx(storage, state.files or {}).items()}


def times_in(session) -> dict[str, int]:
    """In a session of our own: the time in the header of each file of the rxnetworks kind in
    GARMIN/RemoteSW, hidden ones too, by its name. It only lists and reads."""
    _store, folder, items = _rx_items(session)
    read = functools.cache(session.read_file)
    found: dict[str, int] = {}
    for spec in RX_FILES:
        for item in _named(items, spec.name)[:1]:
            stamp = rx_time(read(item.handle))
            if stamp is not None:
                found[spec.name] = stamp
    if folder is not None:
        _note_session_files(items, read)
    return found


# What an opening reads in a session of our own: the times of a device that has them on (TIMES),
# or whether a device not known keeps such files (LOOK).
TIMES, LOOK = "times", "look"


def wanted_at_opening(state: State | None, device, storage,
                      shown: dict[str, int]) -> str | None:
    """Whether the opening of `device` reads its satellite data in a session of our own (TIMES,
    LOOK) or not (None): the times only of a device that has them on and hides a file of its
    (those it shows, `shown`, are read through the file manager: shown_times), whether it keeps
    them only of a device not known that has GARMIN/RemoteSW and was not looked at in RECHECK.
    Never a USB drive or a copy of a device's files; never a device that has them off."""
    unit = getattr(device, "unit_id", None)
    if not unit or is_test_drive(storage) or getattr(storage, "mass_storage", False):
        return None
    if state is not None:
        if state.kind != RXNETWORKS or not state.on or not state.files:
            return None
        seen = {name.casefold() for name in shown}
        return TIMES if any(name.casefold() not in seen for name in state.files) else None
    if storage.resolve(RX_FOLDER) is None or _checked_lately(unit):
        return None
    return LOOK


def look_in(session, device) -> State | None:
    """At an opening, in a session of our own: a device not known that keeps GPE.bin or
    GPES.bin of the rxnetworks kind is offered them (off), as a sync finds it; one without them
    is looked at again in RECHECK. It only lists and reads the device."""
    unit = device.unit_id
    found = {name: {"time": stamp} for name, stamp in times_in(session).items()}
    _note_checked(unit)
    if not found:
        log.info("satellite data: no file of the rxnetworks kind on the device at the opening; "
                 "looked at again in %d h", RECHECK // 3600)
        return None
    state = State(kind=RXNETWORKS, files=found)
    save(unit, state)
    log.info("satellite data: %s has %s of the rxnetworks kind, found at the opening: offered "
             "(off)", getattr(device, "part_number", "?"), ", ".join(found))
    return state


def _connection(device, storage) -> str | None:
    from openexpress import history

    try:
        return history.connection_key(device, storage)
    except DeviceNotResponding:
        raise
    except Exception as e:  # noqa: BLE001 - not known: a write then counts as not seen taken
        log.info("satellite data: the connection not told (%s)", type(e).__name__)
        return None


def _stop(unit_id: int, state: State, why: str, name: str) -> Result:
    state.on, state.stopped, state.why = False, True, why
    save(unit_id, state)
    log.info("satellite data: %s %s: turned off", name,
             "not taken by the device" if why == NOT_TAKEN else "gone twice after a write")
    return Result("stopped", reason=why)


def _rx_write(session, store, folder, items, spec: RxFile, data: bytes) -> None:
    """Our file written as `spec`: every file of its name deleted first (hidden too), ours
    written, its first bytes read back and compared."""
    for item in _named(items, spec.name):
        session.delete(item.handle)
    try:
        new = session.send_file(store, folder.handle, spec.name, data)
    except DeviceNotResponding:
        raise
    except DeviceError as e:
        handle = getattr(e, "handle", None)
        if handle is not None:
            session.delete(handle)
        raise
    if session.read_file(new.handle)[:len(data)] != data:
        session.delete(new.handle)
        raise DeviceError("the file read back differs from the one written")


def _rx_update(unit_id: int, device, storage, state: State, apply: bool) -> Result | None:
    if not state.on:
        return None
    now = time.time()
    specs = [spec for spec in RX_FILES if spec.name in state.files]
    if not apply:  # by what is known, without the device
        old = [spec for spec in specs if _old(state.files[spec.name], spec, now)]
        if not old:
            return Result("current")
        try:
            size = sum(len(_fetch(s.url, s.kept_as, lambda d, s=s: rx_served(d, s)))
                       for s in old)
        except NotUpdated as e:
            return Result("failed", reason=e.reason)
        return Result("would", size=size)
    if not any(_old(state.files[s.name], s, now) or state.files[s.name].get("pending")
               for s in specs):
        state.current, state.error = True, None
        save(unit_id, state)
        log.info("satellite data: no session needed: nothing waits to be taken, all young enough "
                 "by the program's record (%s)", "; ".join(
                     f"{s.name}: {_age(state.files[s.name].get('time'), now)}" for s in specs))
        return Result("current")
    opener = storage.exclusive_ptp()
    if opener is None:
        log.info("satellite data: no session of our own here: the hidden files cannot be "
                 "reached, nothing checked")
        return _failed(unit_id, state, HIDDEN, apply)
    key = _connection(device, storage)
    written, reason = 0, None
    # Of each file, what the session found and did: one line of the log, as each sync with the
    # feature on has one line of satellite data, with a session or without.
    said = []
    try:
        with opener as session:
            store, folder, items = _rx_items(session)
            if folder is None:
                raise DeviceError("no GARMIN/RemoteSW")
            read = functools.cache(session.read_file)  # each file once, for the log too
            _note_session_files(items, read)
            for spec in specs:
                known = state.files[spec.name]
                found = _named(items, spec.name)
                content = read(found[0].handle) if found else None
                write = content is None
                found_words = ["not there"] if content is None else []
                named = spec.name if content is None else f"{spec.name} ({sha_words(content)})"
                if known.get("pending"):
                    rejected = any(_sha(session.read_file(i.handle)) in (known.get("sha"),
                                                                          known.get("raw"))
                                   for i in items if not i.is_dir and "bad" in i.name.casefold())
                    if rejected:
                        return _stop(unit_id, state, NOT_TAKEN, spec.name)
                    if content is None:
                        known["gone"] = known.get("gone", 0) + 1
                        if known["gone"] >= 2:
                            return _stop(unit_id, state, GONE_TWICE, spec.name)
                        found_words = ["ours gone"]
                    elif _sha(content) == known.get("sha"):  # ours as written, not unpacked yet
                        unplugged = key is None or known.get("connection") != key
                        if _kept_as_written(spec) and unplugged:
                            # Kept as written, seen in a later connection (or one that cannot be
                            # told): taken.
                            known["pending"], known["gone"] = False, 0
                            found_words = ["taken (ours, kept as written)"]
                        else:
                            # The device unpacks it once unplugged, a few minutes later at most,
                            # and waits while plugged in again before. Not taken: still as
                            # written although the device was unplugged since and it is due to
                            # be written anew.
                            if unplugged and _old(known, spec, now):
                                return _stop(unit_id, state, NOT_TAKEN, spec.name)
                            said.append(f"{named}: waits: still ours as written (gzip)"
                                        + _since_write(state, now))
                            continue
                    else:  # taken (ours unpacked), or a newer one from the phone
                        known["pending"], known["gone"] = False, 0
                        found_words = [_taken_or_replaced(content, known)]
                if any(body and rx_time(body) is None
                       for body in (read(item.handle) for item in found)):
                    said.append(f"{named}: of another format, left as it is")
                    reason = reason or FORMAT
                    continue
                if content is not None:
                    known["time"] = rx_time(content)
                    write = _old(known, spec, now)
                    found_words.append(_age(known["time"], now))
                said.append(f"{named}: " + ", ".join(found_words))
                if not write:
                    said[-1] += ", young enough"
                    continue
                try:
                    data = _fetch(spec.url, spec.kept_as, lambda d, s=spec: rx_served(d, s))
                except NotUpdated as e:
                    reason = reason or e.reason
                    said[-1] += ", Garmin's file not had"
                    continue
                theirs, ours = known.get("time"), rx_time(data)
                if content is not None and isinstance(theirs, int) and ours <= theirs:
                    said[-1] += ", Garmin's file not newer"
                    continue
                _rx_write(session, store, folder, items, spec, data)
                known.update(time=ours, pending=True, sha=_sha(data),
                             raw=_sha(zlib.decompress(data, wbits=31)), connection=key)
                known.pop("size", None)  # of a record made before: no longer read
                written += len(data)
                said[-1] += (f", Garmin's file written ({applog.size(len(data))}, "
                             f"{sha_words(data)}, its first bytes read back)")
    except DeviceNotResponding:
        raise
    except DeviceBusy:  # no session was had: nothing was tried to be written
        log.info("satellite data: no session of our own now, the device is busy: nothing checked")
        return _failed(unit_id, state, HIDDEN, apply)
    except DeviceError as e:
        said.append(f"stopped: not written ({type(e).__name__})")
        log.info("satellite data: in a session of our own: %s", "; ".join(said))
        return _failed(unit_id, state, WRITE, apply)
    log.info("satellite data: in a session of our own: %s", "; ".join(said))
    if written:
        state.written_at, state.error, state.current = time.time(), None, False
        save(unit_id, state)
        return Result("updated", size=written)
    if reason is not None:
        return _failed(unit_id, state, reason, apply)
    state.current, state.error = True, None
    save(unit_id, state)
    return Result("current")
