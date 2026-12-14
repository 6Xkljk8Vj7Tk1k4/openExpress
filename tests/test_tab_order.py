"""Tab and Shift+Tab through the window as a person presses them (the keys of the hidden X server):
the focus never stays where it is, and goes past what takes none (the legend of the zones, a row
of words that wraps); the side panel of the device view is one stop of Tab, its arrows go from
page to page and only Enter or a click opens one, which is then read."""
import time

import pytest
from fakes import descendants, iterate, on_screen, turn_until
from test_narrow_window import NARROWEST, _fill, _in_place, _journal_line, narrow_window  # noqa: F401

pytestmark = [pytest.mark.needs_display]
WIDTHS = [NARROWEST, 1000]


def _settled(win) -> None:
    """The bar of the page in place and every stack done with its change (a page on its way out
    is still mapped and would take the focus)."""
    from gi.repository import Gtk

    deadline = time.monotonic() + 3
    while time.monotonic() < deadline and not _in_place(win):
        iterate(0.02)
    while time.monotonic() < deadline and any(s.get_transition_running() for s in descendants(win)
                                              if isinstance(s, Gtk.Stack)):
        iterate(0.05)
    iterate(0.3)


def _device_page(narrow_window, page: str, width: int):
    """The device view at `page` (test_narrow_window._fill), in English, `width` wide."""
    win = narrow_window("en", width=width)
    key = _fill(win, page)
    win.navigation.set_animate_transitions(False)
    win.navigation.push(win.device_view)
    win.select_section(key)
    _settled(win)
    return win


def _within(widget, root) -> bool:
    return widget is not None and (widget is root or widget.is_ancestor(root))


def _presses(win, x_input, start, *held, times: int = 12) -> list:
    """The focus after each of `times` presses of Tab (with `held`, as "Shift") from `start`;
    the focus never three presses in a row on the same widget."""
    start.grab_focus()
    iterate(0.1)
    went = [win.get_focus()]
    for _press in range(times):
        x_input.key("Tab", *held, wait=0.1)
        went.append(win.get_focus())
        assert not (went[-1] is went[-2] is went[-3] if len(went) > 2 else False), \
            f"the focus stays on {type(went[-1]).__name__}"
    return went


# --- what takes no focus in a FlowBox --------------------------------------------------------------

def _journal_page(narrow_window, width: int):
    """An activity opened from the activity journal (the file gone from the device): the times
    in each zone without their bounds, so the bar of the zones with its legend."""
    from openexpress.gui import activity_map, activity_page

    win = narrow_window("en", width=width)
    _fill(win, "activities")
    win.navigation.set_animate_transitions(False)
    win.navigation.push(win.device_view)
    win.select_section("activities")
    activity_map.set_tiles(False)
    line = {**_journal_line(), "sport": 1, "timer_time": 6_400.0, "elapsed_time": 6_500.0,
            "distance": 15_000.0, "ascent": 400, "min_altitude": 200.0, "max_altitude": 470.0,
            "avg_heart_rate": 140, "max_heart_rate": 165, "zones": [300, 900, 4400, 750, 50, 0],
            "avg_speed": 2.4, "calories": 1_000, "profile": [210, 330, 470, 260, 200]}
    activity_page.open_from_journal(win, line)
    iterate(0.4)
    return win, win.navigation.get_visible_page()


@pytest.mark.parametrize("width", WIDTHS)
def test_tab_goes_on_past_the_legend_of_the_zones(narrow_window, x_input, width):
    """Tab from the row of the zones' bar and legend goes on to what follows it; Shift+Tab from
    there comes back to that row and goes on before it."""
    from gi.repository import Gtk

    from openexpress.gui.activity_zones import ZoneShares

    win, page = _journal_page(narrow_window, width)
    x_input.move(*on_screen(win, width / 2, 12))
    (shares,) = [w for w in descendants(page) if isinstance(w, ZoneShares) and w.get_mapped()]
    row = shares.get_ancestor(Gtk.ListBoxRow)
    went = _presses(win, x_input, row, times=4)
    after = next((w for w in went if w is not None and not _within(w, row)), None)
    assert after is not None, "Tab stays in the row of the zones"
    back = _presses(win, x_input, after, "Shift", times=6)
    assert any(w is row for w in back)
    assert not _within(back[-1], row)


