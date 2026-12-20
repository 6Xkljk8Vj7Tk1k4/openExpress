# Usage

## What openExpress does

What openExpress does and what it does not do: [What it is](../README.md#what-it-is) and
[Limitations](../README.md#limitations) in the README. It is in beta and developed on Fedora/GNOME;
the devices it was tried on: [Supported devices](devices.md).

<p align="center">
  <img src="screenshots/updates.png" width="800"
       alt="The Updates page of a fēnix 8: 3 updates available, the system software 23.39 → 24.20 (61.8 MB) with Install, Install All and Check Again, an audio prompt bundle and a map support file with Install, and Reinstall Components">
</p>

## Setup

openExpress appears in your application menu. Setup needs the Garmin Express installer
for Windows (`GarminExpress.exe`, a free download from
[garmin.com](https://www.garmin.com/en-US/software/express/windows/)), also when you have
no Windows: openExpress only reads it and installs nothing. The installer for macOS does
not work.

1. Connect the device and open it: its page has a banner at the top.
2. Click **Choose Installer…** there and select the installer (at any time also in
   Preferences → **Setup** → **Choose File…**).
3. Click **Sign In** in the same banner (or in Preferences; until the installer is chosen,
   Preferences offers **Choose Installer…** there instead). No key needs to be created in
   Garmin Connect.
4. Click **Sync**. The first sync asks whether to upload everything on the device or new data
   only.
5. To sync whenever the device is connected, turn on **Background Sync** on the device page
   (or in Preferences).

## The start page and the device page

With one Garmin device connected, the window opens on its page; otherwise on the start page,
which is also one step back from a device page.

- The start page has a tile for each Garmin device connected, for those seen before and, once
  you are signed in, for the other devices of your Garmin account (by their product name, never
  the name you gave them). A tile opens its device.
- A device with no picture yet shows the icon of its kind, smaller and dimmed (a watch, a bike
  computer, a handheld, a bike light or radar, a heart rate strap, a scale, a blood pressure
  monitor, a speed or cadence sensor).
- The three buttons at the top of the start page's main menu (☰) choose how the tiles are laid out:
  **Automatic** (tiles, or a list for a section of more than six devices), **Grid** or **List**.
- A Garmin device that openExpress cannot use (it connects neither over MTP nor as a USB drive
  that stays, such as the inReach Mini of the first generation) gets no tile: the notice on top
  of the start page says **Device Not Supported**, with its name.

Up to two labels on a tile say what is waiting and what the device is:

| Label | Meaning |
|---|---|
| **Update available** | Garmin offers an update for the device. |
| **Component update** | Garmin offers updates only for components of the device (a map support file, a sensor's firmware), none for its software. |
| **Unplug to install** (**Eject to install** for a USB drive) | An update was copied to the connected device, which installs it once unplugged. |
| **To sync** | Activities on the device are not uploaded yet. |
| **Never synced** | This installation has not synced the device yet ([each installation keeps its own records](install.md#the-flatpak-and-the-version-from-source)). |
| **USB drive** | The device connects as a USB drive. |
| **Primary** | The account's **Primary Wearable**, as Garmin Connect names it: steps and sleep come from this device. |
| **Not on your account** | The device is not registered to the Garmin account you are signed in to. |
| **Synced** | Synced before, nothing new to upload; shown when nothing else needs saying. |

At first the tiles show what was last known; they change once the device and the account have been
read again. While you are not signed in, the tiles show neither the account's labels nor **To
sync**, **Never synced** or **Synced**, and a sentence under the tiles says so; it also says when
the account's list could not be read (the tiles then keep what was known before).

The device page of a connected device:

- shows **Update available**, **Component update** or **Update ready** under the software version
  too;
- shows, under the account's **Primary Training Device**, its **Primary Wearable** (only for a
  device that can be one); **Set as Primary** makes it this device, after the confirmation
  dialog;
- shows, under the rows of the account, **Account Sensors**: the sensors on your account with
  their batteries, low ones first, in a row that opens on them; under it, for a device that
  charges from the sun, **Solar Charging**: the activity time the sun added today and in the
  last 7 days (*under a minute* in a dark week). Both are read from the account, kept for up to
  an hour and not shown for a device that is not on it
  ([Privacy](privacy.md#readings-of-the-account-sensors-and-solar-charging));
- has **Apps** and **Music** rows that lead to their pages, as **Maps** does, and say how many
  there are once those pages have read them;
- has a **Backup** row that says when the last backup was made and how many there are (the
  folder is in its tooltip). A backup copies the device's files as they are. A FIT file the
  device was still writing is read once more, as during a sync ([Sync details](#sync-details));
  a file still cut short is left out, and the backup then says to unplug the device, plug it in
  again and make the backup again.

<p align="center">
  <img src="screenshots/account.png" width="700"
       alt="The device page of a fēnix 8 Solar: the Garmin Connect account with Account Sensors expanded on five sensors, their batteries and last connections, and Solar Charging under it">
</p>

A device seen before and not connected opens read-only: what was known of it when it was last
seen, its last sync with its details, what the last check of its updates found and when (*Not
checked since …* when that check is older than 30 days), and, while the account's list is
known, its **Primary Wearable**.

**Forget Device** at the bottom of that page removes what this installation keeps of the device:
what was uploaded from it, its last sync, its connection log, its activity journal, the maps of your
own copied to it and the copies of its diagnostic files. Connected again, it is a new device, and
its first sync asks again whether to upload everything or new data only. While files of it are not
uploaded yet, it is forgotten only once you tick that they are discarded; its backups go only when
you tick that too. Nothing changes on the device or on your Garmin account. From the command line,
with the device unplugged: `openexpress devices --forget N --apply` (without `--apply` it only says
what would go).

### While the device is read

The pages read the device one at a time, the one you are looking at first. A page whose turn has not
come yet shows its name and *Waiting for another operation to finish.*; it is read by itself when
its turn comes. While another task runs, Device Status already shows what it knows without asking
the device.

When the device is also at work for something else, for example a copy in the file manager, reading
a page takes longer, and the page says *The device is busy, so this takes longer.*

The bar at the bottom of the window says what openExpress is doing and, while it uses the device,
**Do not unplug the device**. Right after a device is connected it may say *Reading the Error Logs…*
for a moment.

## Application window and background sync

In both versions, turn on **Background Sync** in Preferences or on the device page (from source
this writes and enables the background service). From source the same can be done on the
command line:

```bash
openexpress gui                       # application window
openexpress install-desktop --apply   # "openExpress (source)" menu entry and background service
systemctl --user daemon-reload
systemctl --user enable --now openexpress-watch.service
```

(`install-desktop` does nothing in the Flatpak.)

- The background sync syncs the device every time it is connected and shows a notification.
- Until you sign in it does nothing. Until the device's first sync (in the window, or with
  `openexpress baseline --apply` or `openexpress sync --apply --all`) it only shows a
  notification asking for it.
- The window and the background sync never sync at the same time (a shared lock).
- A device that is not registered to the signed-in account only gets a notification.
- It leaves devices in mass storage mode alone (such as the Varia RTL515): it neither opens nor
  syncs them, and shows no notification about them; such a device is synced only with **Sync**
  or `openexpress sync` ([Mass storage](devices.md#mass-storage-usb-drive)). It syncs only when,
  apart from those, exactly one Garmin device is connected; with two or more it writes a line in
  the [log](troubleshooting.md#log-file) and does nothing. A watch and a Varia: the watch is
  synced.

<p align="center">
  <img src="screenshots/device.png" width="700"
       alt="The device page of a fēnix 8: its software version, storage, the last sync and the updates, Satellite Data turned on">
</p>

## Software updates

The Updates page (and `openexpress updates`) asks Garmin's update server what is new for the
connected device; no login is needed.

- The top of the page says what is waiting: the new system version (with the installed one
  beside it), the name of the only update, how many updates there are, an update copied already
  that waits for the device, an update the device has not installed, or that the software is up to
  date.
- Garmin's answer is kept for up to an hour, also between openings of the window: when the one
  shown is more than two minutes old, a line under the top of the page says when it came
  (*Checked 12 min ago*), and the row **Device Software** of the device page ends the same way.
  **Check Again** asks anew.
- Each row names the update, its version (or both versions) and its size, and its importance
  when Garmin gives one (*Critical*, *Recommended*, *Optional*). Where its file goes on the device
  is in the row's tooltip, in the confirmation dialog, in `openexpress -v updates` and in the log;
  the row itself names the file only when another row has the same name. In **Reinstall
  Components** the rows with **Reinstall** come first, then those without a button (an older
  version, another file, or one that could not be compared).
- System updates are recognised by their file (`GUPDATE.GSP`, `GUPDATE.GCD` in the device's top
  folder) and by the part number of the device as well as by what the server says: the server
  does not always mark them. The software of a part of the device (such as its GPS chip, which
  an Instinct 2S keeps in `GARMIN/REMOTESW/GUPDATE.GCD`) is shown with its own name and version,
  after the version the device lists for that part ("6.10 → 6.70"), never against the device's
  software; it is copied with the same care.
- Beta versions that Garmin offers to a device in its beta program are marked *Beta* in the
  window (for a system update at the top of the page and in the confirmation dialog) and
  `[BETA]` on the command line.
- Before a system update is copied, the window and `openexpress updates --install` warn to
  charge the device and not to unplug it while copying. The confirmation dialog shows both
  versions, the size, where the file goes on the device, the list of changes when Garmin
  provides one, and links to the license (EULA).
- Devices that lose their data on an update: before every update of a device that Garmin classifies
  as one of these kinds (Wellness and Vivomove), the window and `openexpress updates --install` warn
  that the update erases the data stored on it and say to sync it first. The update is not held
  back. No such device has been tried.
- After an update is copied, the device installs it once it is unplugged. Until then the top of
  the Updates page says **Update Ready** and under it *Unplug the device to install it* (*Eject
  the device to install it* for a USB drive), with how many more updates are available, if any;
  the row **Device Software** of the device page says *Update ready: unplug the device to install
  it*, the device's tile **Unplug to install** (**Eject to install** for a USB drive), and
  `openexpress updates` says that the update waits for the device. The software counts as up to
  date only when the server no longer offers the update, that is, once the device has reported
  the new version. A component counts as copied only when openExpress copied it: a file of that
  name found on the device does not count.
- Two updates for one file of the device are copied one at a time: the other one waits until
  the device has installed the first (the window shows when it can be installed, the command
  line says to unplug the device and plug it in again).
- **Install All**, shown when more than one update can be installed, asks once with the list
  and their size, copies them all in one go and says what to do next; a USB drive is ejected
  once, after all of them. When the device refuses one file, the others are still copied and the
  message at the end lists each update not installed and why (`openexpress updates --install
  all` prints the same and ends with exit code 1). It stops at once only when the device stops
  answering or is unplugged, or at the first file a car navigator's hidden folder does not take
  (below).
- An update openExpress copied that the server still offers: until the device has been seen
  unplugged since, the row says when it was copied and whether the device changed or refused the
  file (the same size, other bytes), and offers **Reinstall**. Once it has been seen unplugged (a
  USB drive after openExpress ejected it, or a file in a folder the device hides after the device
  was plugged in again), the top of the page says **Update Not Installed by the Device**, what
  became of the file and what to do on the device; nothing asks to eject it again, and **Reinstall**
  is offered only when the device changed the file. Without such an unplugging seen (openExpress was
  closed when the cable went out, or the watch only switched to its Garmin USB mode on the cable),
  the update still waits for the device. What to do: unplug it (a USB drive: eject it first) and
  look at its screen, choose to install if it asks and wait until it has finished, and do not copy
  the update again before plugging the device in again; if the update is no longer offered then, it
  has been installed. When the device changed or refused the file, the advice is to check its
  version in Settings → System → About; for a car navigator, to power it from its car cable or a USB
  charger until it has installed the update. `openexpress updates` says the same. openExpress keeps
  only the part number, the version and the time, until the server offers it no more.
- An offer counts as an update only when the device lists that component at a lower version
  than the one offered, or, when it lists no version of it, when its file is not on the device;
  any other offer is not shown. Updates of the device's components alone, none of its software,
  are named so: the row **Device Software**, the top of the Updates page and `openexpress
  status` say *Component update: Map Region Grouping file 2.31* (of several, *2 component updates
  available*), and the chip says **Component update**.
- Garmin sometimes offers a component for **Reinstall Components** at a lower version than the
  device lists for it. openExpress then decides by the file, not by the numbers: when the file on
  the device is the one Garmin offers (the same size and checksum; in a folder the device hides,
  the same size), the row says both versions and *the same file* (*the same size* in a folder the
  device hides) and keeps **Reinstall**;
  otherwise the row says *an older version* and has no button, and `openexpress updates
  --install` refuses it.
- A component that goes to a folder the watch hides from the file manager (on a fēnix 8
  `GARMIN/Prompts`, `ASR`, `KBD`, `ExtData`) is written there over a direct USB connection: the
  device disappears from the file manager for a moment, a small test file is written and deleted
  first, the file it replaces is copied to this computer (and removed again once the new one is
  read back whole, or put back if the new one is not written whole). Without that connection
  (the Flatpak without its USB permission) it is not installed: its group says
  so once, its row says it in short and its **Install** button is off.
- On a watch that hides folders where its updates go, the check for updates also reads, over a
  direct USB connection, the folder of each offered file the file manager does not show, once per
  connection (*Reading the folder GARMIN…*; the device disappears from the file manager for a
  moment). Until that folder is read, the page keeps saying *Checking for Updates…*, then shows one
  result. A component found there with the name and size offered is not an update to install: the
  page lists it in **Reinstall Components**. `openexpress updates` and `openexpress status --online`
  read these folders the same way.
- While software updates or a map's files are copied, openExpress keeps the computer from
  sleeping (through the desktop, or else logind); when that cannot be asked, it says so and the
  copy goes on.
- On a USB drive each file written is read back from the drive, not from the computer's cache,
  and compared with the server's checksum before the copy counts.
- On a USB drive a file removed and a folder made reach the drive at once, as a file written
  does: a drive unplugged right after keeps the change.
- After a copy to a device connected as a USB drive, the window ejects the drive by itself, as
  `openexpress updates --install` does, and only once that has worked says to unplug the cable
  and leave the device unplugged, so that it can install the update; when the system refuses (a
  program still uses the drive), it says why and offers to try again. Some of these devices
  install an update only after a clean eject. Until it is unplugged, the window does not open a
  drive it ejected again.
- A car navigator may hide the folder where it keeps its software and maps (`.System` on a Drive 53
  EX) from the file manager. Right after such a device is opened, openExpress reads that folder once
  over a direct USB connection (*Reading the folder .System…*; the device disappears from the file
  manager for a moment) and compares the files offered with those there by name and size; their
  contents are not read. It installs software updates and the time zone map there this way: the old
  file of that name is deleted first, and the new one is checked by its size and read back whole;
  the device's own software goes last, and the message after it says to keep the device powered
  while it installs it; the first file not written stops the rest and says what is on the device.
  **Reinstall Components** writes a component already there again the same way; afterwards the page
  shows nothing waiting for the device, as on a watch. **Check Again** reads the folder anew. When
  the direct USB connection cannot be opened (the Flatpak without its USB permission), the page says
  why the folder could not be read. Voices and vehicles Garmin offers to add to such a device are
  listed as **Add-Ons** and not installed.

Installing a system update was tested on an Edge 1050 (betas 33.12, 33.20 and 33.21) and a fēnix 8
(24.20 and 24.25), and reported working on other devices ([Supported devices](devices.md)); component updates
were tested on a Venu 2 and a fēnix 8 (a map support file, and voice prompts and a font in folders
hidden from the file manager).

<p align="center">
  <img src="screenshots/update-confirm.png" width="700"
       alt="The confirmation dialog before the System Software Bundle 24.20 → 24.25 of a fēnix 8: both versions, the size, where the file goes on the device, the license link and a warning">
</p>

<p align="center">
  <img src="screenshots/update-installing.png" width="700"
       alt="The Updates page of a fēnix 8 while the System Software Bundle is copied to it: a progress bar, 41.4 MB of 61.8 MB, and Do not unplug the device">
</p>

<p align="center">
  <img src="screenshots/update-ready.png" width="700"
       alt="The Updates page of a fēnix 8 after the system software was copied: Update Ready, Unplug the device to install it, 24.20 → 24.25, with Check Again, and Reinstall Components under Advanced">
</p>

## Maps

The Maps page and `openexpress maps` install and update the free maps Garmin offers for the device
(TopoActive, CourseView, Ski…), checked by MD5 before they are written; a map the device does not
list whose files are on it in another size is not offered. A map Garmin does not offer
in the country of your Garmin account is not installed or updated, and the window and `openexpress
maps` say why. The country is read from the account's profile; without it (not signed in, a device
of another account) such a map is only marked.

For a device Garmin identifies as `UniversalDetect`, openExpress checks the map types in
`GarminDevice.xml`. If it lists `PreProgrammedMaps` or a numbered variant such as
`PreProgrammedMaps4`, and does not list `PreProgrammedNamedMaps`, openExpress writes each map file
over the same or an older version of it that the device lists, matched by part number. It prefers
an entry with a version. If there is no matching entry, it uses the one older file identified by
the catalog, when there is exactly one. Otherwise it keeps the catalog name. A map is not
installed if two of its files would use the same path, or if it would replace a file of another map
on the device.

On these devices, openExpress saves each activation code in a `.unl` file beside the map file
it writes. On a fēnix 6S Pro Solar this cleared the “Cannot authenticate maps” warning. Devices
with `PreProgrammedNamedMaps` and devices identified as `Universal` keep the catalog names and
receive no `.unl` files.

Under the device's free space, **Maps use** is what the files of its maps take there, a file several
maps use counted once; while a folder of them cannot be read, the size is left out. A map with an
update names the version offered and what the update downloads. A map that is newer on the device
than the version Garmin offers says so, and `openexpress maps install` does not replace it with the
older one. Removing it takes its files as the device lists them, and its unlock file; while the
device does not list them all (for a moment after it is plugged in), it cannot be removed.

Garmin's map service answers now and then from an older list, which may leave out a map the device
has. Such a map stays on the page and in `openexpress maps`, with its name and size, as *not on
Garmin's current list*, and nothing can be done with it until the service names it again.

Files of older map versions may have stayed on the device though no map there uses them any more (a
terrain file several maps once shared). When Garmin's server lists them to remove, the page shows
them in the row **Old Map Files** with what they take. Its trash can removes them once you say yes
to a question that names them; nothing removes them by itself, and they cannot be downloaded again.
The row is there only while Garmin's answer knows every map on the device in its version there. On
the command line, `openexpress maps cleanup` lists them and removes them with `--apply`.

Garmin's server sometimes refuses to activate a map at first: it is asked up to four times, and the
line at the bottom of the window says which try it is.

When the maps listed come from an answer of Garmin's more than two minutes old, a line under
**On the Device** says when it came (*Checked 12 min ago*), and the row **Maps** of the device page
ends the same way. **Check Again** reads the device anew; Garmin is asked for the maps again after
an hour, or when the device's own list of its files changes.

A map only partly on the device shows as *incomplete on the device*, without the version and the
size the server lists, with **Install**. Before a map is installed, a question gives its *Map
size* on the device, what is downloaded when that is less (a map partly on the device), the free
space after it, how many files it has, the old files it removes and its license; before a map of
your own is copied, its name, its *Map size* and the free space after it.

On a car navigator that keeps its maps in the folder it hides from the file manager
(`.System/Map`), the Maps page shows them as read over that direct USB connection (see
[Software updates](#software-updates)), without
**Update** or **Remove**: the window does not install or remove maps in that folder; the command
line can install one as a trial (see below). While that folder is not read, a map's row says so,
without the version and the size the server lists. When the device's folder for maps of your own is
hidden from the file manager too (the folder Map on a Drive 53 EX), **Add Map…**
is off for the same reason. A map whose files go to a folder the device hides inside one the
file manager shows (a folder its `GarminDevice.xml` names for its own components) is refused the
same way, before anything is downloaded, the trial included.

### Maps on a car navigator (a trial)

`openexpress maps install NAME --hidden-folder-trial` installs a map into the folder a car navigator
hides from the file manager, over a direct USB connection; it was tried once on a real device, a
Drive 53 EX, with a map update of 8.3 GB. Without `--apply` it changes nothing: it lists the old
files it would remove (none that other maps use) and the new ones it would write, with their sizes,
the space on the device and on this computer, an estimate of the time and the largest file, and says
what would refuse it (a folder not read or not on the device, a file over 4 GiB, a file without a
checksum). With `--apply`, the whole map is downloaded, checked against its checksums and activated
before the device changes; when Garmin's activation does not say where the unlock file goes, the
install stops there. Then the old files are removed and each new one is written and read back whole,
the unlock files last; a file the device refuses is tried up to three times in all (an unlock file
up to six) while the connection goes on.

From the first removal until the last file is written, the device has no complete map: do not
unplug it until openExpress has finished, and once unplugged keep it powered (its car cable or a
USB charger) until it has loaded the new map. The computer is kept from sleeping meanwhile.
Stopped partway, the map shows as incomplete, without the version and the size the server lists
(they describe the whole map, not what is on the device); installing it again downloads nothing
again and writes only what is missing, and its dry run says how much is downloaded.

## Maps of your own

Besides the maps Garmin offers, a device with maps also takes map files made by others, for
example from OpenStreetMap data (such as the Garmin `.img` downloads of BBBike.org).
openExpress lists these files on the Maps page and in `openexpress maps`, with the name that
is stored in the file.

- Adding: **Add Map…** on the Maps page, or `openexpress maps add FILE.img --apply`. The file keeps
  its name on the device; the name may have plain Latin letters (no accents), digits, spaces and `.
  _ - ( )`, must start with a letter or digit, end in `.img` and have at most 64 characters.
  `--name` gives it another one; in the window, rename the file first. After the copy its size on
  the device is checked; a map of another size is removed and not listed. In the Flatpak,
  `openexpress maps add` reads a file only from Downloads, Music or `Garmin` in your Documents
  folder; the window's file chooser reaches any file.
- Nothing is overwritten: a file that is already on the device is never replaced, and
  names that Garmin's own maps use are refused. Garmin's maps cannot be replaced or removed
  this way.
- Removing: the remove button on the Maps page, or
  `openexpress maps remove --own NAME --apply` for a map this installation copied. A map
  that was copied by hand or by another installation
  ([each keeps its own list](install.md#the-flatpak-and-the-version-from-source)) can be
  removed in the window after an extra confirmation.
- Where it works: on devices that have a folder for maps (e.g. the fēnix 8), not on one in mass
  storage mode; a Venu 2 has none. Tested on a fēnix 8 with a map from BBBike.org, and reported
  working on a fēnix 7 ([#6](https://github.com/TomaszBojanowski/openExpress/issues/6)). openExpress
  checks that the file is a Garmin map file, not what is in the map.

<p align="center">
  <img src="screenshots/maps.png" width="700" alt="Maps, with a map of your own">
</p>

## Courses

*Experimental.* A watch or a bike computer turns GPX files copied to it over USB into courses,
without Garmin Connect. The Courses page, after Maps in the side panel, lists the courses on
the device, the files waiting for it and how many saved locations it keeps;
`openexpress courses` does the same on the [command line](cli.md).

- Adding: **Add Course…** on the Courses page, or `openexpress courses add FILE.gpx --apply`
  (without `--apply` it only says what it would copy). openExpress copies the file to the
  device's `GARMIN/NewFiles` folder, with the extension the device declares. The device makes
  the course when you unplug the cable, not before.
- The confirmation dialog before a copy shows a map of the file (the streets from OpenStreetMap once
  you turn them on, as on the page of an activity; without them the lines alone), the course's name,
  which you can change, what the file holds, its name on the device and the free space after
  copying. On the command line, `--name` changes the name. A file of several tracks or routes keeps
  their names, and the device turns each into a course; its waypoints become saved locations.
- Waiting files: until you unplug the device, a copied file is listed under **Waiting for the
  Device**, and a banner says to unplug it. A waiting file can be removed there, or with
  `openexpress courses remove`, before the device takes it.
- Removing a course: the remove button beside it, or
  `openexpress courses remove NAME --apply` (a part of the name is enough when only one course
  has it). The device keeps no other copy of a course; one from Garmin Connect can be sent
  again from there. openExpress never removes saved locations: remove them in the device's menu.
- Where a course came from: a chip beside its name says *openExpress* when the device turned
  a file openExpress copied into the course, and *Garmin Connect* for one sent from Garmin
  Connect; a course made another way has none.
- The date beside a course is the day its file was made: for a GPX file the device turned
  into a course, the day it did so; for a course from Garmin Connect, the day Garmin Connect made
  the file, when it sent the course to the device – not the day the course was created there.
- The file's name on the device is made from the course's name: plain Latin letters, `_` for spaces,
  at most 64 characters with the extension; a name already taken gets `_2`, `_3`… Nothing on the
  device is overwritten, and a copy or a removal is refused while a sync is running. In the Flatpak,
  `openexpress courses add` reads a file only from Downloads, Music or `Garmin` in your Documents
  folder; the window's file chooser reaches any file.
- Where it works: the page is shown for a device that declares GPX files in
  `GARMIN/NewFiles`. Copying, the device turning the copies into courses and their removal were
  tried on an Edge 1050 and a fēnix 8 ([Supported devices](devices.md)); other devices may
  treat GPX files differently, hence the chip *Experimental* – reports are welcome.

What courses from GPX files cannot do:

- A route is straight lines. A route (`<rte>` in the file) is a list of points that the
  device joins with straight lines, not along roads or paths; the confirmation dialog warns
  about it. For
  a course along roads, export a track instead.
- The course's type is not carried over. openExpress copies the GPX file as it is, and the
  Edge 1050 ignores the activity type a GPX file gives: its course is a generic one.
- Points of interest (`.gpi` files of Garmin's POI Loader) are not copied: Garmin's maps
  have their own.
- Only GPX files, up to 26.2 MB.

<p align="center">
  <img src="screenshots/course-copy.png" width="700"
       alt="The confirmation dialog before a GPX file is copied: the track on a map of OpenStreetMap, the course's name, what the file holds and its name on the device">
</p>

## Connect IQ apps

- Some watches (e.g. the fēnix 8) hide their app folder from the file manager.
  On such a device `apps install`, `apps update`, `apps remove` and the buttons in the window
  talk to it over a direct USB connection; the device disappears from the file manager
  for a moment and is mounted again afterwards. The device finishes the change after it is
  unplugged; until then the app is shown as waiting. A sync never does this: it leaves such
  apps in the queue. In the Flatpak this needs its USB permission (see
  [Flatpak permissions](../README.md#flatpak-permissions)).
- The apps already on the device keep their order and their on/off state: the app list is
  written back exactly as the device reported it, with only the requested change.
- Removing an app deletes its file and its settings file, on every device; the data the
  app saved on the device stays.
- Before every change to the apps (install, update, remove, enable/disable, order) a copy of the
  device's app list is saved next to the backups, in a folder named `GARMIN-APPS <date> <model>`.
  Nothing is changed if the copy cannot be made. No new copy is made while the apps and their order
  are those of the newest copy; of copies with the same apps in the same order only the newest is
  kept, and the 10 newest copies of a device are kept: a new one takes the place of the oldest (full
  backups keep their newest 3 the same way).
- `openexpress apps order` (in the window: **Restore the Order From a Copy** on the Apps page, which
  lists only the copies in another order than now) lists these copies, each with how many apps would
  have to be moved, and puts the apps and widgets back in the order of the chosen one, for example
  after another program rearranged the widgets. It only reorders: the same apps, the same settings.
- An app that already waits in Garmin's queue for the device is not requested a second time.
- **Remove From Account Too** in the window (`apps remove --forget`) also removes the app
  from your Garmin account's app list; **Remove** leaves it there.
- A device that has no app list yet (`GARMIN/APPS/OUT.BIN`, before its first app) shows *No Connect
  IQ apps on the device*; its apps are only queued in Garmin Connect
  ([#14](https://github.com/TomaszBojanowski/openExpress/issues/14)).
- An app whose version in the Connect IQ Store asks for other permissions than before is installed
  or updated only once you allow them: the window lists them and asks, and `openexpress apps
  install` / `apps update` need `--allow-permissions`. A sync installs only what already waits in
  the queue, so it asks nothing.
- When a device refuses to create an app folder, it is not asked again until its software
  changes; the Apps page says so in one line, and apps that go there stay queued in Garmin
  Connect.

<p align="center">
  <img src="screenshots/apps.png" width="700" alt="Connect IQ apps">
</p>

## Music

The Music page (**Files…**, **Folders…**, **Add Playlist…**) and `openexpress music` copy music
(as Artist/Album), podcasts and audiobooks (by album) to the folders the device declares,
and write playlists as `.m3u8`. Files already on the device with the same size are skipped;
before copying, openExpress says which files on the device will be replaced. Each file and
playlist written is checked by its size on the device; one of another size is removed. Files
and playlists can be removed (the trash button, `openexpress music remove`); the album and artist
folders a removal leaves empty go too. In the Flatpak, the tracks of a playlist can be read only
from the Music and Downloads folders. Tested on a
fēnix 8, and reported working on other devices ([Supported devices](devices.md)).

<p align="center">
  <img src="screenshots/music.png" width="700" alt="Music">
</p>

## Activities

The Activities page and `openexpress activities` show the activities of the connected device,
over MTP or as a USB drive, and of its backups (`Garmin/Backups` in your Documents folder, or
`--backups DIR`).

### The activity journal

The first time you open the Activities page, a card asks **Keep an Activity Journal?**

- **Keep a Journal** is your yes: openExpress reads the activity files of the device once
  (*Reading the activities of this device…*) and keeps a summary and the shape of each on this
  computer. From then on it adds the new ones whenever the device is opened in the window, after
  a background sync and after `openexpress sync --apply`. Nothing is sent anywhere. What the
  journal holds, and what it never holds: [The activity journal](privacy.md#the-activity-journal).
- **Not Now**, and every visit before you answer: nothing is read or written for a journal, and
  the page lists the activities as before (below). After **Not Now** a line at the bottom of
  the page says what a journal shows, with a button to Preferences.

In Preferences → **Activity Journal**, **Keep an Activity Journal** turns it on or off (off keeps
what it holds) and **Delete the Activity Journal** deletes the journal of every device, after
asking. **Forget Device** deletes the journal of that device. When you are signed in, a device
registered to another Garmin Connect account gets no journal (the page says so at its bottom);
signed out, or when the account's devices cannot be read, openExpress cannot tell whose a device is
and keeps one. On the command line: `openexpress setup --activity-journal on` (or `off`), and
`openexpress activities journal`, which tells how many activities the journal of the connected
device holds, since when, its gaps and its size (`--all`: of every device; `--delete --apply`
deletes it).

### What is new

With the journal kept, the page shows what is new since the device's connection before this
one:

- on top how many new activities and since when (*Since yesterday*, a day's name, a date), and
  when the last sync uploaded to Garmin Connect, if it did after that connection;
- their distance, time, ascent and number in a card, and, when they climbed or went far enough,
  a comparison with a landmark (*That is the Eiffel Tower 2.1 times.*);
- a tile for each of the newest six: the shape of its track in the colour of its sport (or its
  sport's symbol), its numbers and its day; a tile says *Uploaded* when this computer's syncs
  know the activity is in Garmin Connect (sent by openExpress or found there already), and *Not
  uploaded yet* when its upload failed (tried again at the next sync). Files marked by a
  baseline (**Upload New Data Only** at the first sync, or `openexpress baseline --apply`) are
  *Uploaded* too; an activity this computer's syncs know nothing of has neither. With nothing
  new, the newest three under **Latest**;
- at the bottom how many earlier activities the device holds, and **Show All**, the list below.

Under what is new stands [the year](#the-year).

The first time, the page says *Activity journal started* and how many activities were read, from
which date. When older activities left the device before the journal could read them, it says
that too, unless the year shown below says it with their days.

### The year

Under what is new, the page shows the year of this device, from its journal alone (the activities
whose files the device has deleted since are counted too):

- how many activities, and their distance, time (pauses left out), ascent and longest streak, the
  most days in a row with an activity;
- a calendar with a cell for each day, a column for each week from Monday down, in five shades by
  how long the day's activities took: none, less than half an hour, from half an hour, from an
  hour and from two hours on. Point at a day or tap it, or move with the arrow keys, Home and
  End: the page says its date, how many activities and how long, to a screen reader too. In a
  narrow window the calendar is two half-years;
- its records: the longest run (on a treadmill too), the longest ride (on a trainer too, not on
  an e-bike), both by distance, and the day with the most ascent. One set by a new activity is
  marked *New*. A click on a record, or Enter, opens the page of its activity.

When the journal knows an activity of the year before, two buttons beside the heading switch
between the two years. Activities of earlier years stay in the journal; the page does not show
them.

What the journal knows begins with the oldest activity the device held when the journal read it
the first time. When that is after the first of January, the heading says since which day. Older
activities, of a backup, and those of a device whose clock was not set are not counted. Days whose
activities the device may have deleted before openExpress could record them are hatched, *Not
known*, with a sentence under the calendar that says from when to when.

<p align="center">
  <img src="screenshots/activities-year.png" width="700"
       alt="The year on the Activities page of a made-up watch: 145 activities in 2026, their distance, time, total ascent and longest streak, a calendar of the year in shades of blue, and the longest run, the longest ride and the most ascent in a day">
</p>

### The list

**Show All**, and the page without a journal, list the activities: the newest 30 first, then 30 more
with **Show 30 More** (`--limit N`, `--all`). Each has its sport, start, time (pauses left out),
distance, ascent and where it was read (the list gives kilometres and metres whatever the device's
units): the device, or the backup of a date for one the device no longer has. The list reads the
files when you open it. A file the device was still writing when it was connected says so (unplug
the device and plug it in again, then open the page again), as do a damaged file and a file that is
no FIT file.

### The page of an activity

A tile or a row (a click, or Enter) opens the page of the activity, read from its file:

- On top its kind (with its sub sport, such as *Trail running*), when it started and on which
  device, and its numbers in a card: distance, time, pace or speed and ascent; a workout without
  a distance: its time, calories, rest time and ascent. Each only when the file gives it.
- An activity with positions has a map of its track, its start and finish marked, the track coloured
  by the series chosen with the buttons under the map (**Heart rate**, **Elevation**, **Pace** or
  **Speed**, those the file gives): from blue (low, or a slow pace) to red (high, or a fast pace),
  with the legend and the **Colours** switch after the buttons. The first series colours it until
  you choose another, and the choice is kept for the next pages; a pace and a speed are one choice.
  With the colours off, or with one series only, there are no buttons. The place of the cursor of
  the profile and the chart is marked on the map. The colours cover the middle of the activity's
  range. The lowest and the highest twentieth of the values take the colour of the nearer end, so
  that one spike does not wash out the rest. The legend shows the two values between which the
  colours change, so they can differ from the lowest and highest values given elsewhere on the page.
  Streets and terrain come from OpenStreetMap only once you turn them on, with **Show the Map** or
  in Preferences → Activity Maps → **Streets and Terrain From OpenStreetMap** ([Activity maps from
  OpenStreetMap](privacy.md#activity-maps-from-openstreetmap)); until then the track is drawn on a
  plain grid. Ctrl + scroll or the buttons on the map zoom it.
- Its elevation: the lowest and the highest point, and its profile along the distance, its axes
  in the units of the device (along the time for a workout without a distance). A pause, or a
  stretch the device recorded no elevation for, is a gap in the line. A click or a drag on the
  profile places a cursor on the record nearest to it; once the profile has the focus, the arrows
  move it by a hundredth of the profile, Page Up and Page Down by a tenth, Home and End to the
  start and the end. Beside the title the distance and the elevation of the cursor's record then
  stand in place of the lowest and the highest point, such as *12.40 km · 431 m*.
- Its heart rate: the average and the highest, and the zones as the device worked them out, a bar
  of the share of each and a row for each with its bounds, time and share. When the whole time
  was below zone 1, one sentence says so instead.
- The chart shows heart rate or pace (or speed), one at a time, chosen with the buttons above it
  (the elevation has its profile); behind the heart rate, the bands of the zones, each named on the
  chart's right after a square of its colour. A click or a drag places its cursor, and the same keys
  as the profile's move it; it is one cursor: placed on the chart, the profile shows it at the same
  moment, and placed on the profile, the chart shows its value there. An activity with neither a
  heart rate nor a pace or speed has no chart.
- The laps: the device's or, when it kept none and the activity is at least two kilometres
  long, each kilometre (each mile from two miles, on a device set to miles). Choose one to see it
  on the map, and as a band with stronger edges on the chart and on the elevation profile;
  choose it again to take it off.
- The training effect and training load, then, in a row that opens, the details: elapsed and
  moving time, descent, elevation, best pace, cadence, steps, temperature and more, only those
  the file gives.

The page is in the units the device shows: kilometres or miles, metres or feet. The moving time,
the average moving pace, the temperatures with their decimal, the rest time of a strength workout
and the kilometres or miles of an activity without the device's own laps are worked out by
openExpress from what the device recorded, so they may differ slightly from Garmin Connect's; the
other values come from the summary the device wrote into its file.

<p align="center">
  <img src="screenshots/activity.png" width="800"
       alt="The page of a made-up trail run: its kind, date and device, its distance, time, pace and ascent, and its track on a plain grid coloured by heart rate, chosen with the buttons under it beside Elevation and Pace">
</p>

When the file of an activity is no longer on the device or in its backups, its tile opens what the
journal kept, and a line on the page says so: its numbers, the shape of its track on a plain grid in
the colour of its sport, its start marked, its elevation profile, and its heart rate with the share
of each zone (the journal keeps no bounds of the zones). Without the file there is no map, chart,
laps, training effect, details or GPX.

The export button of an activity, or `openexpress activities export NAME… --apply`, writes it
as a GPX 1.1 file named `YYYY-MM-DD HH.MM Sport.gpx`: each point with its position, elevation
and time, nothing else (no heart rate, no device, no serial number). The window asks where to
save it; the command line writes to `Garmin/GPX` in your Documents folder (or `--dest DIR`)
and never overwrites a file. An activity without GPS positions (a pool swim, strength
training) has no GPX.

`openexpress fit inspect FILE` tells what any FIT file on this computer holds: its type,
manufacturer, product and creation time, its messages and whether it is whole. Tested on files
of a fēnix 8.

<p align="center">
  <img src="screenshots/activities.png" width="700"
       alt="The Activities page of a made-up watch with its journal kept: what is new since the connection before this one, its numbers and a tile for each new activity, and under them the numbers of the year">
</p>

## Device Status

The Device Status page, last in the side panel, tells what needs attention on the connected
device and what takes its space. Nothing is sent, and nothing is removed but what you
choose under Free Up Space.

- **The summary on top:** the crashes of the last 30 days (only those that restarted the
  device), little free space (under 10 % of its capacity or 500 MB, whichever is smaller), error
  logs that could not be read (whether it crashed is then not known), or no problems found. A
  device that keeps no error logs or memory dumps shows no summary but says so in one sentence,
  and its row Device Status says "No diagnostic data"; error logs or dumps that could not be
  read are shown as *Not known*, never as *None*.
- **Storage:** the space of each kind of file, counted when the device was connected (and again
  after anything was written to it or removed from it), the largest first (a kind the device holds
  none of is left out) and the free space last; the kinds with a page of their own lead to it.
- **Crashes and Updates:** each crash once, from the device's error logs, its boot log, the copies
  on this computer and its connection log, with its details inside; the software updates, from its
  connection log (see [What is kept of each device](privacy.md#what-is-kept-of-each-device)); and
  when openExpress first saw the device. On a watch that hides its crash logs (such as a fēnix 8),
  crashes are counted from them only once they are copied (**Crash Logs**, **Copy**); until then the
  summary says so.
- **Free Up Space:** the files the device no longer needs, with their size, each removed with
  **Remove** only after a confirmation dialog:
  - the memory dumps except the newest: those whose copies fit in 100 MB are copied to this
    computer first (the dialog's button is then **Copy and Remove**), and the dialog names the
    others, removed without a copy;
  - the file of an update the device did not install, outside its main folder (the Updates page
    offers the update again); a software update waiting in the main folder is only shown, as
    removing it would cancel the update;
  - never activities, maps, music, courses, settings, map support files or satellite data;
  - the same list from the command line: `openexpress diagnostics --free-space`, a dry run until
    `--apply`.
- **Diagnostic Files** and **Report a Problem:** the copy of the diagnostic files (the same
  switch as in Preferences), the copies on this computer (**Open** shows their folder), the rows
  **Crash Logs** and **Memory Dumps**, each with **Copy**, and the report.

<p align="center">
  <img src="screenshots/status-history.png" width="700"
       alt="The Device Status page of an Edge 1050 bike computer: its software updates from 33.20 to 33.21 and from 33.21 to 33.22, and its first connection to this computer; its diagnostic files (two copies on this computer, one memory dump) and Report a Problem">
</p>

The device page leads there from its rows **Device Storage** and **Device Status**.

A remembered device that is not connected has the row **Device Status** under **Tools** of its
view, when this computer has records of it: the same page from those records only, as of its
last connection (said in a banner on top): its storage then, its crashes and updates, its
copies and its memory dumps as that connection counted them. What needs the device (Free Up
Space, copying its crash logs and memory dumps, the report) is left out until it is connected.

## Sync details

- The device must be registered to the Garmin account you are signed in to. Before every sync
  and every Connect IQ operation the account's device list is fetched from Garmin Connect; if
  the device is not on it, or the list cannot be fetched, nothing is uploaded and nothing is
  written to the device. `openexpress baseline` needs a login too. Features without the account
  (backup, software updates, maps, music) work with any device.
- A device whose data Garmin Connect does not take is not synced in the window: one whose
  `GarminDevice.xml` declares no data that goes from it, or one Garmin's update server says
  Garmin Connect does not take (connect support: Disabled), such as a car navigator. Its device
  page has no **Sync** button and no sign-in bar, says why in place of the sync, and the account
  is not asked about it; its software updates and maps work as on any device. When that server
  does not answer, the device is synced as any other. A drive that is not synced has no **Sync**
  button either.
- Adding a device to the account (experimental): a device the account does not list can be added
  from openExpress: **Add to Account** on the banner or on the device page, or `openexpress
  register` (a dry run; `--apply` adds it). The confirmation dialog names the device and the account
  first. openExpress sends Garmin the device's `GarminDevice.xml` and adds it as an active device
  (one Garmin keeps as retired is made active), then reads the account's list again to check. Garmin
  refuses a device of another account; its owner has to remove it there first. Nothing is written to
  the device, and its primary training device is not changed. A device is removed from an account
  only in Garmin Connect.
- TrueUp (`FIT_TYPE_39`): when you own several Garmin devices, Garmin Connect asks the client to
  check back after a delay and then sends adjusted daily totals, which are written to the device.
  openExpress waits the whole delay when it is under five minutes and 90 s otherwise, at most three
  times; the window and the command line show how much of the wait has passed. **Stop Waiting** in
  the window, or Ctrl+C on the command line during the wait, stops it: the sync ends as usual,
  nothing of TrueUp is written, and it comes with the next sync.
- Connect IQ apps queued for the device (e.g. chosen in the Connect IQ Store on your phone) are
  installed during a sync, except on devices that hide their app folder, where they stay queued
  ([Connect IQ apps](#connect-iq-apps)). New watch faces are installed but not activated.
- The dry run (`openexpress sync` without `--apply`) also says what each file waiting in Garmin
  Connect is before a sync writes it to the device – a workout's sport, name and steps, a
  course's sport and name, a schedule's days – who made it, and whether it is whole. It
  downloads them into memory only and acknowledges nothing, so the sync downloads them again.
  Tested on a fēnix 8 over MTP.
- Garmin Connect also forwards to each of your devices the measurements your other devices
  made. The dry run says who made each file (another device of your account by its name, "this
  device", Garmin Connect), and the program's log says it for each file a sync writes to the
  device.
- A FIT file the device wrote while it was connected over MTP (a Garmin Coach plan, for example) may
  read cut short: gvfs keeps the size the file had when it was first looked at. At the first such
  file a sync mounts the device again for a moment, which gives fresh sizes, and reads the file once
  more. This happens at most once per sync. The progress says *Refreshing the device's files…*, and
  the device disappears from the file manager for that moment. A file still cut short is not
  uploaded: the summary says so, and the next sync reads it again. If the device is not mounted
  again, the sync stops and says to unplug it and plug it in again. A device connected as a USB
  drive needs none of this.
- **Last Sync** on the device page, `openexpress sync` and the notification of the background
  sync use the same words for what a sync found, uploaded and received; on the device page and
  in `openexpress status` the row also says how many activities the connected device has to
  upload now (*2 activities to upload now*), or *Never synced*. Its details name the files by
  their type and warn when Garmin rejected a file or a step failed.
- The Flatpak and the version from source keep separate records of what they uploaded
  ([The Flatpak and the version from source](install.md#the-flatpak-and-the-version-from-source)).

## Satellite data (experimental)

Some devices keep the satellite data that speeds up their first GPS fix in files that the phone app
refreshes. openExpress refreshes only the files a device already keeps, in a format it knows,
downloaded from Garmin's server as it sends them, never changed, without your account or any detail
of the device. The device page of such a device shows **Satellite Data**; turned on, each sync gets
Garmin's current file (kept for four hours) and writes it when the device's is due, as below (one of
a form or a size openExpress does not know is not written, and the row says so; nor is a file of
another format on the device ever replaced):

- Older watches such as the Forerunner 45: `GARMIN/REMOTESW/CPE.BIN`, when it differs from the
  watch's. If the watch rejects it (it renames it to `CPE_BAD.bin`), openExpress turns the
  switch off for that watch and says so; turned on again, the next sync or the button **Update
  Satellite Data Now** tries once more.
- fēnix 8: `GPE.bin` (data for seven days, written when the watch's is older than a day) and
  `GPES.bin` (twelve hours, written when older than four hours) in `GARMIN/RemoteSW`, over a
  direct USB connection (the watch disappears from the file manager for a moment; in the Flatpak
  this needs its USB permission). The watch hides them from the file manager once it has
  unpacked them; openExpress looks for them over that direct USB connection when the device page
  is opened (for a watch it does not know yet, at most once a day), so the row appears without a
  first sync.
  If the file is still exactly as openExpress wrote it when the next one is due, although the
  watch was unplugged in between, the watch has not taken it: openExpress says so and turns the
  switch off.
- Edge 1050: only `GPES.bin`, which the file manager shows, so the row appears as soon as the
  device page is opened; written when the Edge's is older than four hours, over a direct USB
  connection. The Edge unpacks it about two minutes after it is unplugged.
- A watch that keeps the seven days' file as `CPE.BIN` in `GARMIN/RemoteSW`, as a Forerunner 970
  does: the same file as `GPE.bin` of a fēnix 8, written in the same way when the watch's is older
  than a day. The watch keeps it where the file manager shows it, byte for byte as written, so
  openExpress counts it as taken once the watch has been unplugged and plugged in again. Whether
  the watch uses it, nothing on the watch tells: openExpress cannot tell a file the watch uses from
  one it ignores. `CPE.BIN` is told by its content: a Forerunner 45 keeps a file of another kind
  under that name.

The button beside the switch, **Update Satellite Data Now**, does the same at once and without a
sync: it gets Garmin's file and writes it when the device's is due. Nothing is uploaded, nothing
else is written to the device, and you need not be signed in to Garmin Connect. A watch that
connects as a USB drive is then to be ejected, as after a sync.

With the switch on, opening the device page reads the time of the data in these files (once a
connection; on a fēnix 8 over that direct USB connection) and the row says whether the data on
the device is current, or how old it is: in hours under a day, in days after. Current means no
older than the age from which a sync writes a newer file. When they cannot be read, the row says
when openExpress last wrote them, never a guess. Right after a write it says when and adds that
the device takes it in once unplugged (not for a watch that keeps the file as written). `openexpress status` says the same; it reads only the
files the file manager shows and opens no direct USB connection. The
[log](troubleshooting.md#log-file) says which of these files the device keeps, their sizes and
formats.

## A device that stops responding

Over MTP a device can stop answering in the middle of a read: its MTP session hangs while the cable
and USB are fine, and a program waiting for it would wait for ever. openExpress gives up once the
device has answered nothing for a while and no other program is at work with it. A large file that
comes steadily is read whole, however long it takes, and a slow watch is not given up while it still
answers. While another program copies files to the device, openExpress goes on waiting, though not
for ever. When it gives up, the operation ends with *The device stopped responding. Unplug it and
plug it in again.*, and nothing more is asked of that device until it is unplugged, as its
connection (gvfs) stays blocked:

- A sync stops. The files it uploaded before stay uploaded; a file from Garmin Connect that was
  not written to the device is not acknowledged, so it comes again with the next sync. A backup
  leaves no partial folder. The command line says it once and ends with exit code 1.
- The window shows a banner with the device's name on the start page and on the device page,
  closes the device, and does not open it again while it stays plugged in; other devices
  connected work as usual. The banner goes away once the device is unplugged or restarted.

Unplug the cable and plug it in again: that ends the hung session in the device. A window
started again before that finds out at its first read of the device. Writing to the device has no
such limit; after a stall a write fails at once. The
[log](troubleshooting.md#log-file) says how long the device had been idle before it stopped, how
long its connection had been open and whether openExpress had mounted the device, never a file
name; a slow answer is noted too.

## Configuration

### Languages

The interface is available in English, Polish, German, Czech, French and Spanish (untranslated texts
stay in English). The language follows the system locale; you can override it:

- in the window: main menu (☰) → Preferences → Language → **Interface Language** (after the
  application is restarted),
- for one command: `openexpress --lang pl …` or `OPENEXPRESS_LANG=pl`,
- permanently: `openexpress setup --ui-language pl` (`system` restores the default).

Garmin's sign-in page and the answers of its servers use the same language; `openexpress
setup --locale de_DE` sets another one for them.

### Cache

Downloaded maps and software updates, device pictures and app icons, files on their way to the
device and large files read from it (each deleted as soon as it is read) are kept in
`~/.cache/openexpress` (the Flatpak:
`~/.var/app/io.github.tomaszbojanowski.OpenExpress/cache/openexpress`; each installation has its
own), in six parts: `maps`, `updates`, `pictures`, `answers` (what Garmin's servers answered a
moment ago: see [How long Garmin's answers are kept](privacy.md#how-long-garmins-answers-are-kept)),
`tiles` (the tiles of OpenStreetMap under the maps of activities, once they are turned on) and
`temp` (the files on their way to the device and those read from it). `openexpress cache` shows how
big each part is, `openexpress cache --clear --apply` empties all of them except the pictures of the
devices openExpress remembers (`--only pictures` deletes those too) and `openexpress cache --clear
--only maps,updates --apply` only those named (without `--apply` it says what it would free). In the
window, Preferences → **Storage** has a row for each part with a trash button, and **Clear All**;
maps, updates and **Clear All** ask first. Maps are then downloaded again when they are installed or
updated. Nothing is cleared while a download, an install or a copy to the device is running.
