""""Universal" maps (TopoActive, base maps, CourseView, Ski) for watches.

As in Garmin Express: the server returns the maps assigned to the device, the client
downloads the first file of a map, activates the map on the server (the response contains .gma
unlock files), downloads its other files and writes everything to the watch (`write_order`). A
file other maps use is never deleted. A map written or removed waits until the device is unplugged
(`mark_waiting`): only then does the device take it in.

There is no license circumvention here: only what the server offers for this device is
installed. A map Garmin does not offer in the country of the Garmin account (its
"restriction") is not installed or updated; when that country is not known, it is only marked.
"""

from __future__ import annotations

import base64
import contextlib
import hashlib
import logging
import posixpath
import re
import shutil
import time
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import NamedTuple

from openexpress import (
    answers,
    applog,
    awake,
    cache,
    download,
    hidden_folders,
    netstatus,
    paths,
    updates,
)
from openexpress.connect import ApiError, unexpected_answer_text
from openexpress.device.storage import DeviceError, DeviceNotResponding, Storage, connection
from openexpress.errors import UserFacingError
from openexpress.i18n import _, country_name, human_size
from openexpress.progress import (
    Step,
    Waiting,
    byte_steps,
    checking_text,
    copying_text,
    downloading_text,
    say_to,
)

log = logging.getLogger(__name__)

SPACE_MARGIN = 50 * 1024 * 1024
# How fast a map is written and read back whole into a folder a car navigator hides, at the
# slowest measured (a software update of 64.7 MB on a Drive 53 EX, written and read back in
# 9.4 s): only for the estimate of the trial, which errs on the long side.
TRIAL_PACE = 6_900_000  # bytes a second
WAIT_INSTALL, WAIT_REMOVE = "install", "remove"
# Writing an unlock file the device refused is tried again after a pause, as Garmin Express
# does: one try and five more.
UNLOCK_TRIES = 6
UNLOCK_PAUSE_S = 5
# The activation of a map that failed, whatever the error, is tried again after a pause, as
# Garmin Express does: one try and three more.
ACTIVATION_TRIES = 4
ACTIVATION_PAUSE_S = 5


class MapError(UserFacingError):
    pass


class ActivationFailed(MapError):
    """Garmin's server did not activate the map (`error`: what the last request said): nothing on
    the device was changed, and what was downloaded stays in the cache. Another map may still be
    installed."""

    def __init__(self, error) -> None:
        # TRANSLATORS: error of a map install or update, in the window and on the command line. To
        # activate a map: to ask Garmin's server for the file that unlocks it on this device;
        # {error}: the name of the request and what went wrong, e.g. "Map activation: server
        # error (HTTP 500)"; "what was downloaded": the files of the map on this computer
        super().__init__(_("Garmin's server did not activate the map ({error}). Nothing on the "
                           "device was changed, and what was downloaded is kept. Try again "
                           "later.").format(error=error))


@dataclass(frozen=True)
class CleanupRule:
    """A rule of the map service for old files ("directoriesToRemove"): a folder of the
    device, one on its memory card, a pattern of file names and what it is for."""

    path: str | None
    external_path: str | None
    file_match: str | None
    description: str | None


@dataclass(frozen=True)
class CleanupFile:
    """A file a cleanup rule would take (cleanup_plan)."""

    path: str
    size: int


@dataclass(frozen=True)
class OldFile:
    """A file Garmin's server lists to remove apart from its maps (leftovers)."""

    path: str
    size: int


@dataclass
class MapFile:
    device_path: str
    url: str
    md5: str | None
    size: int
    # "006-D1234-19": the same for every version of the file but for its end, which goes up with
    # the version (_numbered); "" when the server gives none.
    part_number: str = ""


@dataclass
class UniversalMap:
    name: str
    map_type: str
    state: int
    is_reinstall: bool
    can_uninstall: bool
    version: str
    region: str
    identifier: dict
    files: list[MapFile]
    files_to_remove: list[str]
    hosts: list[str]
    eula_urls: list[str] = field(default_factory=list)
    # False when the server did not provide a usable download for every file, or two of them would
    # go to one place; `unavailable` then says why: MISSING_FILE, BAD_CHECKSUM or PATH_CONFLICT.
    installable: bool = True
    unavailable: str | None = None
    # WAIT_INSTALL or WAIT_REMOVE: written to or removed from the device, which takes it in
    # only when it is unplugged (see mark_waiting); None otherwise.
    waiting: str | None = None
    # Listed by the server, and no folder of its files is seen on the device (a car navigator
    # hides its .System from MTP), nor read through openExpress's own session: its state cannot
    # be read, and nothing is done with it.
    unseen: bool = False
    # The folder of the device's top level its files go to when ordinary MTP does not show it
    # (mark_waiting): nothing is installed or removed there, except by the command line's
    # trial; its files are known only when that folder was read through openExpress's own
    # session (hidden_folders).
    hidden_folder: str | None = None
    # The folder its files go to when the device hides it inside a folder the listing shows
    # (mark_waiting with the device: the rule of the updates, updates.hidden_inside): maps are
    # not written there, the command line's trial included, so it is refused before anything.
    hidden_inside: str | None = None
    # The country Garmin does not offer the map in ("restriction", type "Country"; upper
    # case), and whether that is the account's country (apply_country): True, False (no
    # restriction, or another country), None (restricted, the account's country not known).
    restricted_in: str | None = None
    restricted: bool | None = False
    # The cleanup rules of the answer, for every map as Garmin Express keeps them (only
    # shown: cleanup_plan).
    cleanup_rules: tuple[CleanupRule, ...] = ()
    # The files the answer lists to remove apart from its maps, for every map too (leftovers).
    old_files: tuple[OldFile, ...] = ()
    # Where each file is written, by the path the server gives (written_as); None: all of them
    # where the server says.
    install_paths: dict[str, str] | None = None
    # The size of each old file the server lists to remove, by its path in lower case, as far as it
    # gives one; with `older_maps` only.
    old_sizes: dict[str, int] = field(default_factory=dict)
    # An install would write over a file of another map on the device (mark_waiting), so it is
    # refused.
    replaces_other: bool = False
    # The size of each of its files on the device (also those a newer version removes, and, of a
    # map on the device, those GarminDevice.xml lists in another version), by its path in lower
    # case, as mark_waiting found them; None when they are not known (not
    # checked against the device, its listing failed, or a folder of its files is hidden and
    # was not read).
    device_sizes: dict[str, int] | None = None
    # A map in a folder the device hides that was being written and stopped (mark_waiting): some
    # of its old files gone or some of its new ones there, not all of them: incomplete.
    partly_written: bool = False
    # A map the server does not see on the device (state 0: its GarminDevice.xml does not list
    # it): how many of its files are on the device in another size than the one offered
    # (mark_waiting), the files of the maps the server sees there left out. Any: another version
    # of it, not known which, so it is not offered (passed_over).
    other_sizes: int = 0
    # A map the server calls not installed while the device lists its image in a later version
    # (mark_waiting): Garmin's server answers from an older and a newer catalog by turns, and the
    # older one does not know the files of the newer version. Its state is then 3, as the server
    # gives it when it does know them.
    newer_listed: bool = False
    # Those of its files, by their paths in lower case, that an install leaves as they are on the
    # device (mark_waiting): a map newer there has them too, and the answer knows only their
    # older version.
    left: frozenset[str] = frozenset()
    # Of a map newer on the device than the answer knows (state 3): its files there, as
    # GarminDevice.xml lists them under the part numbers of its files, and its unlock file
    # (mark_waiting); empty while not all of them are known, when it is not removed (removable).
    newer_files: tuple[str, ...] = ()
    # Set by check for UniversalDetect with only the older family of preprogrammed maps.
    # Such a device also gets .unl files when the server and device names already agree.
    older_maps: bool = False

    # The states of the server ("installationState"): 0 not installed, 1 installed, 2 partly
    # on the device, 3 a newer version on the device (also newer_listed).

    @property
    def listed(self) -> bool:
        """The server sees the map, or a part of it, on the device."""
        return self.state in (1, 2, 3)

    @property
    def installed(self) -> bool:
        """Installed as far as the server knows: a map partly on the device is not."""
        return self.state in (1, 3)

    @property
    def incomplete(self) -> bool:
        """Partly on the device (as the server knows it, or written partly into a folder the
        device hides): shown there, to be installed again (never an update)."""
        return ((self.state == 2 or self.partly_written) and self.waiting is None
                and not self.unseen)

    @property
    def would_update(self) -> bool:
        """The server has a version of an installed map (not one partly there) that the device
        does not have; never a newer version on the device, which an update would replace
        with the older one."""
        return (self.state == 1 and not self.is_reinstall and self.waiting is None
                and not self.unseen and not self.partly_written)

    @property
    def update_available(self) -> bool:
        """An update to offer: not of a map Garmin does not offer in the account's country."""
        return self.would_update and self.restricted is not True

    @property
    def newer_on_device(self) -> bool:
        """The device has a newer version of the map than the one the server offers: the
        version, files and sizes of the answer are then those of the server's older version,
        not of the files on the device."""
        return (self.state == 3 and self.waiting is None and not self.unseen
                and not self.partly_written)

    @property
    def removable(self) -> bool:
        """Offered for removal: as Garmin's server says; a map newer on the device than its
        answer knows only when the device told which files are the map's, as the answer names
        those of the older version and part of the map would stay (as with Garmin Express)."""
        return self.can_uninstall and (self.state != 3 or bool(self.newer_files))

    @property
    def passed_over(self) -> bool:
        """Not offered (the Maps page, `openexpress maps`): a map the device does not list, of
        which a file is on the device in another size, may be a newer version than Garmin's
        (a watch leaves things out of its list for a while after it is plugged in). Named by
        itself, it is the user's own choice."""
        return self.other_sizes > 0

    @property
    def occupies(self) -> bool:
        """Its files are on the device for good: listed and not waiting to be removed, or
        written and waiting to be taken in. Only shown ("Maps use"); which files are kept
        when a map is removed is decided by protected_files."""
        return (self.listed and self.waiting != WAIT_REMOVE) or self.waiting == WAIT_INSTALL

    @property
    def keeps_files(self) -> bool:
        """Its files are kept when another map is removed or rewritten: listed as far as the
        server knows (also partly), or written and waiting to be taken in. A map that looks
        removed still counts: a shared file is kept rather than lost."""
        return self.listed or self.waiting == WAIT_INSTALL

    @property
    def all_paths(self) -> list[str]:
        """Every file the server names for the map, as it spells them: those of the map and
        those a newer version of it removes."""
        return [*(f.device_path for f in self.files), *self.files_to_remove]

    @property
    def device_paths(self) -> list[str]:
        """The places of its files on the device: where an install writes them, and the old files
        the server names; with `older_maps` the code beside each image too."""
        found = [*(written_as(self, f) for f in self.files), *self.files_to_remove]
        return found + (_code_files(found) if self.older_maps else [])

    @property
    def in_place(self) -> bool:
        """Its files on the device are those of the answer: up to date, or written and waiting to
        be taken in."""
        return self.waiting == WAIT_INSTALL or (
            self.state == 1 and self.is_reinstall and self.waiting is None)

    @property
    def needs(self) -> frozenset[str]:
        """The files the map uses in the version on the device, by their paths in lower case. Of
        a map that is up to date, or written and waiting to be taken in: its files and its unlock
        file. Garmin's server may name others among its files to remove (a terrain file its
        version before shared with other maps): those it does not need. Of any other map all the
        server names: what its version on the device uses is only known from that list; of one
        newer there than the server knows also its files there."""
        if self.in_place:
            return frozenset([*self.writes,
                              *(p.casefold() for p in self.files_to_remove
                                if p.casefold().endswith(".gma"))])
        return frozenset([*self.writes, *(p.casefold() for p in self.all_paths),
                          *(self.device_sizes or {} if self.state == 3 else {})])

    @property
    def writes(self) -> frozenset[str]:
        """The paths an install writes, by their lower case: those the server names, or those
        they replace (`install_paths`, a map written over the map the device already has)."""
        return frozenset(written_as(self, f).casefold() for f in self.files)

    @property
    def size(self) -> int:
        return sum(f.size for f in self.files)

    @property
    def to_write(self) -> list[MapFile]:
        """The files an install downloads and writes: all but those it leaves on the device."""
        return [f for f in self.files if written_as(self, f).casefold() not in self.left]

    @property
    def write_size(self) -> int:
        return sum(f.size for f in self.to_write)

    @property
    def status(self) -> str:
        if self.unseen:
            # TRANSLATORS: map status (`openexpress maps`): the device hides the folder of the
            # map's files from MTP
            return _("cannot be read: openExpress cannot see the folder of its files")
        if self.waiting == WAIT_INSTALL:
            # TRANSLATORS: map status
            return _("will be loaded after the device is unplugged")
        if self.waiting == WAIT_REMOVE:
            return _("will be removed after the device is unplugged")
        if self.incomplete:
            # TRANSLATORS: map status: a part of the map is on the device; it is to be
            # installed again
            return _("incomplete on the device")
        if self.update_available:
            # TRANSLATORS: map status
            return _("update available")
        if self.would_update:  # held back: not offered in the account's country
            # TRANSLATORS: map status
            return _("update not offered in your account's country")
        if self.newer_on_device:
            # TRANSLATORS: map status (the Maps page, `openexpress maps`): the device has a newer
            # version of the map than the one Garmin's server offers for it; {version}: Garmin's
            # version, e.g. 9.0
            return _("newer than version {version} Garmin offers").format(version=self.version)
        if self.installed:
            # TRANSLATORS: map status
            return _("up to date")
        if self.restricted is True:
            # TRANSLATORS: map status (Garmin does not offer it in the account's country)
            return _("not offered in your account's country")
        # TRANSLATORS: map status (can be installed)
        return _("available")