@pytest.mark.parametrize("width", WIDTHS)
def test_tab_goes_through_a_wrapping_row_where_libadwaita_has_no_wrap_box(narrow_window, x_input,
                                                                          in_the_window, width):
    """With a libadwaita older than 1.7 (no WrapBox: a FlowBox), the page Updates: Tab from its
    first button reaches every button of the page, Shift+Tab from the last comes back to the
    first, the focus nowhere kept."""
    from gi.repository import Gtk

    in_the_window("WRAP_BOX", None)
    win = _device_page(narrow_window, "updates-beta", width)
    page = win.pages.get_visible_child()
    x_input.move(*on_screen(win, width / 2, 12))
    buttons = [w for w in descendants(page) if isinstance(w, Gtk.Button) and w.get_mapped()
               and w.is_sensitive() and w.get_focusable()]
    assert any(w.get_ancestor(Gtk.FlowBox) is not None for w in descendants(page))
    went = _presses(win, x_input, buttons[0], times=3 * len(buttons) + 6)
    assert [b for b in buttons if not any(w is b for w in went)] == []
    back = _presses(win, x_input, buttons[-1], "Shift", times=3 * len(buttons) + 6)
    assert any(w is buttons[0] for w in back)


# --- the side panel ------------------------------------------------------------------------------

@pytest.fixture
def loads(monkeypatch):
    """The sections the window reads, in order (MainWindow.load_section)."""
    from openexpress.gui.app import MainWindow

    read = []
    monkeypatch.setattr(MainWindow, "load_section", lambda self, key, force=False: read.append(key))
    return read


def _panel(win):
    rows = []
    row = win.nav.get_first_child()
    while row is not None:
        rows.append(row)
        row = row.get_next_sibling()
    return rows


def test_tab_is_one_stop_in_the_side_panel_and_opens_nothing(narrow_window, x_input, loads):
    """Unfolded: Tab from the row of the page shown leaves the side panel at once; Shift+Tab
    back comes to that row, and once more leaves the panel; no page changes, none is read."""
    win = _device_page(narrow_window, "device", 1000)
    x_input.move(*on_screen(win, 500, 12))
    shown = win.pages.get_visible_child_name()
    rows = _panel(win)
    chosen = win.nav.get_selected_row()
    loads.clear()
    went = _presses(win, x_input, chosen, times=1)
    assert not _within(went[-1], win.nav)
    back = _presses(win, x_input, went[-1], "Shift", times=2)
    assert back[1] is chosen and not _within(back[2], win.nav)
    assert (win.pages.get_visible_child_name(), loads) == (shown, [])
    assert len(rows) > 2


@pytest.mark.parametrize("width", WIDTHS)
def test_the_arrows_go_from_page_to_page_and_enter_opens_one(narrow_window, x_input, loads, width):
    """Down twice from the row of the page shown: the focus on the row two below, the page
    shown and read as it was; Enter there opens that page and reads it, once."""
    win = _device_page(narrow_window, "device", width)
    if win.split.get_collapsed():
        win.split.set_show_content(False)
        iterate(0.3)
    x_input.move(*on_screen(win, width / 2, 12))
    shown = win.pages.get_visible_child_name()
    rows = _panel(win)
    chosen = win.nav.get_selected_row()
    chosen.grab_focus()
    iterate(0.1)
    loads.clear()
    for _down in range(2):
        x_input.key("Down", wait=0.1)
    target = rows[rows.index(chosen) + 2]
    assert win.get_focus() is target
    assert (win.pages.get_visible_child_name(), loads) == (shown, [])
    x_input.key("Return", wait=0.3)
    assert (win.pages.get_visible_child_name(), loads) == (target.key, [target.key])
    assert win.nav.get_selected_row() is target
    if win.split.get_collapsed():
        assert win.split.get_show_content()


