"""Every question of the window (gui.window_tasks.confirm) answered with the keys, as a person
does, over the real window: Enter right after it opens gives its default answer, or Cancel where
it has none, so never an answer that removes or changes something; Escape closes it with nothing
done; its answer is reached with Tab. Each question in every language and width of the window
where its buttons stand one under another, and in one where they stand side by side; what an
answer does is told by the calls the program makes (test_dialog_clicks.OPENERS), and for a device
and a file by what is still there."""
import json
import logging
import types

import pytest
import test_dialog_clicks as clicks
from fakes import descendants, fill_remembered, iterate, on_screen, turn_until
from test_narrow_window import UNIT, narrow_window  # noqa: F401

pytestmark = [pytest.mark.needs_display]

# Per question: one place (language and width of the window) where its buttons stand side by side,
# None where they never do; then the widths where they stand one under another, with the languages
# ("*": all six). A window narrower than 460 px is where libadwaita moves the focus off the default.
PLACES = {
    "activity-journal-delete": ("en 360", ""),
    "add-to-account": ("en 620", "360 *; 620 de fr es; 1000 de fr es"),
    "app-forget": (None, "360 *; 620 *; 1000 *"),
    "app-permissions": (None, "360 *; 620 *; 1000 *"),
    "app-remove": (None, "360 *; 620 *; 1000 *"),
    "cache-clear": ("en 360", ""),
    "course-add": ("en 360", ""),
    "course-remove": ("en 360", ""),
    "eject-ask": ("en 360", "360 cs; 620 cs; 1000 cs"),
    "eject-retry": ("en 360", "360 pl de cs es; 620 pl de es; 1000 pl de es"),
    "first-sync": (None, "360 *; 620 *; 1000 *"),
    "forget-device": ("en 360", "360 cs; 620 cs; 1000 cs"),
    "free-dumps": ("pl 620", "360 *; 620 en de cs fr es; 1000 en de cs fr es"),
    "free-update": ("en 360", ""),
    "login-needs-installer": (None, "360 *; 620 *; 1000 *"),
    "map-install": (None, "360 *; 620 *; 1000 *"),
    "map-old-files": ("en 360", ""),
    "map-remove": ("en 360", ""),
    "music-copy": ("en 360", ""),
    "music-remove": ("en 360", ""),
    "order-choose": ("en 360", ""),
    "order-restore": (None, "360 *; 620 *; 1000 *"),
    "own-map-add": ("en 360", ""),
    "own-map-remove": ("en 360", ""),
    "playlist-add": ("en 360", "360 de"),
    "primary-training": ("en 360", ""),
    "primary-wearable": ("en 360", ""),
    "update-install": (None, "360 *; 620 *; 1000 *"),
    "update-install-all": (None, "360 *; 620 *; 1000 *"),
}
LANGUAGES = ("en", "pl", "de", "cs", "fr", "es")


def _places(side, under):
    if side is not None:
        language, width = side.split()
        yield language, int(width)
    for part in filter(None, under.split("; ")):
        width, *languages = part.split()
        for language in LANGUAGES if languages == ["*"] else languages:
            yield language, int(width)


CASES = [pytest.param(name, language, width, id=f"{name}-{language}-{width}")
         for name, (side, under) in PLACES.items() for language, width in _places(side, under)]


def test_every_question_is_here():
    """Every question has its places (a new one: added to PLACES)."""
    import ast
    from pathlib import Path

    gui = Path(__file__).resolve().parent.parent / "openexpress" / "gui"
    names = set()
    for path in gui.glob("*.py"):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if (isinstance(node, ast.Call) and getattr(node.func, "id", None) == "confirm"
                    and isinstance(node.args[1], ast.Constant)):
                names.add(node.args[1].value)
    assert names == set(PLACES)