def update_words(m: UniversalMap) -> list[str]:
    """An update of `m` in the words of its row on the Maps page and of `openexpress maps`: the
    version Garmin offers and what it downloads, those of the update and not of the map on the
    device."""
    # TRANSLATORS: on the Maps page and in `openexpress maps`, for a map with an update:
    # {version} the version Garmin offers, e.g. 2027.20
    available = _("{version} available").format(version=m.version)
    # TRANSLATORS: on the Maps page and in `openexpress maps`, for a map with an update, and in
    # the question before a map partly on the device is installed again: {size} what is
    # downloaded, e.g. 8.3 GB
    download = _("{size} to download").format(size=human_size(m.size))
    return [available, download]


def _device_path(name: str) -> str:
    """Turn a path from the server into a device path ("\\" becomes "/")."""
    return name.replace("\\", "/")


def _hosts(dh: dict | None) -> list[str]:
    dh = dh or {}
    hosts = [dh.get("foregroundprimaryhost"), *(dh.get("failoverhosts") or []),
             dh.get("backgroundprimaryhost")]
    out: list[str] = []
    for h in hosts:
        if h and h not in out:
            out.append(h if h.endswith("/") else h + "/")
    # HTTPS first (MD5 checks integrity anyway, but there is no reason to use HTTP).
    return sorted(out, key=lambda h: not h.startswith("https://"))


def no_maps_message() -> str:
    return _("No maps are available for this device.")


# A UniversalDetect device may list numbered regional variants of PreProgrammedMaps.
# PreProgrammedNamedMaps takes precedence when the device declares both families.
NAMED_MAPS = "preprogrammednamedmaps"
OLDER_MAPS = re.compile(r"preprogrammedmaps[0-9]*")


class MapsNotSupported(MapError):
    """Garmin serves the maps of the device another way than the universal map service, the
    only one this program asks: no map check. `map_update_type`: the word unit-info gives
    (e.g. "Gemini"), for the Maps page to name it; None when it gives none, or no word."""

    def __init__(self, map_update_type: str | None = None) -> None:
        super().__init__(_("Map updates for this device are not supported yet."))
        self.map_update_type = map_update_type


class DeviceHasNoMaps(MapsNotSupported):
    """Garmin's universal map service does not serve the device, and nothing it declares may
    be maps either (declares_maps): it has none, rather than maps this program does not
    update yet (a Venu 2, a Varia)."""

    def __init__(self) -> None:
        MapError.__init__(self, _("This device has no maps."))
        self.map_update_type = None


# The data types of a device's GarminDevice.xml known to be no maps: by them a device whose
# maps Garmin serves another way is told apart from one without maps. Maps come under many
# names (NMaps, BaseMaps, PedestrianMaps, BirdsEye, PreProgrammedDEMMaps, ManifestGmf…), so
# any other data type may be maps. Points of interest (CustomPOI) are no maps.
NO_MAP_DATATYPES = frozenset(name.casefold() for name in (
    "BLELogs", "CustomPOI", "ErrorShutdownReports", "ExpressRequest", "FITBinary", "GPSData",
    "KPI", "LiveActivity", "PROMPT_FILE", "RAMDump", "TranslatedText", "UHCConfig",
    "ULFConfig", "ULFLogs", "UpdateMetadata", "WiFiConfiguration"))
NO_MAP_DATATYPE_PREFIXES = tuple(prefix.casefold() for prefix in (
    "FIT_TYPE_", "WELLNESS_TYPE_", "ACTIVITY_", "BACKUP_", "MEDIA_", "IQ", "Ephemeris"))


def may_be_maps(datatype: str) -> bool:
    """Whether a data type of GarminDevice.xml may be maps: any but those known to be no maps."""
    name = datatype.casefold()
    return name not in NO_MAP_DATATYPES and not name.startswith(NO_MAP_DATATYPE_PREFIXES)


def declares_maps(device) -> bool:
    """Whether the device's GarminDevice.xml declares a data type that may be maps."""
    return any(may_be_maps(name) for name in device.datatypes())


def no_maps_on_device_text() -> str:
    # TRANSLATORS: subtitle of the row "Maps" of the device page and the words of the Maps
    # page of a device without maps, without a full stop
    return _("This device has no maps")


def not_supported_text() -> str:
    # TRANSLATORS: subtitle of the row "Maps" and title of the Maps page, without a full stop
    return _("Map updates for this device are not supported yet")


def universal_serves(map_update_type, device) -> bool:
    """Whether the universal map service serves the device, from what unit-info says of it
    (mapUpdateType): Universal, or UniversalDetect while the device declares a family of
    preprogrammed maps the universal service updates: PreProgrammedNamedMaps (the current
    devices) or PreProgrammedMaps and its numbered regional variants (the older ones, such as
    the fēnix 6S Pro Solar). Anything else (Gemini, LegacyRmu, Unknown, none given) is served
    another way."""
    said = map_update_type.casefold() if isinstance(map_update_type, str) else None
    if said == "universal":
        return True
    if said != "universaldetect":
        return False
    return any(name == NAMED_MAPS or OLDER_MAPS.fullmatch(name)
               for name in map(str.casefold, device.datatypes()))


def check(client, device, ask=None, country=None) -> tuple[list[UniversalMap], int]:
    """The maps of the device and the count of listed maps (read_maps), restrictions applied;
    MapsNotSupported when unit-info says the universal map service does not serve it
    (DeviceHasNoMaps when nothing the device declares may be maps either). `ask`
    gives unit-info's answer (the window: service.unit_info); none: it is asked here.
    `country` gives the account's country, asked only when a map is restricted to one; none:
    such a map is only marked."""
    # A failed unit-info fails the check: without it, which service serves the device is not
    # known.
    if ask is not None:
        info = ask()
    else:
        info = client.unit_info(device.unit_id, device.part_number) if device.unit_id else {}
    value = info.get("mapupdatetype") if isinstance(info, dict) else None
    if value is None or value == "":
        said = "none given"
    else:  # a word as Garmin gives it; an answer of another shape by its type, not quoted
        said = value[:40] if isinstance(value, str) else type(value).__name__
    if not universal_serves(value, device):
        if not declares_maps(device):
            log.info("maps: map update type %s for %s: the device declares no maps, no map "
                     "check", said, device.part_number)
            raise DeviceHasNoMaps()
        log.info("maps: map update type %s for %s: map updates not supported, no map check",
                 said, device.part_number)
        raise MapsNotSupported(value[:40] if isinstance(value, str) and value else None)
    with answers.told() as sources:
        answer = client.universal_maps(device.raw)
    log.info("maps: map update type %s for %s: the universal map service's answer, %s", said,
             device.part_number, sources[-1] if sources else "asked now")
    # For UniversalDetect, universal_serves has already required one of the two
    # families. Only the older family alone uses the device's names and .unl files.
    older = (isinstance(value, str) and value.casefold() == "universaldetect"
             and NAMED_MAPS not in map(str.casefold, device.datatypes()))
    found = read_maps(answer, older_device=device if older else None)
    apply_restrictions(found[0], country)
    return found


def apply_country(maps: list[UniversalMap], country: str | None) -> None:
    """Whether each map with a restriction is not offered in `country` (the account's; None:
    not known, the map is only marked)."""
    for m in maps:
        if m.restricted_in is not None:
            m.restricted = None if not country else country.upper() == m.restricted_in


def apply_restrictions(maps: list[UniversalMap], country=None) -> None:
    """The account's country asked (`country()`, None: it cannot be) only when a map has a
    restriction, and applied; one line in the log, without the country."""
    restricted = [m for m in maps if m.restricted_in is not None]
    if not restricted:
        log.info("maps: 0 maps restricted by country")
        return
    # Garmin Express takes the country from the address of the computer; here it is the
    # account's profile.
    code = country() if country is not None else None
    apply_country(maps, code)
    log.info("maps: %d maps restricted by country; the account's country: %s; %d apply",
             len(restricted), "known" if code else "unknown",
             sum(1 for m in restricted if m.restricted is True))


def restriction_note(m: UniversalMap) -> str | None:
    """The mark of a map restricted in a country when the account's country is not known (it
    is neither held back nor hidden); None otherwise."""
    if m.restricted_in is None or m.restricted is not None:
        return None
    # TRANSLATORS: {country} is the name of a country, e.g. South Korea
    return _("Garmin does not offer this map in this country: {country}").format(
        country=country_name(m.restricted_in))