def test_the_row_chosen_and_then_unchosen_is_chosen_again_and_nothing_is_read(narrow_window,
                                                                               loads):
    """A click with Ctrl on the row chosen unchooses it (as unselect_all does): it is chosen again,
    the page shown as it was, nothing read."""
    win = _device_page(narrow_window, "device", 1000)
    shown, chosen = win.pages.get_visible_child_name(), win.nav.get_selected_row()
    loads.clear()
    win.nav.unselect_all()
    iterate(0.1)
    assert (win.nav.get_selected_row(), win.pages.get_visible_child_name(), loads) == (
        chosen, shown, [])


# --- every page: Tab round the window and back ----------------------------------------------------

def _controls(root) -> list:
    """What a person with the keyboard must reach on `root`: its buttons, switches, entries and
    choices, the rows that act and the program's own areas (the calendar, a chart); not the
    buttons of the window itself."""
    from gi.repository import Adw, Gtk

    kinds = (Gtk.Button, Gtk.Switch, Gtk.CheckButton, Gtk.DropDown, Gtk.Entry, Gtk.SpinButton,
             Gtk.Scale, Adw.ExpanderRow)
    return [w for w in descendants(root)
            if w.get_mapped() and w.is_sensitive() and w.get_focusable() and w.get_can_focus()
            and w.get_ancestor(Gtk.WindowControls) is None and not isinstance(w, Gtk.Text)
            and (isinstance(w, kinds) or (isinstance(w, Gtk.ListBoxRow) and w.get_activatable())
                 or type(w).__module__.startswith("openexpress"))]


def _reached(control, went) -> bool:
    return any(w is not None and (w is control or w.is_ancestor(control) or control.is_ancestor(w))
               for w in went)


def _assert_tab_goes_round(win, x_input, root) -> None:
    """Tab from the first control of `root` round the whole window back to it, every control of
    `root` on the way; Shift+Tab from there round again back to it; the focus nowhere kept."""
    x_input.move(*on_screen(win, win.get_width() / 2, 12))
    controls = _controls(root)
    assert controls
    controls[0].grab_focus()
    iterate(0.1)
    start = win.get_focus()
    for held in ((), ("Shift",)):
        went = [start]
        for _press in range(4 * len(controls) + 40):
            x_input.key("Tab", *held, wait=0.03)
            went.append(win.get_focus())
            assert not (went[-1] is went[-2] is went[-3] if len(went) > 2 else False), (
                f"{'+'.join([*held, 'Tab'])} stays on {type(went[-1]).__name__}")
            if went[-1] is start:
                break
        else:
            pytest.fail(f"{'+'.join([*held, 'Tab'])} does not come back round")
        if not held:
            missed = [type(c).__name__ for c in controls if not _reached(c, went)]
            assert missed == [], f"Tab never reaches {missed}"


PAGES = ["device", "updates-beta", "maps", "apps", "music", "activities", "courses", "status"]


@pytest.mark.parametrize("width", WIDTHS)
@pytest.mark.parametrize("page", PAGES)
def test_tab_goes_round_each_page_of_the_device_view(narrow_window, x_input, page, width):
    win = _device_page(narrow_window, page, width)
    _assert_tab_goes_round(win, x_input, win.pages.get_visible_child())


@pytest.mark.parametrize("width", WIDTHS)
def test_tab_goes_round_the_start_page(narrow_window, x_input, width):
    from test_narrow_window import _tiles

    win = narrow_window("en", width=width)
    win.start.show(_tiles(), False)
    iterate(0.3)
    _assert_tab_goes_round(win, x_input, win.start.page)


@pytest.mark.parametrize("width", WIDTHS)
def test_tab_goes_round_the_page_of_a_remembered_device(narrow_window, x_input, width):
    from fakes import fill_remembered
    from test_narrow_window import UNIT

    from openexpress import known_devices

    known = known_devices.remember(UNIT, "Edge 1050", "006-B4440-00", "33.13", "mtp", now=1.0)
    win = narrow_window("en", width=width)
    fill_remembered(win, known)
    win.navigation.set_animate_transitions(False)
    win.navigation.push(win.remembered.page)
    iterate(0.3)
    _assert_tab_goes_round(win, x_input, win.remembered.page)