@pytest.fixture
def over(monkeypatch, narrow_window, x_input):
    """over(language, width): the real window at that width, the pointer on it (its keys go to it);
    every question presented over it, in `over.shown`."""
    from gi.repository import Adw

    shown = []
    present = Adw.AlertDialog.present

    def make(language, width):
        win = narrow_window(language, width=width)
        assert win.get_width() == width
        monkeypatch.setattr(Adw.AlertDialog, "present",
                            lambda self, parent: (shown.append(self), present(self, win)))
        x_input.move(*on_screen(win, width / 2, 12))
        return win

    make.shown = shown
    yield make
    for dialog in shown:
        dialog.force_close()


def _buttons(dialog):
    """The buttons of the dialog's answers, by their words (not those below its text)."""
    from gi.repository import Gtk

    extra = dialog.get_extra_child()
    return {b.get_label(): b for b in descendants(dialog) if isinstance(b, Gtk.Button)
            and b.get_mapped() and b.get_label() and (extra is None or not b.is_ancestor(extra))}


def _open(over, ctx, name):
    """The question opened as its button opens it; given once it has had a few frames."""
    before = len(over.shown)
    clicks.OPENERS[name](ctx)
    assert turn_until(lambda: len(over.shown) > before and over.shown[-1].get_mapped())
    iterate(0.2)
    return over.shown[-1]


def _said(caplog, name):
    return [m.split(": ", 1)[1] for m in caplog.messages if m.startswith(f"dialog {name}: ")]


@pytest.mark.parametrize(("name", "language", "width"), CASES)
def test_enter_gives_the_default_escape_nothing_and_tab_reaches_what_removes(
        over, x_input, monkeypatch, in_the_window, caplog, name, language, width):
    from gi.repository import Adw

    win = over(language, width)
    ctx = types.SimpleNamespace(effects=[], monkeypatch=monkeypatch, in_the_window=in_the_window)

    def asked():
        """The question opened again; what was done and said before it opened, forgotten."""
        dialog = _open(over, ctx, name)
        ctx.effects.clear()
        caplog.clear()
        return dialog

    def answered(dialog):
        assert turn_until(lambda: not dialog.get_mapped())
        return _said(caplog, name), list(ctx.effects)

    with caplog.at_level(logging.INFO, logger="openexpress.gui"):
        dialog = asked()
        cancel = dialog.get_response_label("cancel")
        removing = [label for label, button in _buttons(dialog).items()
                    if label != cancel and button.has_css_class("destructive-action")]
        default = dialog.get_default_response()
        x_input.key("Return", wait=0.1)
        said, done = answered(dialog)
        if default in (None, "cancel"):
            assert (said, done) == (["cancelled"], [])
        else:
            assert said == [default] and done
            assert dialog.get_response_appearance(default) != Adw.ResponseAppearance.DESTRUCTIVE

        dialog = asked()
        x_input.key("Escape", wait=0.1)
        assert answered(dialog) == (["cancelled"], [])

        for label in removing:
            dialog = asked()
            button = _buttons(dialog)[label]
            for _tab in range(6):
                if win.get_focus() is button:
                    break
                x_input.key("Tab", wait=0.1)
            assert win.get_focus() is button
            x_input.key("Return", wait=0.1)
            said, done = answered(dialog)
            assert len(said) == 1 and said != ["cancelled"] and done


# The questions whose default answer starts a task.
TASK_DEFAULT = ("course-add", "eject-ask", "first-sync")


@pytest.mark.parametrize(("name", "language", "width"),
                         [c for c in CASES if c.values[0] in TASK_DEFAULT])