def _restriction(m: dict) -> str | None:
    """The country of the restriction of a map in the server's answer (type "Country" with a
    country; upper case); anything else is not applied, and said in the log by its kind."""
    value = m.get("restriction")
    if value is None:
        return None
    if isinstance(value, dict) and str(value.get("restrictiontype") or "").casefold() == "country":
        country = value.get("country")
        if isinstance(country, str) and country.strip():
            return country.strip().upper()[:8]
    kind = value.get("restrictiontype") if isinstance(value, dict) else type(value).__name__
    log.info("maps: a restriction of another kind (%s), not applied", str(kind)[:40])
    return None


def _listed(response) -> list:
    """The maps as the server lists them. An answer without a list of maps (an empty body,
    another object) is an error, so that a failure is never taken for "no maps"."""
    listed = response.get("maps") if isinstance(response, dict) else None
    if not isinstance(listed, list):
        raise ApiError(unexpected_answer_text(_("Map check")))
    return listed


def read_maps(response: dict, *, older_device=None) -> tuple[list[UniversalMap], int]:
    """The maps in the server's answer, and how many maps the answer listed: a map without
    anything to install is listed, but not read. Zero means the server has no maps for the
    device. The cleanup rules of the answer, and the old files it lists apart from the maps, go
    with every map. Only check supplies `older_device`, after reading unit-info."""
    maps = parse_maps(response, older_device=older_device)
    rules = _cleanup_rules(response)
    old = tuple(OldFile(_device_path(f["filename"]), int(f.get("sizeinbytes") or 0))
                for f in response.get("filestoremove") or [] if f.get("filename"))
    for m in maps:
        m.cleanup_rules, m.old_files = rules, old
    return maps, len(_listed(response))


def _text(value) -> str | None:
    return value.strip()[:200] if isinstance(value, str) and value.strip() else None


def _cleanup_rules(response) -> tuple[CleanupRule, ...]:
    listed = response.get("directoriestoremove") if isinstance(response, dict) else None
    rules = tuple(CleanupRule(_text(r.get("path")), _text(r.get("externalpath")),
                              _text(r.get("filematch")), _text(r.get("description")))
                  for r in listed or [] if isinstance(r, dict)) if isinstance(listed,
                                                                               list) else ()
    if not rules:
        log.info("maps: 0 cleanup rules")
    for n, r in enumerate(rules, 1):
        # Garmin's own words of what to remove; the log filter masks what it masks anywhere.
        log.info("maps: cleanup rule %d: folder %r, memory card %r, files %r, description %r",
                 n, *(v[:80] if v else v for v in (r.path, r.external_path, r.file_match,
                                                   r.description)))
    return rules


# A pattern of a cleanup rule read as whole file names: these characters only, "*" any run
# of them (Garmin Express reads the rest as a regular expression, anywhere in the name).
_PATTERN = re.compile(r"[A-Za-z0-9._\- *]+")


def _rule_matcher(pattern: str | None):
    if not pattern or not _PATTERN.fullmatch(pattern) or not pattern.strip("* "):
        return None
    regex = "".join(".*" if c == "*" else re.escape(c) for c in pattern)
    return re.compile(regex, re.IGNORECASE)


def _rule_folder(path: str | None) -> str | None:
    if not path:
        return None
    parts = path.replace("\\", "/").strip("/").split("/")
    if not parts or any(p in ("", ".", "..") for p in parts):
        return None
    return "/".join(parts)


def cleanup_plan(storage: Storage, device, maps: list[UniversalMap]) -> list[CleanupFile]:
    """The files the cleanup rules of the answer would take, read safely (the limits below).
    Only shown: nothing is deleted. A folder that cannot be read gives no plan."""
    from openexpress import ownmaps

    rules = maps[0].cleanup_rules if maps else ()
    if not rules:
        return []
    named = ownmaps.garmin_paths(maps)
    # Only in a folder of the files of the answer's maps (or the device's map folder), only
    # with the extension of such a file.
    folders = {posixpath.dirname(p) for p in named}
    own_folder = ownmaps.map_dir(device)
    if own_folder:
        folders.add(own_folder.casefold())
    extensions = {posixpath.splitext(p)[1] for p in named} - {"", ".xml"}
    found: dict[str, CleanupFile] = {}
    skipped = 0
    try:
        own = {o.path.casefold() for o in ownmaps.list_own(device, storage, maps)}
        copied = ownmaps.recorded_names(device)
        for rule in rules:
            match, folder = _rule_matcher(rule.file_match), _rule_folder(rule.path)
            why = ("pattern" if match is None else "memory card" if folder is None
                   and rule.external_path and not rule.path else "folder"
                   if folder is None or folder.casefold() not in folders else None)
            if why is not None:
                skipped += 1
                log.info("maps: a cleanup rule was skipped (%s)", why)
                continue
            real = storage.resolve(folder)
            if real is None:
                continue
            for entry in storage.listdir(real):
                path = f"{real}/{entry.name}"
                low = entry.name.casefold()
                # Whole names only, and never a file the server names for a map, a map of your
                # own, a map file the server does not know (it has the header of one),
                # GarminDevice.xml or an update.
                if (entry.is_dir or not match.fullmatch(entry.name)
                        or posixpath.splitext(low)[1] not in extensions
                        or path.casefold() in named or path.casefold() in own
                        or low in copied or low == "garmindevice.xml"
                        or low.startswith("gupdate.")
                        or (low.endswith(".img") and ownmaps.read_title(
                            storage.read_start(path, ownmaps.HEADER_SIZE)) is not None)):
                    continue
                found.setdefault(path.casefold(), CleanupFile(path, entry.size))
    except DeviceNotResponding:
        raise
    except DeviceError as e:
        log.info("maps: the cleanup rules could not be checked (%s)", type(e).__name__)
        return []
    log.info("maps: %d cleanup rules, %d files match (%d rules skipped)", len(rules),
             len(found), skipped)
    return sorted(found.values(), key=lambda f: f.path.casefold())


def cleanup_lines(files: list[CleanupFile]) -> list[str]:
    """What the questions and the command line say of `files`: a heading, the files and that
    openExpress leaves them; nothing without files."""
    if not files:
        return []
    return [_("Old files Garmin asks to remove:"), *(f.path for f in files),
            _("openExpress does not remove these files yet.")]


# Why a map cannot be installed, as determined when reading the catalog.
MISSING_FILE, BAD_CHECKSUM = "missing-file", "bad-checksum"
PATH_CONFLICT = "path-conflict"


def can_install(m: UniversalMap, hidden_trial: bool = False) -> bool:
    """Whether the server gave a usable, checked download for every file of `m`, Garmin
    offers it in the account's country, and its files go to folders ordinary MTP shows - or,
    with `hidden_trial` (the command line's trial), to a folder of the top level the device
    hides that openExpress's own session read; never to one it hides inside a seen one."""
    return (m.installable and bool(m.files) and m.restricted is not True
            and not m.replaces_other and m.hidden_inside is None
            and (m.hidden_folder is None or (hidden_trial and m.device_sizes is not None)))


def cannot_install_reason(m: UniversalMap) -> str:
    """The same reason as cannot_install_message, short, for the line under the map's name."""
    if m.replaces_other:
        return _("Cannot be installed: it would replace a file of another map on the device")
    if m.unavailable == PATH_CONFLICT:
        return _("Cannot be installed: two map files would use the same path")
    if m.hidden_folder is not None:
        return not_installed_into(m.hidden_folder)
    if m.hidden_inside is not None:
        return not_installed_hidden_inside(m.hidden_inside)
    if m.restricted is True:
        return _("Cannot be installed: Garmin does not offer this map in your account's "
                 "country")
    if m.unavailable == BAD_CHECKSUM:
        return _("Cannot be installed: the server gave an invalid checksum for one of its "
                 "files")
    return _("Cannot be installed: the server did not provide all of its files")


def cannot_install_message(m: UniversalMap, hidden_trial: bool = False) -> str:
    """Why `m` cannot be installed, the same words in the command line and the window;
    `hidden_trial`: the reasons of the server and the account only (the trial installs into a
    folder the device hides)."""
    if m.replaces_other:
        # TRANSLATORS: error of a map install: the file it would write is, on the device, a file of
        # another map
        return _("Map “{name}” cannot be installed: it would replace a file of another map on the "
                 "device.").format(name=m.name)
    if m.unavailable == PATH_CONFLICT:
        return _("Map “{name}” cannot be installed: two files would use the same path "
                 "on the device.").format(name=m.name)
    if not hidden_trial and m.hidden_folder is not None:
        # TRANSLATORS: {folder}: a folder the device hides from the file manager, e.g.
        # .System
        return _("Map “{name}” cannot be installed: openExpress does not install maps into "
                 "the folder {folder} yet.").format(name=m.name, folder=m.hidden_folder)
    if m.hidden_inside is not None:
        # TRANSLATORS: {folder}: a folder the device hides inside a folder the file manager
        # shows, e.g. GARMIN/RegionMaps
        return _("Map “{name}” cannot be installed: the device hides the folder {folder} from "
                 "the file manager, and openExpress does not install maps there yet.").format(
            name=m.name, folder=m.hidden_inside)
    if m.restricted is True:
        return _("Map “{name}” cannot be installed: Garmin does not offer it in your account's "
                 "country ({country}).").format(name=m.name,
                                                country=country_name(m.restricted_in))
    if m.unavailable == BAD_CHECKSUM:
        return _("Map “{name}” cannot be installed: the server gave an invalid checksum for "
                 "one of its files.").format(name=m.name)
    return _("Map “{name}” cannot be installed: the server did not provide "
             "all of its files.").format(name=m.name)


def _retarget(old: list[dict], files: list[MapFile], listed: dict[str, list[ListedFile]],
              ) -> dict[str, str] | None:
    """Where a map's files are written on a device of the older family (install_paths): over the
    file of the same map the device lists, in the version offered or an older one, as the server's
    names for such a device change from one answer to the next. The entry with a version comes
    first (one without a version may name a file that is not there), then the newest. A file the
    device does not list goes over its older version among the `old` files of the answer, when
    there is exactly one; else where the server says."""
    given = {f.device_path.casefold() for f in files}
    older_of: dict[str, set[tuple[int, str]]] = {}
    for entry in old:
        path = _device_path(entry["filename"])
        number = _numbered(str(entry.get("partnumber") or ""))
        # One with a name the answer offers is the file on the device that is written over as it is.
        if number is not None and path.casefold() not in given:
            older_of.setdefault(number[0], set()).add((number[1], path))
    places: dict[str, str] = {}
    for f in files:
        base, end = _numbered(f.part_number) or ("", 0)
        own = [e for e in listed.get(base, ()) if e.place is not None and e.end <= end]
        older = [path for old_end, path in older_of.get(base, ()) if old_end < end]
        if own:
            places[f.device_path] = max(own, key=lambda e: (e.versioned, e.end)).place
        elif len(older) == 1:
            places[f.device_path] = older[0]
    return places if any(k != v for k, v in places.items()) else None