@pytest.mark.journal_answer
@pytest.mark.parametrize("width", WIDTHS)
def test_tab_goes_round_a_year_of_the_activity_journal(narrow_window, x_input, clock, width):
    from datetime import datetime

    from test_narrow_window import _year_page

    from openexpress.settings import Settings

    clock.current = datetime(2026, 10, 21, 12, 0)
    s = Settings.load()
    s.activity_journal = True
    s.save()
    win = narrow_window("en", width=width)
    _year_page(win, "whole")
    _settled(win)
    _assert_tab_goes_round(win, x_input, win.pages.get_visible_child())


@pytest.mark.parametrize("width", WIDTHS)
def test_tab_goes_round_the_page_of_a_run(narrow_window, x_input, monkeypatch, width):
    from test_narrow_window import _run_from_its_row

    page, _shown = _run_from_its_row(narrow_window, monkeypatch, "en", 1, width)
    iterate(0.3)
    _assert_tab_goes_round(page.get_root(), x_input, page)


@pytest.mark.parametrize("width", WIDTHS)
def test_tab_goes_round_the_page_of_a_hike_through_its_zones(narrow_window, x_input, monkeypatch,
                                                             width):
    from fakes import RunNow
    from test_narrow_window import _run_through_four_zones

    from openexpress.gui import activities_page, activity_map, activity_page

    win = narrow_window("en", width=width)
    _fill(win, "activities")
    win.navigation.set_animate_transitions(False)
    win.navigation.push(win.device_view)
    win.select_section("activities")
    activity_map.set_tiles(False)
    read, data = _run_through_four_zones()
    monkeypatch.setattr(activity_page, "_data", lambda found, activity: data)
    win.run_task = RunNow()
    activities_page.activity_row(win, read).activate()
    iterate(0.4)
    _assert_tab_goes_round(win, x_input, win.navigation.get_visible_page())


@pytest.mark.parametrize("width", WIDTHS)
def test_tab_goes_round_the_page_of_an_activity_from_the_journal(narrow_window, x_input, width):
    win, page = _journal_page(narrow_window, width)
    _assert_tab_goes_round(win, x_input, page)


@pytest.mark.parametrize("width", WIDTHS)
def test_tab_goes_round_the_preferences(narrow_window, x_input, monkeypatch, width):
    """Each page of the preferences that has a title (not libadwaita's own page of a search)."""
    from gi.repository import Adw

    from openexpress import cache

    monkeypatch.setattr(cache, "usage", lambda only=None: cache.CacheUsage(
        cache.paths.cache_dir(), {"maps": 6_000_000_000, "updates": 90_000_000, "pictures": 300_000,
                                  "temp": 0}, {"maps": 128, "updates": 2, "pictures": 7, "temp": 0}))
    win = narrow_window("en", width=width)
    win.show_preferences()
    deadline = time.monotonic() + 5
    while win._storage.usage is None and time.monotonic() < deadline:
        iterate(0.01)
    iterate(0.3)
    dialog = win._preferences
    pages = [w for w in descendants(dialog) if isinstance(w, Adw.PreferencesPage) and w.get_title()]
    assert pages
    for page in pages:
        dialog.set_visible_page(page)
        iterate(0.3)
        _assert_tab_goes_round(win, x_input, page)
    dialog.force_close()


# --- the button of the row Satellite Data -----------------------------------------------------------

@pytest.mark.parametrize("width", WIDTHS)
def test_tab_reaches_the_button_of_the_satellite_data_and_enter_presses_it(
        narrow_window, x_input, monkeypatch, width):
    """From the row: its button is a stop of its own, and Enter there starts the update alone."""
    from openexpress import satellite, service
    from openexpress.gui.device_page import show_satellite

    asked = []
    monkeypatch.setattr(service, "update_satellite", lambda s: (
        asked.append(s), satellite.Result("current"))[1])
    win = _device_page(narrow_window, "device", width)
    win.session.satellite = satellite.State(on=True, kind=satellite.RXNETWORKS,
                                            files={"GPES.bin": {"time": 0}})
    show_satellite(win)
    x_input.move(*on_screen(win, width / 2, 12))
    iterate(0.2)
    went = _presses(win, x_input, win.satellite_row, times=2)
    assert win.satellite_update_button in went
    win.satellite_update_button.grab_focus()
    x_input.key("Return", wait=0.1)
    assert turn_until(lambda: asked and not win.busy, 10)
    assert asked == [win.session]
