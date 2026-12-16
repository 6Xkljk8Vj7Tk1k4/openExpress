"""The Music page of the window: the trash of a file or of a playlist asks before it removes, as
every other trash of the window does; nothing goes before the yes. Made-up files; nothing reaches
a device."""

import types

import pytest
from fakes import descendants, device_session, page_window, window_methods

from openexpress import music
from openexpress.music import DeviceMedia

pytestmark = pytest.mark.needs_display

TRACK = DeviceMedia("Music/Someone/Album/Morning Song.mp3", 3_000_000, "track")
PLAYLIST = "Music/Morning run.m3u8"


@pytest.fixture
def page(in_the_window, monkeypatch):
    """The page of a device that plays tracks and keeps playlists, the questions it asks and
    what it removes."""
    questions, removed, roots = [], [], []

    def confirm(_parent, name, heading, body, *answers, **_kw):
        questions.append(types.SimpleNamespace(name=name, heading=heading, body=body,
                                               answers=answers))

    in_the_window("confirm", confirm)
    def remove(storage, paths, kind_roots=()):
        roots[:] = kind_roots
        removed.extend(paths)
        return paths

    monkeypatch.setattr(music, "remove", remove)
    win, section = page_window("music")
    folder = types.SimpleNamespace(path="Music/")
    targets = {music.KINDS["track"]: [folder], music.PLAYLIST: [folder]}
    dev = types.SimpleNamespace(targets=lambda datatype: targets.get(datatype, []), unit_id=None)
    win.session = device_session(device=dev, storage=None)
    win.choose_music = win.choose_playlist = lambda *a, **kw: None
    win.load_section = lambda key, force=False: None
    win.toasts = []
    win.toast = win.toasts.append
    window_methods(win, ["show_music", "confirm_remove_music", "remove_music", "_removed_files"])
    win.show_music(([TRACK], [PLAYLIST]), free=None)
    win.roots_given = roots
    return win, section, questions, removed


def trash(section, tooltip: str):
    from gi.repository import Gtk

    (button,) = [w for w in descendants(section.page)
                 if isinstance(w, Gtk.Button) and w.get_tooltip_text() == tooltip]
    return button


@pytest.mark.parametrize("tooltip, heading, body, path", [
    ("Remove Morning Song.mp3", "Remove Morning Song.mp3?",
     "Music/Someone/Album/Morning Song.mp3 (3.0 MB) will be removed from the device.",
     TRACK.path),
    ("Remove Morning run.m3u8", "Remove Morning run.m3u8?",
     "Music/Morning run.m3u8 will be removed from the device; its music stays.", PLAYLIST),
])
def test_the_trash_asks_before_it_removes(page, tooltip, heading, body, path):
    win, section, questions, removed = page
    trash(section, tooltip).emit("clicked")
    assert removed == []  # nothing before the yes
    (q,) = questions
    assert (q.name, q.heading, q.body) == ("music-remove", heading, body)
    (yes,) = q.answers
    assert (yes.label, yes.look) == ("Remove", "destructive")
    yes.run()
    assert removed == [path] and win.toasts == ["Removed 1 file"]
    # The folders of the kinds, which the removal of empty folders never touches.
    assert win.roots_given == ["Music", "Music"]


def test_no_answer_removes_nothing(page):
    win, section, questions, removed = page
    trash(section, "Remove Morning Song.mp3").emit("clicked")
    assert len(questions) == 1 and removed == []  # closed or Cancel: no answer runs


def test_a_playlist_not_on_this_computer_asks_for_a_file(in_the_window):
    """A playlist is one file: chosen where it has no path on this computer, the toast asks for a
    file, as for a course or a map."""
    from openexpress.gui import music_page

    asked = []
    in_the_window("choose_local_file",
                  lambda win, title, name, patterns, not_local, then: asked.append(not_local))
    music_page.MusicPage.choose_playlist(types.SimpleNamespace(add_playlist=None))
    assert asked == ["Choose a file stored on this computer"]


def test_the_trash_over_mtp_removes_the_folders_the_file_left_empty(in_the_window):
    """The user's way over MTP: the trash, the yes, the removal on the device (GioStorage on
    made-up gvfs files): the album and the artist the file left empty go, the folder of the
    kind and a folder with anything in it stay; the toast says the file alone."""
    from gio_fake import MtpFiles

    from openexpress.device.gio_storage import GioStorage

    questions = []
    in_the_window("confirm", lambda _parent, name, heading, body, *answers, **_kw:
                  questions.append(answers))
    files = MtpFiles({"Music": None, "Music/Someone": None, "Music/Someone/Album": None,
                      "Music/Someone/Album/Morning Song.mp3": b"a",
                      "Music/Kept": None, "Music/Kept/cover.jpg": b"not music"})
    mtp = GioStorage("mtp://Made_Up_Device/Internal")
    mtp.root = files.file()
    win, section = page_window("music")
    folder = types.SimpleNamespace(path="Music/")
    targets = {music.KINDS["track"]: [folder], music.PLAYLIST: [folder]}
    dev = types.SimpleNamespace(targets=lambda datatype: targets.get(datatype, []), unit_id=None)
    win.session = device_session(device=dev, storage=mtp)
    win.choose_music = win.choose_playlist = lambda *a, **kw: None
    win.load_section = lambda key, force=False: None
    win.toasts = []
    win.toast = win.toasts.append
    window_methods(win, ["show_music", "confirm_remove_music", "remove_music", "_removed_files"])
    win.show_music(([TRACK], []), free=None)
    try:
        trash(section, "Remove Morning Song.mp3").emit("clicked")
        ((yes,),) = questions
        yes.run()
    finally:
        files.clean()
    assert files.tree == {"Music": None, "Music/Kept": None,
                          "Music/Kept/cover.jpg": b"not music"}
    assert win.toasts == ["Removed 1 file"]