def parse_maps(response: dict, *, older_device=None) -> list[UniversalMap]:
    """The maps the answer offers. Their files go where the server says, or, for `older_device`
    (check: a device of the older family), where the device has them (_retarget)."""
    older = older_device is not None
    on_device = _listed_files(older_device)
    out = []
    for m in _listed(response):
        options = m.get("installoptions") or []
        opt = next((o for o in options if o.get("ispreferred")), options[0] if options else None)
        if opt is None:
            continue
        files = []
        unchecked = 0  # files without an MD5 the program can read
        listed = opt.get("files") or []
        for f in listed:
            deliv = next(
                (d for d in f.get("deliverableoptions") or [] if d.get("type") in (1, None)),
                None,
            )
            if not deliv or not f.get("filename") or not (deliv.get("url") or ""):
                continue
            md5 = download.normalize_md5(deliv.get("md5"))
            if md5 is None:
                # Never downloaded without its check: the map cannot be installed. The file
                # stays listed: its name is still Garmin's (own maps, removals).
                unchecked += 1
            files.append(MapFile(
                device_path=_device_path(f["filename"]),
                url=deliv.get("url") or "",
                md5=md5,
                size=int(deliv.get("sizeinbytes") or 0),
                part_number=str(f.get("partnumber") or ""),
            ))
        if unchecked:
            log.info("maps: the server gave no valid MD5 for %d file(s) of %s; it cannot be "
                     "installed", unchecked, m.get("displayname") or "a map")
        rel = m.get("release") or {}
        region = (m.get("geographicregion") or {}).get("title") or ""
        missing = not files or len(files) != len(listed)
        old_entries = [f for f in m.get("filestoremove") or [] if f.get("filename")]
        item = UniversalMap(
            name=m.get("displayname") or rel.get("productgroupname") or "?",
            map_type=m.get("maptype") or "",
            state=int(m.get("installationstate") or 0),
            is_reinstall=bool(m.get("isreinstall")),
            can_uninstall=bool(m.get("canuninstall")),
            version=f"{rel.get('majorversion', '?')}.{rel.get('minorversion', '?')}",
            region=region,
            identifier=opt.get("identifier") or {},
            files=files,
            files_to_remove=[_device_path(f["filename"]) for f in old_entries],
            hosts=_hosts(m.get("downloadhosts")),
            eula_urls=list(m.get("eulaurls") or []),
            installable=not missing and not unchecked,
            older_maps=older,
            unavailable=MISSING_FILE if missing else BAD_CHECKSUM if unchecked else None,
            restricted_in=(restricted_in := _restriction(m)),
            restricted=None if restricted_in else False,
            install_paths=_retarget(old_entries, files, on_device) if older else None,
            old_sizes={_device_path(f["filename"]).casefold(): int(f["sizeinbytes"])
                       for f in old_entries if older and f.get("sizeinbytes")},
        )
        # Also a file that an install leaves as it is needs a place of its own.
        if older and len(item.writes) < len(files):
            item.installable = False
            item.unavailable = PATH_CONFLICT
        out.append(item)
    return out


def find(maps: list[UniversalMap], name: str) -> UniversalMap:
    exact = [m for m in maps if m.name.casefold() == name.casefold()]
    if exact:
        return exact[0]
    partial = [m for m in maps if name.casefold() in m.name.casefold()]
    if len(partial) == 1:
        return partial[0]
    if not partial:
        raise MapError(_("No map named “{name}”").format(name=name))
    raise MapError(_("Ambiguous name, matches: {names}")
                   .format(names="; ".join(m.name for m in partial)))


_NUMBERED = re.compile(r"(.+)-(\d+)")


def _numbered(part_number) -> tuple[str, int] | None:
    """A part number as what every version of the file has in common and its end, the version;
    None for anything else."""
    found = _NUMBERED.fullmatch(part_number) if isinstance(part_number, str) else None
    return (found[1], int(found[2])) if found else None


class ListedFile(NamedTuple):
    """A file GarminDevice.xml lists."""
    end: int  # of its part number, the version (_numbered)
    path: str  # in lower case
    place: str | None  # the path as the device spells it; None: the entry names no file in a folder
    versioned: bool  # listed with a version, not 0.00


def _listed_files(device) -> dict[str, list[ListedFile]]:
    """The files GarminDevice.xml lists, by what the versions of each have in common in their part
    number."""
    out: dict[str, list[ListedFile]] = {}
    for f in getattr(device, "update_files", None) or []:
        number = _numbered(f.part_number)
        if number is not None:
            folder, name = _rule_folder(f.path), _device_path(f.filename)
            path = posixpath.join(_device_path(f.path).strip("/"), f.filename).casefold()
            out.setdefault(number[0], []).append(ListedFile(
                number[1], path,
                None if folder is None or name in ("", ".", "..") or "/" in name
                else posixpath.join(folder, name),
                updates.version_number(f.version) not in (None, (0, 0))))
    return out


def _mark_newer(maps: list[UniversalMap], listed: dict[str, list[ListedFile]]) -> None:
    """Sets `newer_listed` on the maps the server calls not installed whose image the device
    lists (`listed`, _listed_files) in a later version. Only the image tells: other files may be
    those of another map on the device too."""
    for m in maps:
        image = _numbered(m.identifier.get("mapimagepartnumber"))
        if m.state == 0 and image is not None and any(
                e.end > image[1] for e in listed.get(image[0], ())):
            m.newer_listed, m.state = True, 3


def _files_in_any_version(m: UniversalMap, listed: dict[str, list[ListedFile]]) -> set[str]:
    """The files GarminDevice.xml lists (`listed`, _listed_files) under the part numbers of the
    files of `m`, whatever their version."""
    numbers = (_numbered(f.part_number) for f in m.files)
    return {e.path for number in numbers if number is not None for e in listed.get(number[0], ())}


def _newer_files(m: UniversalMap, listed: dict[str, list[ListedFile]],
                 present: dict[str, int], spelled: dict[str, str]) -> tuple[str, ...]:
    """UniversalMap.newer_files of a map in state 3: () unless GarminDevice.xml lists a file that
    is there (`present`) for the part number of each of its files (a watch leaves files out of
    its list for a while after it is plugged in). The unlock file is named like the image, which
    GarminDevice.xml does not list."""
    found: list[str] = []
    for f in m.files:
        number = _numbered(f.part_number)
        there = [e.path for e in listed.get(number[0], ()) if e.path in present
                 ] if number is not None else []
        if not there:
            return ()
        found += there
    unlocks = [posixpath.splitext(p)[0] + ".gma" for p in found if p.endswith(".img")]
    return tuple(spelled[p] for p in dict.fromkeys([*found, *unlocks]) if p in present)


def mark_waiting(storage: Storage, maps: list[UniversalMap], device=None) -> None:
    """Sets `waiting` on the maps written to or removed from the device that the device has
    not taken in yet: it does that when it is unplugged, and only then do GarminDevice.xml and
    so Garmin's server know. Read from the files on the device against the server's list,
    nothing remembered; none is marked when the files cannot be listed. With the `device`
    (its GarminDevice.xml): the maps newer there than the server knows (newer_listed), and those
    whose files go to a folder it hides inside a seen one (hidden_inside)."""
    listed = _listed_files(device)
    _mark_newer(maps, listed)
    for m in maps:
        m.hidden_inside = None
        m.waiting = None
        m.unseen = False
        m.device_sizes = None
        m.partly_written = False
        m.other_sizes = 0
        m.newer_files = ()
        m.replaces_other = False
        # Until the files are listed: left rather than replaced, the newer map being there.
        m.left = _shared_with_newer(maps, m)
    wanted = {p for m in maps for p in m.device_paths}
    wanted |= {p for m in maps if m.state == 3 for p in _files_in_any_version(m, listed)}
    present: dict[str, int] = {}  # casefolded path -> size, one listing per folder
    spelled: dict[str, str] = {}  # casefolded path -> the path as the device spells its name
    unseen: set[str] = set()  # casefolded folders the listing does not show
    unread: set[str] = set()  # of those, the hidden ones not read: what they hold is not known
    listing = hidden_folders.kept(storage)  # what this connection read of folders not seen
    try:
        tops = hidden_folders.top_folders(storage)
        for m in maps:
            m.hidden_folder = _top_not_seen(m.device_paths, tops)
        if device is not None:
            _mark_hidden_inside(storage, maps, device)
        # One spelling of each folder, the server's before that of GarminDevice.xml.
        folders = {posixpath.dirname(p).casefold(): posixpath.dirname(p)
                   for p in sorted(wanted, reverse=True)}
        for folder in folders.values():
            if hidden_folders.top_not_seen(folder, tops) is not None:
                # Read through openExpress's own session, or not known.
                read = (listing.entries(folder) if listing is not None
                        and listing.state_of(folder) == hidden_folders.READ else None)
                if read is None:
                    unseen.add(folder.casefold())
                    unread.add(folder.casefold())
                for e in read or []:
                    if not e.is_dir:
                        path = posixpath.join(folder, e.name)
                        present[path.casefold()], spelled[path.casefold()] = e.size, path
                continue
            if storage.resolve(folder, strict=True) is None:
                unseen.add(folder.casefold())
                continue
            for e in storage.listdir(folder):
                if not e.is_dir:
                    path = posixpath.join(folder, e.name)
                    present[path.casefold()], spelled[path.casefold()] = e.size, path
    except DeviceNotResponding:
        raise  # the device stopped answering: nothing more is asked of it
    except Exception as e:  # noqa: BLE001 - only shown: the map check goes on without it
        log.warning("maps: cannot read the map files on the device, none is marked as "
                    "waiting for unplugging: %s", e)
        log_states(storage, maps)
        return
    for m in maps:
        paths = {p.casefold() for p in m.device_paths}
        if not any(posixpath.dirname(p) in unread for p in paths):
            if m.listed:
                # Also in a version the answer does not name (an older catalog of the server's).
                paths |= _files_in_any_version(m, listed)
            if m.state == 3:
                m.newer_files = _newer_files(m, listed, present, spelled)
                paths |= {p.casefold() for p in m.newer_files}
            m.device_sizes = {p: present[p] for p in paths if p in present}
        # One the device does not have is written; in a folder not read that is not known.
        m.left = frozenset(p for p in m.left
                           if p in present or posixpath.dirname(p) in unread)
    for m in maps:
        # Written: the server does not have the map (or has an older version), yet every file
        # of the map is on the device, at the size the server gives (those an install leaves there
        # say nothing).
        if m.unavailable == PATH_CONFLICT:
            continue
        on_device = [present.get(written_as(m, f).casefold()) == f.size for f in m.to_write]
        # An update with the very names of the files installed now cannot be told apart, but by the
        # size of a file it is written over.
        new_names = {written_as(m, f).casefold() for f in m.to_write} - {
            p.casefold() for p in m.files_to_remove}
        told = new_names or (m.older_maps and any(
            m.old_sizes.get(written_as(m, f).casefold(), f.size) != f.size for f in m.to_write))
        if on_device and all(on_device) and (not m.installed or (not m.is_reinstall and told)):
            m.waiting = WAIT_INSTALL
    for m in maps:
        m.replaces_other = m.older_maps and (
            _listed_for_another(m, maps, listed, present) or _written_by_another(m, maps))
    for m in maps:
        m.partly_written = _partly_written(m, maps, present)
    for m in maps:
        if not m.listed and m.waiting is None:
            shared = protected_files(maps, m)
            m.other_sizes = sum(1 for f in m.files
                                if (path := written_as(m, f).casefold()) not in shared
                                and present.get(path, f.size) != f.size)
    removed = []  # decided on the same state for every map, then marked
    for m in maps:
        if not m.listed or m.waiting or m.partly_written:
            continue
        # Removed: the server has the map, yet none of its own files (not used by other maps)
        # is on the device.
        own = m.needs - protected_files(maps, m)
        if own and all(posixpath.dirname(p) in unseen for p in own):
            # No folder of its files is seen: that says nothing of the map.
            m.unseen = True
            continue
        if own and not any(p in present for p in own):
            removed.append(m)
    for m in removed:
        m.waiting = WAIT_REMOVE
    log_states(storage, maps)