def test_enter_over_a_busy_window_gives_cancel_never_an_answer_that_starts_a_task(
        over, x_input, monkeypatch, in_the_window, caplog, name, language, width):
    """The question opened while the window is busy (a task runs, which would refuse another):
    its answers that start a task are not available, the focus is on Cancel, and Enter cancels,
    whatever its default answer."""
    from gi.repository import Gtk

    window = clicks._window
    monkeypatch.setattr(clicks, "_window", lambda **kw: window(**{**kw, "busy": True}))
    win = over(language, width)
    ctx = types.SimpleNamespace(effects=[], monkeypatch=monkeypatch, in_the_window=in_the_window)
    with caplog.at_level(logging.INFO, logger="openexpress.gui"):
        dialog = _open(over, ctx, name)
        default = dialog.get_default_response()
        assert default not in (None, "cancel") and not dialog.get_response_enabled(default)
        assert turn_until(lambda: isinstance(win.get_focus(), Gtk.Button) and
                          win.get_focus().get_label() == dialog.get_response_label("cancel"))
        ctx.effects.clear()
        caplog.clear()
        x_input.key("Return", wait=0.1)
        assert turn_until(lambda: not dialog.get_mapped())
        assert (_said(caplog, name), ctx.effects) == (["cancelled"], [])


def _key_on(win, x_input, button, key):
    """A key pressed while `button` has the focus, as Tab leaves it there."""
    button.grab_focus()
    assert turn_until(button.has_focus)
    x_input.key(key)


@pytest.mark.parametrize("width", [360, 1000])
def test_the_remembered_device_stays_after_enter_and_escape(narrow_window, x_input, width):
    """Forget Device pressed with the keys, then Enter, then Escape: the device is still known;
    only Tab to Forget and Enter forget it."""
    from gi.repository import Gtk

    from openexpress import known_devices

    known = known_devices.remember(UNIT, "Edge 1050", "006-B4440-00", "33.13", "mtp", now=1.0)
    win = narrow_window("en", width=width)
    fill_remembered(win, known)
    win.navigation.set_animate_transitions(False)
    win.navigation.push(win.remembered.page)
    x_input.move(*on_screen(win, width / 2, 12))
    (forget,) = [w for w in descendants(win.remembered.forget_group) if isinstance(w, Gtk.Button)
                 and w.get_mapped() and w.get_label()]
    for key in ("Return", "Escape", "Tab"):
        _key_on(win, x_input, forget, "space")
        assert turn_until(lambda: win.get_visible_dialog() is not None)
        dialog = win.get_visible_dialog()
        iterate(0.2)
        if key == "Tab":
            button = _buttons(dialog)["Forget"]
            for _tab in range(6):
                if win.get_focus() is button:
                    break
                x_input.key("Tab")
            x_input.key("Return")
        else:
            x_input.key(key)
        assert turn_until(lambda: win.get_visible_dialog() is None)
        assert list(known_devices.load()) == ([] if key == "Tab" else [UNIT])


@pytest.mark.parametrize("width", [360, 1000])
def test_the_activity_journal_stays_after_enter_and_escape(narrow_window, x_input, width):
    """The question before the activity journal is deleted, with the keys: after Enter and after
    Escape its file is still there; Tab to Delete and Enter delete it."""
    from openexpress import activity_journal
    from openexpress.gui.preferences import ask_to_delete_the_journal

    journal = activity_journal.path(UNIT)
    journal.parent.mkdir(parents=True, exist_ok=True)
    journal.write_text(json.dumps({"v": 1, "kind": "connection", "at": "2026-01-01T10:00:00+00:00",
                                   "on_device": 1, "oldest": None, "newest": None}) + "\n")
    win = narrow_window("en", width=width)
    win._journal_delete = None
    x_input.move(*on_screen(win, width / 2, 12))
    for key in ("Return", "Escape", "Tab"):
        ask_to_delete_the_journal(win)
        assert turn_until(lambda: win.get_visible_dialog() is not None)
        dialog = win.get_visible_dialog()
        iterate(0.2)
        if key == "Tab":
            button = _buttons(dialog)["Delete"]
            for _tab in range(6):
                if win.get_focus() is button:
                    break
                x_input.key("Tab")
            x_input.key("Return")
        else:
            x_input.key(key)
        assert turn_until(lambda: win.get_visible_dialog() is None)
        assert journal.exists() == (key != "Tab")