def _numbers_by_place(m: UniversalMap, files: list[MapFile]) -> dict[str, str]:
    """The `files` of `m` by the paths they are written to, in lower case: what the versions of
    each have in common in their part number."""
    return {written_as(m, f).casefold(): (_numbered(f.part_number) or (f.part_number, 0))[0]
            for f in files}


def _listed_for_another(m: UniversalMap, maps: list[UniversalMap],
                        listed: dict[str, list[ListedFile]], present: dict[str, int]) -> bool:
    """Whether an install of `m` writes over a file on the device that is listed there under other
    part numbers only. Not when the server names it among the old files of `m` and no other map on
    the device has such a part number: it is then the same map under a new one."""
    owners: dict[str, set[str]] = {}
    for base, files in listed.items():
        for e in files:
            owners.setdefault(e.path, set()).add(base)
    others = {base for other in maps if other is not m and other.listed
              for base in _numbers_by_place(other, other.files).values()}
    old = {p.casefold() for p in m.files_to_remove}
    return any(path in present and path in owners and base not in owners[path]
               and (path not in old or owners[path] & others)
               for path, base in _numbers_by_place(m, m.to_write).items())


def _written_by_another(m: UniversalMap, maps: list[UniversalMap]) -> bool:
    """Whether an install of `m` writes over another file of a map that is in place, also one
    written since the device made its list."""
    own = _numbers_by_place(m, m.to_write)
    return any(own.get(path, base) != base for other in maps if other is not m and other.in_place
               for path, base in _numbers_by_place(other, other.files).items())


def _shared_with_newer(maps: list[UniversalMap], target: UniversalMap) -> frozenset[str]:
    """The files of `target`, by their paths in lower case, that a map newer on the device than
    the server's version has too: the answer is then of an older catalog than the files there.
    None of a map newer there itself, which is never installed."""
    if target.state == 3:
        return frozenset()
    newer = {p.casefold() for m in maps if m.state == 3 for p in m.device_paths}
    return target.writes & newer


def _mark_hidden_inside(storage: Storage, maps: list[UniversalMap], device) -> None:
    """Sets `hidden_inside` on the maps a file of which goes to a folder the device hides
    inside a seen one, by the rule of the updates; only the maps' own folders are asked."""
    folders = [[posixpath.dirname(written_as(m, f)).strip("/").casefold() for f in m.files]
               for m in maps]
    inside = updates.hidden_inside(storage, device, among={p for group in folders for p in group})
    for m, group in zip(maps, folders):
        m.hidden_inside = next((inside[p] for p in group if p in inside), None)
    refused = [m for m in maps if m.hidden_inside is not None]
    if refused:
        log.info("maps: %d go to a folder the device hides inside a seen one (%s): not "
                 "installed there", len(refused),
                 ", ".join(sorted({m.hidden_inside for m in refused}, key=str.casefold)))


def _partly_written(m: UniversalMap, maps: list[UniversalMap], present: dict[str, int]) -> bool:
    """Whether a map in a folder the device hides, read through openExpress's own session, was
    being written and stopped: not all of its files there at their size, while some of its own
    old files are gone, or (not installed) some of its new files are there. Files other maps use
    say nothing."""
    if m.hidden_folder is None or m.device_sizes is None or m.waiting or not m.files:
        return False
    here = [present.get(written_as(m, f).casefold()) == f.size for f in m.to_write]
    if all(here):
        return False
    new = m.writes
    shared = protected_files(maps, m)
    own_old = [p.casefold() for p in m.files_to_remove
               if p.casefold() not in new and p.casefold() not in shared]
    old_gone = any(p not in present for p in own_old)
    return old_gone or (any(here) and not m.installed)


def on_the_device(m: UniversalMap, paths: list[str]) -> list[str]:
    """Those of `paths` that are on the device as mark_waiting found its files (device_sizes):
    a file Garmin lists among the old ones that the device does not have is not removed. All of
    them when its files are not known."""
    if m.device_sizes is None:
        return list(paths)
    return [p for p in paths if p.casefold() in m.device_sizes]


def hidden_space(storage: Storage, m: UniversalMap, removing: list[str]) -> tuple[int, int | None]:
    """(needed, free): the space a map going into a folder the device hides needs there, its old
    files and those it writes over counted as they are removed first, from what openExpress's
    own session read (device_sizes); the device's free space."""
    sizes = m.device_sizes or {}
    gone = {p.casefold() for p in removing} | {written_as(m, f).casefold() for f in m.to_write}
    freed = sum(sizes.get(p, 0) for p in gone)
    return max(0, m.write_size - freed), storage.free_space()


def free_on_computer() -> int:
    """The free space where the map files are downloaded (the cache)."""
    where = paths.cache_dir()
    while not where.exists():
        where = where.parent
    return shutil.disk_usage(where).free


def download_space(m: UniversalMap) -> tuple[int, int]:
    """(needed, free) on this computer: the files of `m` not in the cache yet, and the space."""
    needed = sum(f.size or 0 for f in m.to_write if not (
        f.md5 and cache_file(f).exists() and cache_file(f).stat().st_size == f.size))
    return needed, free_on_computer()


def trial_minutes(m: UniversalMap) -> int:
    """About how many minutes writing and reading back the files of `m` take, at TRIAL_PACE."""
    return max(1, -(-m.write_size // (TRIAL_PACE * 60)))


def no_complete_map_text() -> str:
    # TRANSLATORS: `openexpress maps install … --hidden-folder-trial`: the old files of the map are
    # removed before the new ones are written, as Garmin Express does
    return _("From the removal of the first old file until the last one is written, the device "
             "has no complete map: do not unplug it until openExpress has finished. Once "
             "unplugged, keep it powered (its car cable or a USB charger) until it has loaded "
             "the new map.")


def folder_not_read_text(folder: str) -> str:
    # TRANSLATORS: {folder}: a folder the device hides, e.g. .System/Map
    return _("The folder {folder} was not read over a direct USB connection.").format(
        folder=folder)


def too_large_text(path: str, size: int) -> str:
    # TRANSLATORS: {path}: a file of a map on the device; {size}: its size
    return _("{path} is {size}: a file over 4 GiB cannot be sent to the device.").format(
        path=path, size=human_size(size))


def no_unlock_place_text(name: str) -> str:
    # TRANSLATORS: {name}: a map; Garmin's server activated it and gave an unlock file without
    # saying where it goes on the device, so the map is refused before the device changes
    return _("{name} was not installed: Garmin's activation did not say where on the device its "
             "unlock file goes. Nothing on the device was changed.").format(name=name)


def trial_refusals(storage: Storage, m: UniversalMap, removing: list[str]) -> list[str]:
    """Why the trial would refuse `m` before it downloads anything or changes the device, each
    once: what the server gave (no usable download, not in the account's country), a folder
    of its files in the folder the device hides not read or not on the device (no folder is
    ever made), a file over what one object can hold."""
    from openexpress.device import ptp

    reasons = []
    if not (m.installable and m.files) or m.restricted is True:
        reasons.append(cannot_install_message(m, hidden_trial=True))
    listing = hidden_folders.kept(storage)
    hidden = (m.hidden_folder or "").casefold()
    targets = {posixpath.dirname(written_as(m, f).strip("/")) for f in m.files}
    olds = {posixpath.dirname(p.strip("/")) for p in removing}
    for folder in sorted(targets | olds, key=str.casefold):
        if folder.split("/")[0].casefold() != hidden:
            continue  # a folder ordinary MTP shows
        if listing is None or listing.state != hidden_folders.READ or not listing.knows(folder):
            reasons.append(folder_not_read_text(folder))
        elif listing.entries(folder) is None and folder in targets:
            reasons.append(hidden_folders.no_folder_text(folder))
    reasons += [too_large_text(written_as(m, f), f.size) for f in m.files
                if f.size and f.size > ptp.MAX_OBJECT_SIZE]
    return list(dict.fromkeys(reasons))


def no_room_on_computer_text(name: str, needed: int, free: int) -> str:
    # TRANSLATORS: {name} is a map; {needed} and {free} are sizes
    return _("Not enough space on this computer for the download of {name}: {needed} needed, "
             "{free} free.").format(name=name, needed=human_size(needed), free=human_size(free))


def used_on_device(maps: list[UniversalMap]) -> int | None:
    """What the files of `maps` take on the device: the size of each as mark_waiting found it,
    a file several maps use counted once; None when the size of a file of one of them is not
    known (a smaller sum would be shown as the whole)."""
    sizes: dict[str, int] = {}
    for m in maps:
        if m.device_sizes is None:
            return None
        sizes.update(m.device_sizes)
    return sum(sizes.values())


def _top_not_seen(paths, tops: set[str] | None) -> str | None:
    """The first folder of the top level among those of `paths` that ordinary MTP does not show
    (`tops`: those it shows, in lower case); None when all are seen, or the top level could not
    be listed."""
    return next((top for p in paths
                 if (top := hidden_folders.top_not_seen(
                     posixpath.dirname(p.replace("\\", "/")), tops)) is not None), None)


@dataclass(frozen=True)
class UnlistedMap:
    """A map of Garmin's on the device that the server's answer does not name (unlisted): only
    shown."""

    name: str  # as the header of its image names it, else the name of the file
    path: str
    size: int  # its image and its unlock file

    @property
    def status(self) -> str:
        # TRANSLATORS: map status (the Maps page, `openexpress maps`): the map is on the device,
        # but Garmin's server leaves it out of its list of maps at the moment
        return _("not on Garmin's current list")


def unlisted(storage: Storage, device, maps: list[UniversalMap]) -> list[UnlistedMap]:
    """The maps on the device that no map of the answer is: Garmin's older catalog leaves out a
    map whose version there it does not know (Garmin Express then does not show it either). Known
    by an image GarminDevice.xml lists, under a part number of none of the answer's maps in any
    version, with an unlock file of its own beside it, which the base maps, the time zones and the
    terrain or address files of a map do not have."""
    from openexpress import ownmaps

    known = {number[0] for m in maps for number in (
        _numbered(m.identifier.get("mapimagepartnumber")),
        *(_numbered(f.part_number) for f in m.files)) if number is not None}
    named = {p.casefold() for m in maps for p in m.all_paths}
    images: dict[str, set[str]] = {}  # folder -> names, in lower case
    for base, files in _listed_files(device).items():
        for e in files:
            if base not in known and e.path not in named and e.path.endswith(".img"):
                images.setdefault(posixpath.dirname(e.path), set()).add(posixpath.basename(e.path))
    found = []
    try:
        for folder, names in sorted(images.items()):
            real = storage.resolve(folder, strict=True)
            there = {} if real is None else {
                e.name.casefold(): e for e in storage.listdir(real) if not e.is_dir}
            for name in sorted(names & there.keys()):
                unlock = there.get(posixpath.splitext(name)[0] + ".gma")
                if unlock is None:
                    continue
                image = there[name]
                path = f"{real}/{image.name}"
                title = ownmaps.read_title(storage.read_start(path, ownmaps.HEADER_SIZE))
                found.append(UnlistedMap(title or image.name, path,
                                         (image.size or 0) + (unlock.size or 0)))
    except DeviceNotResponding:
        raise
    except DeviceError as e:
        log.info("maps: those Garmin's answer does not name could not be read (%s)",
                 type(e).__name__)
        return []
    if found and not applog.unchanged("maps not in the answer", connection(storage),
                                      [u.path for u in found]):
        log.info("maps: on the device, Garmin's answer does not name it: %s",
                 ", ".join(applog.map_file(u.path) for u in found))
    return found


def _not_known(m: UniversalMap) -> bool:
    """Whether `m`, on the device, is there in a version the answer does not know, or only in part,
    or written or removed and not taken in yet, or its files were not read."""
    return (m.state != 1 or m.waiting is not None or m.unseen or m.partly_written
            or m.device_sizes is None)


def leftovers(storage: Storage, maps: list[UniversalMap],
              outside: list[UnlistedMap]) -> list[OldFile]:
    """The old files maps shared that stayed on the device after the last of them was updated:
    those Garmin's server lists to remove apart from its maps (Garmin Express reads that list and
    does nothing with it), there in the size it says, that no map on the device needs. None while
    a map there may use one unknown to the answer: one it does not know in its version there
    (_not_known), one it does not name (`outside`, unlisted), or an image with an unlock file of
    its own that is no map's. Only files of a kind and in a folder the answer's maps have."""
    old = maps[0].old_files if maps else ()
    if not old:
        return []
    on_device = [m for m in maps if m.listed or m.waiting]
    unknown = [m.name for m in on_device if _not_known(m)] + [u.name for u in outside]
    named = {p.casefold() for m in maps for p in m.all_paths}
    folders = {posixpath.dirname(p) for p in named}
    kinds = {posixpath.splitext(p)[1] for p in named} - {"", ".xml"}
    needed = frozenset().union(*(m.needs for m in on_device))
    there: dict[str, int | None] = {}  # what the folders of the maps' images hold
    try:
        for folder in sorted({posixpath.dirname(p) for p in named if p.endswith(".img")}
                             | {posixpath.dirname(f.path).casefold() for f in old} & folders):
            real = storage.resolve(folder, strict=True)
            for e in [] if real is None else storage.listdir(real):
                if not e.is_dir:
                    there[f"{folder}/{e.name.casefold()}"] = e.size
    except DeviceNotResponding:
        raise
    except DeviceError as e:
        log.info("maps: the old files could not be checked (%s)", type(e).__name__)
        return []
    unknown += [applog.map_file(p) for p in sorted(there) if p.endswith(".img")
                and posixpath.splitext(p)[0] + ".gma" in there and p not in needed]
    found = [] if unknown else [
        f for f in old if f.size and there.get(f.path.casefold()) == f.size
        and posixpath.splitext(f.path.casefold())[1] in kinds
        and f.path.casefold() not in needed]
    if unknown:
        said = (f"{len(old)} old files on Garmin's list, not offered: {unknown[0]} is not known in "
                "its version on the device")
    elif found:
        said = "old files left behind: " + ", ".join(
            f"{applog.map_file(f.path)} ({applog.size(f.size)})" for f in found)
    else:
        said = (f"{len(old)} old files on Garmin's list, none left behind (a map needs it, or it "
                "is not there as listed)")
    if not applog.unchanged("old map files", connection(storage), said):
        log.info("maps: %s", said)
    return found


def remove_leftovers(storage: Storage, device, maps: list[UniversalMap], asked: list[OldFile],
                     progress: Callable[[str], None] | None = None) -> list[str]:
    """Removes the old files the user was `asked` about, those that are still left behind as the
    device is now; the paths removed."""
    say = say_to(progress)
    now = leftovers(storage, maps, unlisted(storage, device, maps))
    going = [f for f in asked if f in now]
    removed = []
    for n, f in enumerate(going, 1):
        say(Step(_("Removing old map files"), n, len(going)))
        if storage.delete(f.path):
            removed.append(f.path)
            log.info("maps: old file left behind removed: %s", applog.map_file(f.path))
    return removed


def hidden_needed(maps: list[UniversalMap]) -> list[str]:
    """The folders of the files of the maps on the device that cannot be read because their
    folder of the top level is not seen (unseen, hidden_folder), each once: what openExpress's
    own session would read (hidden_folders.read)."""
    out: dict[str, str] = {}
    for m in maps:
        if not m.unseen or m.hidden_folder is None:
            continue
        for p in m.device_paths:
            folder = posixpath.dirname(p.strip("/"))
            if folder.split("/")[0].casefold() == m.hidden_folder.casefold():
                out.setdefault(folder.casefold(), folder)
    return sorted(out.values(), key=str.casefold)


def not_installed_into(folder: str) -> str:
    # TRANSLATORS: on the Maps page, under a map whose files go to a folder the device hides
    # ({folder}, e.g. .System), and under its own maps' folder there, without a full stop;
    # openExpress installs software updates there, not maps
    return _("openExpress does not install maps into the folder {folder} yet").format(
        folder=folder)


def not_installed_hidden_inside(folder: str) -> str:
    # TRANSLATORS: on the Maps page, under a map whose files go to a folder ({folder}, e.g.
    # GARMIN/RegionMaps) that the device hides inside a folder the file manager shows; without a
    # full stop
    return _("The device hides the folder {folder} from the file manager; openExpress does not "
             "install maps there yet").format(folder=folder)


def read_only_text(folder: str) -> str:
    # TRANSLATORS: `openexpress maps`, under a map whose files are in a folder the device hides
    # ({folder}, e.g. .System); openExpress installs software updates there, not maps
    return _("openExpress does not install maps into the folder {folder} yet.").format(
        folder=folder)


def _state_words(m: UniversalMap) -> str:
    """The state of a map in the words of the log (status says it in the window's)."""
    if m.unseen:
        return "cannot be read, no folder of its files seen"
    if m.waiting == WAIT_INSTALL:
        return "written, loaded when the device is unplugged"
    if m.waiting == WAIT_REMOVE:
        return "removed, gone when the device is unplugged"
    if m.incomplete:
        return "incomplete"
    if m.update_available:
        return "update available"
    if m.would_update:
        return "update not offered in the account's country"
    if m.state == 3:
        return "newer on the device"
    return "current"


def log_states(storage: Storage, maps: list[UniversalMap]) -> None:
    """One line of the log after the list was matched with the device: each map the device
    has or takes in when unplugged, with its state (maps only offered are left out); a short
    line when this connection logged the same before."""
    shown = [m for m in maps if m.listed or m.waiting]
    states = "; ".join(f"{m.name} {_state_words(m)}" for m in shown) or "no map on the device"
    passed = [f"maps: not offered: {m.name} {m.version} (GarminDevice.xml does not list it, and "
              f"{m.other_sizes} of its files {'is' if m.other_sizes == 1 else 'are'} on the "
              f"device in another size)" for m in maps if m.passed_over]
    if applog.unchanged("maps", connection(storage), (states, passed)):
        log.info("maps: the same states as before")
    else:
        for line in passed:
            log.info(line)
        log.info("maps: states: %s", states)


def newer_on_device_message(m: UniversalMap) -> str:
    # TRANSLATORS: `openexpress maps install`, refused before anything: the device has a newer
    # version of the map than the one Garmin's server offers ({version}, e.g. 9.0), and the
    # install would write that older version over it
    return _("Map “{name}” cannot be installed: the device has a newer version than version "
             "{version} Garmin offers. Installing it would replace the newer version with the "
             "older one.").format(name=m.name, version=m.version)


def waiting_message(m: UniversalMap) -> str:
    return _("Map “{name}” is on the device already and will be loaded after the device is "
             "unplugged. Unplug the device first.").format(name=m.name)


def protected_files(maps: list[UniversalMap], target: UniversalMap) -> set[str]:
    """Files other installed maps need (e.g. a shared terrain model), or maps written and
    waiting for the device to take them in. Garmin Express keeps on its page of maps whatever
    another map's list of files to remove names, so that a file none of them has any more stays
    for good, and keeps nothing when it updates them from its list of updates."""
    keep: set[str] = set()
    for m in maps:
        if m is not target and m.keeps_files:
            keep |= m.needs
    return keep


def removal_list(maps: list[UniversalMap], target: UniversalMap, rewriting: bool) -> list[str]:
    """The files that go with `target`, removed or written anew (`rewriting`): those Garmin's
    server names, of a map newer on the device also those the device names (newer_files), none
    that another map needs. With `older_maps` the code beside each of them goes too, when it is
    still there."""
    keep = protected_files(maps, target)
    new = target.writes if rewriting else set()
    named = {p.casefold(): p for p in [*target.newer_files, *target.files_to_remove]}
    going = [p for low, p in named.items() if low not in keep | new]
    if target.older_maps:
        going += [p for p in _code_files(going) if p.casefold() in (target.device_sizes or {})]
    return going


def _log_old_kept(m: UniversalMap, maps: list[UniversalMap]) -> None:
    """Names in the log the files on the device that Garmin's server lists to remove for `m` and
    an install does not remove (removal_list), each with the reason: without them a file no map
    uses any more cannot be told from one the server never listed."""
    removing = set(removal_list(maps, m, rewriting=True))
    new = m.writes
    kept = []
    for p in on_the_device(m, [p for p in m.files_to_remove if p not in removing]):
        users = _users(maps, m, p)
        why = ([f"shared with {', '.join(users)}"] if users else []) + (
            ["in the new version"] if p.casefold() in new else [])
        kept.append(f"{applog.map_file(p)} ({', '.join(why)})")
    if kept:
        log.info("map install: on Garmin's list of old files, not removed: %s", ", ".join(kept))


class SpacePlan(NamedTuple):
    """An install's space on the device, and the old files it removes."""
    needed: int  # free while it writes
    change: int  # how much less is free once it is done (negative: more)
    # Those of the old files Garmin lists that the device has: the only ones removed, and
    # counted in the question and the log.
    old: list[str]


def space_plan(storage: Storage, m: UniversalMap, removing: list[str]) -> SpacePlan:
    """The space the install needs free while it writes, how much less space is free once it
    is done, the old files removed and those written over giving theirs back, and which of the
    old files `removing` names the device has."""
    gone = {p.casefold() for p in removing}
    replacing = [written_as(m, f) for f in m.to_write
                 if written_as(m, f).casefold() not in gone]
    # Every folder of these files listed once (over MTP each listing is a round trip).
    sizes = storage.sizes([*removing, *replacing])
    freed = sum(sizes[p] or 0 for p in removing)
    replaced = sum(sizes[p] or 0 for p in replacing)
    change = m.write_size - freed - replaced
    # A file being replaced frees its space before the new one is written over MTP only; on
    # a drive it stays until the new one is whole.
    needed = m.write_size - freed - (0 if storage.replaces_atomically else replaced)
    return SpacePlan(max(0, needed), change, [p for p in removing if sizes[p] is not None])


def written_as(m: UniversalMap, f: MapFile) -> str:
    """The path an install writes `f` to on the device: the one the server gives, or the one of
    the file it replaces (`install_paths`, a map written over the map the device has)."""
    return (m.install_paths or {}).get(f.device_path, f.device_path)


def _code_files(paths: list[str]) -> list[str]:
    """The place of the unlock code of each image among `paths`: beside it, under its name."""
    return [p[:-4] + ".unl" for p in paths if p.casefold().endswith(".img")]


def write_order(m: UniversalMap) -> list[MapFile]:
    """The files of a map install downloads and writes (not those it leaves on the device), in
    its order, and the plan lists them so: smallest first, as Garmin Express does, so the small
    type and search files are on the device before the big map and terrain files. Files of the
    same size keep the order of the server (the sort is stable)."""
    return sorted(m.to_write, key=lambda f: f.size)


def cache_file(f: MapFile) -> Path:
    """Named after its MD5: a map with a file without one is not installed (can_install)."""
    return paths.cache_dir() / "maps" / f.md5


@dataclass
class MapReport:
    written: list[str] = field(default_factory=list)
    removed: list[str] = field(default_factory=list)
    unlocks: list[str] = field(default_factory=list)
    kept: list[str] = field(default_factory=list)  # there already, read back the same
    gmas: list[str] = field(default_factory=list)  # a short MD5 of each unlock file, for the log


def _install(
    m: UniversalMap,
    all_maps: list[UniversalMap],
    storage: Storage,
    activate: Callable[[dict], dict],
    session=None,
    progress: Callable[[str], None] | None = None,
    url_salt: str | None = None,
    sleep: Callable[[float], None] = time.sleep,
    hidden_trial: bool = False,
) -> MapReport:
    if m.waiting == WAIT_INSTALL:
        raise MapError(waiting_message(m))
    if m.newer_on_device:  # Garmin's older version would replace it
        raise MapError(newer_on_device_message(m))
    # Again: another map may have been written since the list was made.
    m.replaces_other = m.replaces_other or (m.older_maps and _written_by_another(m, all_maps))
    if not can_install(m, hidden_trial=hidden_trial):
        raise MapError(cannot_install_message(m))
    removing = removal_list(all_maps, m, rewriting=True)
    if m.hidden_folder is not None:
        return _install_hidden(m, all_maps, removing, storage, activate, session, progress,
                               url_salt, sleep)
    plan = space_plan(storage, m, removing)
    storage.require_space(plan.needed, SPACE_MARGIN, error=MapError)
    removing = plan.old  # Garmin's list may name old files the device does not have

    local, unlocks, codes = _download_and_activate(m, session, progress, url_salt, activate,
                                                   sleep)
    files = _write_targets(m, local)
    unlocks = _unlock_names(m, unlocks)
    say = say_to(progress)
    report = MapReport()
    # From the first removal to the last write the device has no complete map: kept awake.
    with awake.kept_awake(f"map {m.name} is written", say=say):
        _write_all(m, all_maps, storage, removing, files, unlocks, progress, say, sleep,
                   report, codes)
    log.info("map install: %s %s, %d files written (%s), %d old files removed, %d unlock files"
             " (md5 %s)", m.name, m.version, len(report.written), applog.size(m.write_size),
             len(report.removed), len(report.unlocks), ", ".join(report.gmas) or "-")
    return report


def _write_targets(m: UniversalMap, local: dict[str, Path]) -> list[tuple[MapFile, Path]]:
    """Each file of `m` with the path it is written to, and its download: `local` goes by the
    server's names, and the place of one file can be the server's name of another."""
    if m.install_paths:
        log.info("maps: %s is written over the map on the device: %s", m.name, ", ".join(
            f"{applog.map_file(k)} -> {applog.map_file(v)}"
            for k, v in m.install_paths.items() if k != v))
    targets = []
    for f in write_order(m):
        path = written_as(m, f)
        target = f if path == f.device_path else replace(f, device_path=path)
        targets.append((target, local[f.device_path]))
    return targets


def _unlock_names(m: UniversalMap, unlocks: list[tuple[str, str]]) -> list[tuple[str, str]]:
    """Each unlock file beside the map file it unlocks, when the map's files are written to other
    places than the server's (install_paths). One whose name is no file of the map stays where the
    server says, and the log says so."""
    if not m.install_paths:
        return unlocks
    places = {f.device_path.casefold(): written_as(m, f) for f in m.files}
    out = []
    for name, gma in unlocks:
        place = places.get(posixpath.splitext(_device_path(name))[0].casefold() + ".img")
        if place is None:
            log.warning("maps: %s: the unlock file %s is no file of it, written under that "
                        "name", m.name, applog.map_file(name))
        out.append((name if place is None else posixpath.splitext(place)[0] + ".gma", gma))
    return out


def _unlock_code_paths(m: UniversalMap, codes: list[tuple[str, str]]) -> list[tuple[str, str]]:
    """Each unlock code under the path of the file of the map it unlocks: Garmin gives a code
    with the part numbers of those files, and the code goes beside that file as a file of its
    own, named after it. A code whose part number is no file an install writes is left out, and
    one code may name several files. Each path once, whatever the answer repeats: a file written
    twice is one file."""
    by_number: dict[str, list[str]] = {}
    for f in m.to_write:  # the files an install leaves on the device get no code of their own
        by_number.setdefault(f.part_number, []).append(written_as(m, f))
    out: list[tuple[str, str]] = []
    for number, code in codes:
        for target in by_number.get(number, ()):
            path = posixpath.splitext(target)[0] + ".unl"
            if (path, code) not in out:
                out.append((path, code))
    return out


def _write_all(m, all_maps, storage, removing, files, unlocks, progress, say, sleep,
               report: MapReport, codes: list[tuple[str, str]]) -> None:
    """The old files of `m` removed, its files written and checked, then its unlock files and
    the codes that unlock them."""
    _log_old_kept(m, all_maps)
    for n, p in enumerate(removing, 1):
        # TRANSLATORS: a step of a map install: files of an older version or of maps it
        # replaces ("Removing old map files · 2 of 5")
        say(Step(_("Removing old map files"), n, len(removing)))
        if storage.delete(p):  # one gone since the space was read is not counted
            report.removed.append(p)
            log.info("map install: old file removed: %s", applog.map_file(p))
    shared = protected_files(all_maps, m)
    copying, checking = copying_text(m.name), checking_text(m.name)
    copy_total = m.write_size
    copied = 0  # the bytes of the files written before the current one
    for f, source in files:
        told = byte_steps(progress, copying, before=copied, total=copy_total)
        # Where the storage reads each file back after its copy: told on the same scale.
        checked = byte_steps(progress, checking, before=copied, total=copy_total)
        log.debug("map install: copying %s", f.device_path)
        if f.device_path.casefold() not in shared:
            real = _write_checked(storage, f, source, told, checked)
        else:
            real = _write_shared(storage, f, source, told,
                                 _users(all_maps, m, f.device_path), checked)
        copied += f.size or 0
        report.written.append(real)
    for fname, gma in unlocks:
        data = base64.b64decode(gma)
        real = _write_unlock(storage, _device_path(fname), data, say, sleep)
        report.unlocks.append(real)
        report.gmas.append(_short_md5(data))
    for fname, code in _unlock_code_paths(m, codes):
        # The code as Garmin writes it: the text of the code, nothing added.
        real = _write_unlock(storage, _device_path(fname), code.encode(), say, sleep)
        report.unlocks.append(real)
        log.info("map install: unlock code written: %s", applog.map_file(real))


def _download_and_activate(m: UniversalMap, session, progress, url_salt: str | None, activate,
                           sleep: Callable[[float], None], strict: bool = False,
                           ) -> tuple[dict[str, Path], list[tuple[str, str]],
                                      list[tuple[str, str]]]:
    """Every file of `m` to write downloaded and checked against its MD5 (download.fetch; one in
    the cache already is not downloaded again), by its path on the device, and its unlock files
    and unlock codes (_activation). The map is activated once its first file is here, as Garmin
    Express does: an activation that fails is known before gigabytes are downloaded. Garmin Express
    then writes to the device while it still downloads; here the device waits for every file, so
    that a download that stops never leaves it without the map."""
    if m.left:
        log.info("map install: left on the device, shared with a map newer there: %s",
                 ", ".join(sorted(applog.map_file(p) for p in m.left)))
    local: dict[str, Path] = {}
    unlocked: tuple[list[tuple[str, str]], list[tuple[str, str]]] | None = None
    # The map as a whole, by its name: the files are the server's and the device's own.
    downloaded = byte_steps(progress, downloading_text(m.name))
    # One bar for all the files of the map.
    overall = download.Overall(m.write_size, downloaded) if downloaded is not None else None
    for f in write_order(m):
        log.debug("map install: downloading %s (%s)", f.device_path, applog.size(f.size))
        urls = [h + f.url.lstrip("/") for h in m.hosts] if not f.url.startswith("http") else [f.url]
        if url_salt:
            urls = [download.tokenize(u, url_salt) for u in urls]
        local[f.device_path] = download.fetch(urls, cache_file(f), f.size, f.md5, session=session,
                                              progress=overall.file() if overall else None)
        if overall:
            overall.finished(f.size)
        if unlocked is None:
            unlocked = _activation(m, activate, say_to(progress), sleep, strict)
    files, codes = unlocked or ([], [])
    return local, files, codes


def _activated(m: UniversalMap, activate, say, sleep: Callable[[float], None]) -> dict:
    """The answer of the activation, asked ACTIVATION_TRIES times while the request fails
    (refused, an error of the server, no network, an answer that cannot be read), with a pause
    between; then ActivationFailed with the words of the last. Only the last try tells the state
    of Garmin's servers that they fail (netstatus)."""
    attempt = 1
    while True:
        try:
            with (netstatus.tried_again() if attempt < ACTIVATION_TRIES
                  else contextlib.nullcontext()):
                return activate(m.identifier)
        except ApiError as e:
            log.warning("map install: the activation of %s %s failed (try %d of %d): %s%s", m.name,
                        m.version, attempt, ACTIVATION_TRIES, type(e).__name__,
                        f", HTTP {e.status}" if e.status else "", extra=applog.TOLD)
            if attempt == ACTIVATION_TRIES:
                raise ActivationFailed(e) from e
        attempt += 1
        # TRANSLATORS: progress of a map install, from the second try on: Garmin's server refused
        # to activate the map and is asked again ("try 2 of 4"); short, for a narrow window
        say(Waiting(_("Activating the map… try {attempt} of {tries}").format(
            attempt=attempt, tries=ACTIVATION_TRIES)))
        sleep(ACTIVATION_PAUSE_S)


def _activation(m: UniversalMap, activate, say, sleep: Callable[[float], None],
                strict: bool = False) -> tuple[list[tuple[str, str]], list[tuple[str, str]]]:
    """The map activated on Garmin's server: its unlock files, (file name, data in base64), and
    the unlock codes the answer gives with them, (part number of a file of the map, code).
    The fēnix 6S Pro Solar stopped reporting an authentication error when each code
    was written beside its map file. Only devices selected by check get those files.
    `strict` (the trial): an unlock file without its place on the device refuses the map,
    before the device changes."""
    # The window's bar moves until the next step, however many tries it takes (_activated).
    say(Waiting(_("Activating the map on the Garmin server…")))
    act = _activated(m, activate, say, sleep)
    entries = act.get("unlocks") or []
    if strict and any(u.get("gma") and not u.get("filename") for u in entries):
        log.warning("map install: the activation of %s %s gave an unlock file without its "
                    "place: nothing written", m.name, m.version)
        raise MapError(no_unlock_place_text(m.name))
    unlocks = [(u.get("filename"), u.get("gma")) for u in entries
               if u.get("filename") and u.get("gma")]
    codes = _codes(act, entries) if m.older_maps else []
    # Only logged, before anything is written: Garmin Express writes whatever the list holds
    # and says nothing, and some maps (the base maps, as far as the server's file lists show)
    # have no unlock file at all, so a missing one is no sure sign of trouble.
    if not entries:
        log.warning("map install: the activation of %s %s returned no unlock file (%s)",
                    m.name, m.version,
                    "an empty list" if act.get("unlocks") == [] else "no unlocks in the answer")
    elif len(unlocks) < len(entries):
        log.warning("map install: %d of %d unlock entries from the activation of %s %s had no "
                    "file name or data", len(entries) - len(unlocks), len(entries), m.name,
                    m.version)
    if codes:
        log.info("map install: the activation of %s %s gave %d unlock code(s)", m.name,
                 m.version, len(codes))
    return unlocks, codes


def _codes(act: dict, entries: list) -> list[tuple[str, str]]:
    """The unlock codes of an activation: (part number, code), each once. Garmin gives them with
    the unlock of a map, each with the part numbers of the files of the map it unlocks, so a map
    of two files has two codes. Codes on their own in the answer are read too, and are the same
    codes the unlock carries, so a pair is read once however many places the answer gives it."""
    out: list[tuple[str, str]] = []
    for entry in [*entries, {"codes": act.get("codes")}]:
        for code in entry.get("codes") or []:
            text = str(code.get("code") or "")
            if not text:
                continue
            for number in code.get("partnumbers") or []:
                if number and (str(number), text) not in out:
                    out.append((str(number), text))
    return out


def _install_hidden(m: UniversalMap, all_maps: list[UniversalMap], removing: list[str],
                    storage: Storage, activate, session, progress, url_salt: str | None,
                    sleep: Callable[[float], None]) -> MapReport:
    """The trial: a map into a folder the device hides, read through openExpress's own session.
    Nothing on the device changes until every file is downloaded and checked and the map is
    activated; then one session (hidden_folders.write_map) removes its old files (none that
    other maps use) and writes its files, each read back whole, then its unlock files."""
    refused = trial_refusals(storage, m, removing)
    if refused:
        log.info("map install: %s %s refused before anything (%d reasons)", m.name, m.version,
                 len(refused))
        raise MapError(refused[0])
    need, free = hidden_space(storage, m, removing)
    storage.require_space(need, SPACE_MARGIN, error=MapError, free=free)
    need_here, free_here = download_space(m)
    if need_here + SPACE_MARGIN > free_here:
        raise MapError(no_room_on_computer_text(m.name, need_here + SPACE_MARGIN, free_here))
    log.info("map install: %s %s into %s (the trial): %d files (%s), %d old files to remove",
             m.name, m.version, m.hidden_folder, len(m.to_write), applog.size(m.write_size),
             len(on_the_device(m, removing)))
    local, unlocks, codes = _download_and_activate(m, session, progress, url_salt, activate,
                                                   sleep, strict=True)
    files = [hidden_folders.FileToWrite(f.device_path, source, f.size, f.md5)
             for f, source in _write_targets(m, local)]
    unlocks = _unlock_names(m, unlocks)
    # The codes go beside their files as unlock files of their own, in the hidden folder too.
    # An unlock file is data and a code is text, so the two are read apart.
    unlock_files = [(_device_path(name), base64.b64decode(gma)) for name, gma in unlocks]
    unlock_files += [(_device_path(name), code.encode()) for name, code
                     in _unlock_code_paths(m, codes)]
    _log_old_kept(m, all_maps)
    try:
        done = hidden_folders.write_map(
            storage, m.name, removing, files, unlock_files,
            SPACE_MARGIN, progress=progress, copying=copying_text(m.name),
            checking=checking_text(m.name), sleep=sleep, unlock_tries=UNLOCK_TRIES,
            unlock_pause=UNLOCK_PAUSE_S)
    except DeviceNotResponding:
        raise
    except hidden_folders.UnlockFailed as e:  # the map's files are there: said as for any map
        raise UnlockNotWritten(e.path, e.error) from e
    except DeviceError as e:  # refused before anything changed, or stopped partway (the text)
        raise MapError(str(e)) from e
    return MapReport(written=done.written, removed=done.removed, unlocks=done.unlocks,
                     kept=done.kept)


def install(m: UniversalMap, *args, **kwargs) -> MapReport:
    """Install a map (see _install), holding the cache from the download to the copy to the
    device: it is not cleared meanwhile. The map then waits for the device to take it in, which
    the next map of the same list has to know (needs)."""
    with cache.using():
        report = _install(m, *args, **kwargs)
    m.waiting = WAIT_INSTALL
    return report


def _write_checked(storage: Storage, f: MapFile, local: Path, told, checked=None,
                   keep: bool = False) -> str:
    """Writes one file and checks its size (on a drive its bytes, read back and told to
    `checked`). What a failed write leaves is cleaned up by the storage itself, unless `keep`
    (a file other maps use: never deleted); a file of the wrong size is deleted here, unless
    `keep`."""
    return storage.write_file_checked(f.device_path, local, told, keep_partial=keep,
                                      error=MapError, checking=checked)


def _write_shared(storage: Storage, f: MapFile, local: Path, told,
                  users: list[str], checked=None) -> str:
    """A file other maps use too, installed or written and waiting to be taken in: deleting
    it after a failed write would break them, so the write is tried once more and the file
    is never deleted."""
    try:
        return _write_checked(storage, f, local, told, checked, keep=True)
    except DeviceNotResponding:
        raise  # not tried again
    except Exception as e:  # noqa: BLE001 - any failure gets the one retry
        log.warning("map install: writing a file other maps use failed, trying once more: %s",
                    e)
    try:
        return _write_checked(storage, f, local, told, checked, keep=True)
    except DeviceNotResponding:
        raise
    except Exception as e:
        raise MapError(_("Cannot write {path}, which other maps on the device also use "
                         "({maps}). Install the map again.")
                       .format(path=f.device_path, maps=", ".join(users))) from e


class UnlockNotWritten(MapError):
    """The map files are on the device, its unlock file could not be written. Not "install
    the map again": that is refused while its files are there. str() is for the command
    line, window_text for the window."""

    def __init__(self, path: str, error):
        self.path, self.error = path, error
        super().__init__(_(
            "The map files are on the device, but its unlock file {path} could not be written "
            "({error}). The device may still load the map after it is unplugged; if it does "
            "not, run openexpress maps again.").format(path=path, error=error))

    @property
    def window_text(self) -> str:
        return _("The map files are on the device, but its unlock file {path} could not be "
                 "written ({error}). The device may still load the map after it is unplugged; "
                 "if it does not, come back to this page.").format(path=self.path,
                                                                  error=self.error)


def _write_unlock(storage: Storage, path: str, data: bytes, progress, sleep) -> str:
    """Writes an unlock file, tried again after a pause while the device refuses it. The map
    files are on the device by then and the map may not work without it: the error says so
    and what to do."""
    attempt = 1
    while True:
        try:
            # Of another size (or other bytes on a drive) it is deleted: tried again.
            return storage.write_checked(path, data)
        except DeviceNotResponding:
            raise  # not tried again
        except DeviceError as e:
            log.warning("map install: writing an unlock file failed (try %d of %d): %s",
                        attempt, UNLOCK_TRIES, e)
            if attempt == UNLOCK_TRIES:
                raise UnlockNotWritten(path, e) from e
        attempt += 1
        progress(_("Writing the unlock file again ({attempt} of {tries})")
                 .format(attempt=attempt, tries=UNLOCK_TRIES))
        sleep(UNLOCK_PAUSE_S)


def _users(maps: list[UniversalMap], target: UniversalMap, path: str) -> list[str]:
    """Names of the other maps, installed or written and waiting to be taken in, that need
    `path`."""
    p = path.casefold()
    return [m.name for m in maps if m is not target and m.keeps_files and p in m.needs]


def _short_md5(data: bytes) -> str:
    """Start of the MD5 of an unlock file, enough to tell two apart, as 1234_abcd: the log
    filter keeps it (no long hex or digit runs), and it does not identify the device."""
    h = hashlib.md5(data).hexdigest()[:8]
    return f"{h[:4]}_{h[4:]}"


def cannot_remove_message(m: UniversalMap) -> str:
    return _("Map “{name}” cannot be removed").format(name=m.name)


def removal_refused(m: UniversalMap) -> str | None:
    """Why `m` is never removed, whatever the server allows: its files are in a folder the
    device hides; None when nothing keeps it."""
    if m.unseen:
        # TRANSLATORS: error of a map removal: the device hides the folder of the map's files
        return _("Map “{name}” cannot be read: openExpress cannot see the folder of its files "
                 "on the device.").format(name=m.name)
    if m.hidden_folder is not None:
        # TRANSLATORS: error of a map removal; {folder}: a folder the device hides from the
        # file manager, e.g. .System
        return _("Map “{name}” cannot be removed: openExpress does not remove maps from "
                 "the folder {folder} yet.").format(name=m.name, folder=m.hidden_folder)
    return None


def uninstall(m: UniversalMap, all_maps: list[UniversalMap], storage: Storage,
              progress: Callable[[str], None] | None = None) -> list[str]:
    progress = say_to(progress)
    if (why := removal_refused(m)) is not None:
        raise MapError(why)
    if not m.removable:
        raise MapError(cannot_remove_message(m))
    removed = []
    there = [p for p in removal_list(all_maps, m, rewriting=False) if storage.exists(p)]
    for n, p in enumerate(there, 1):
        # TRANSLATORS: a step of a map removal; {name}: the map ("… · 2 of 5")
        progress(Step(_("Removing {name}").format(name=m.name), n, len(there)))
        log.debug("map removal: %s", p)
        storage.delete(p)
        removed.append(p)
    log.info("map removal: %s, %d files removed", m.name, len(removed))
    return removed

