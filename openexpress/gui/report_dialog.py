"""The report of a device or problem ("Report a Device or Problem": a preview, "Attach the last
log", Copy, Open on GitHub) and "About openExpress". ReportDialog is a mixin of MainWindow
(gui/app.py), without __init__ of its own.

Has: no attribute of the window; a dialog keeps what it needs in its closures.
"""
from __future__ import annotations

import logging

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")

from gi.repository import Adw, GLib, Gtk  # noqa: E402 - imports must follow gi.require_version

from openexpress.gui.window_tasks import DIALOG_MARGINS, descendants  # noqa: E402
from openexpress.i18n import _  # noqa: E402
from openexpress.paths import APP_ID  # noqa: E402

log = logging.getLogger(__name__)


def report_log_note(dialog) -> None:
    """The sentence of the report dialog that the log is in the clipboard, shown; found from
    the dialog of the signal (no widget held)."""
    extra = dialog.get_extra_child()
    note = next((w for w in descendants(extra) if isinstance(w, Gtk.Label)
                 and w.get_name() == "report-log-note"), None) if extra is not None else None
    if note is not None:
        note.set_visible(True)


# The width of the report's preview: never more than the window leaves a dialog's content.
REPORT_WIDTH = 420


def report_width(window_width: int) -> int:
    return max(0, min(REPORT_WIDTH, window_width - DIALOG_MARGINS))


class ReportDialog:
    @staticmethod
    def _report_and_log(report_text: str, attach_log: bool) -> tuple[str, str | None]:
        """The report, with the end of the log when the user asked for it, and that log as
        the "Log" field of the form takes it (None without it): read once, so that both
        say the same."""
        from openexpress import report

        if not attach_log:
            return report_text, None
        block = report.log_block()
        return report.with_log(report_text, block), block

    @staticmethod
    def _report_view(report_text: str, kept: dict | None = None, width: int = REPORT_WIDTH):
        """The preview of the report with the "attach the log" switch: (widget, text buffer).
        `kept["log"]`: the log shown, as the form's "Log" field takes it (None: not attached);
        `width`: of the preview (report_width)."""
        view = Gtk.TextView(editable=False, monospace=True, wrap_mode=Gtk.WrapMode.WORD_CHAR,
                            top_margin=8, bottom_margin=8, left_margin=8, right_margin=8)
        buffer = view.get_buffer()
        buffer.set_text(report_text)
        scroller = Gtk.ScrolledWindow(child=view, min_content_height=260, min_content_width=width)
        scroller.add_css_class("card")
        attach = Gtk.CheckButton(label=_("Attach the last log"))
        attach.set_tooltip_text(_("The log is filtered, but read it before you send it."))

        # No handler here may refer to a widget of the preview: a widget that keeps itself
        # alive through its own handler outlives the dialog, and Python frees it whenever it
        # next collects reference cycles. So the switch knows only the text buffer.
        def toggled(button):
            text, log_for_form = ReportDialog._report_and_log(report_text, button.get_active())
            buffer.set_text(text)
            if kept is not None:
                kept["log"] = log_for_form

        attach.connect("toggled", toggled)
        # Shown once "Open on GitHub" put the log in the clipboard (show_report).
        note = Gtk.Label(label=_("The log is in your clipboard. Paste it into the “Log” "
                                 "field of the form or into a comment."), wrap=True, xalign=0,
                         visible=False, name="report-log-note", css_classes=["dim-label"])
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        box.append(scroller)
        box.append(attach)
        box.append(note)
        return box, buffer

    def show_report(self) -> None:
        from openexpress import report

        s = self.session
        about = _("Open on GitHub starts a new issue with this report filled in; nothing is "
                  "published until you submit it. The report contains no serial number, "
                  "Unit ID or e-mail.")
        if s is None:
            # What is on USB (a device not ready or not supported), read from /sys only; the
            # login is not known here.
            body_text = report.build_without_device()
            # TRANSLATORS: in the problem report dialog when no device is open, before "Open on
            # GitHub starts a new issue…"
            text = f"{_('No device is open: the report says what is connected over USB.')} {about}"
        else:
            # The space the window read last, as the page has it: nothing is asked of the
            # device here.
            body_text = report.build(s.device, s.storage, s.logged_in,
                                     space=s.space or (None, None),
                                     found=s.diagnostics)
            text = about
        log.info("report dialog opened (device connected: %s)", s is not None)
        d = Adw.AlertDialog(heading=_("Report a Device or Problem"), body=text)
        kept = {"log": None}  # the log shown, for the form's "Log" field (_report_view)
        box, buffer = self._report_view(body_text, kept, report_width(self.get_width()))
        d.set_extra_child(box)
        d.add_response("copy", _("Copy"))
        d.add_response("close", _("Close"))
        # TRANSLATORS: button of the problem report dialog: opens a new issue form on GitHub with
        # the report filled in
        d.add_response("open", _("Open on GitHub"))
        d.set_response_appearance("open", Adw.ResponseAppearance.SUGGESTED)
        d.set_close_response("close")
        # "Open on GitHub" with the log attached keeps the dialog to say where the log is:
        # the dialog closes only when the answer lets it. A click says "close-attempt"
        # before "response", Escape only "close-attempt": the closing waits for the answer,
        # if any, in the main loop.
        d.set_can_close(False)
        stay = {"open": False}

        def shown() -> str:
            """Exactly what the preview shows."""
            return buffer.get_text(buffer.get_start_iter(), buffer.get_end_iter(), False)

        def settle(dialog) -> bool:
            if not stay.pop("open", False):
                dialog.force_close()
            return False

        def response(dialog, r):
            if r == "copy":
                self.get_clipboard().set(shown())
                # TRANSLATORS: toast after the problem report was copied to the clipboard
                self.toast(_("Report copied"))
            elif r == "open":
                attached = self._open_report_form(
                    body_text, shown(), kept["log"],
                    s.device.description if s is not None else report.model_on_usb())
                if attached:
                    stay["open"] = True
                    report_log_note(dialog)

        d.connect("close-attempt", lambda dialog: GLib.idle_add(settle, dialog))
        d.connect("response", response)
        d.present(self)

    def _open_report_form(self, report_text: str, shown: str, log_for_form: str | None,
                          model: str | None) -> bool:
        """Open a new device report on GitHub with the report filled in; returns whether the
        log went to the clipboard. The attached log (`log_for_form`) goes there, for the
        form's "Log" field, never into the address or the report field. A report too long for
        an address goes to the clipboard whole (`shown`), with the empty form."""
        from openexpress import report

        attached = log_for_form is not None
        url = report.issue_url(report_text, model)
        if url is None:
            self.get_clipboard().set(shown)
            self.toast(_("Report copied: paste it into the form"))
            attached = False
        elif attached:
            # Not into the address (too long, and the address is sent to GitHub when the page
            # opens), nor into the report field (what is pasted into a field filled in from
            # the address is lost).
            self.get_clipboard().set(log_for_form)
        Gtk.UriLauncher.new(url or report.ISSUE_URL).launch(self, None, None, None)
        return attached

    def show_about(self) -> None:
        from openexpress import __version__

        about = Adw.AboutDialog(
            application_name="openExpress",
            application_icon=APP_ID,
            version=__version__,
            developer_name="Tomasz Bojanowski",
            website="https://openexpress.bojanowski.me",
            issue_url="https://github.com/TomaszBojanowski/openExpress/issues",
            license_type=Gtk.License.GPL_3_0,
            comments=_("Unofficial Linux app for Garmin watches and bike computers: sync with "
                       "Garmin Connect, "
                       "software updates, maps, Connect IQ apps and music.\n\n"
                       "openExpress is not affiliated with, endorsed by or supported by "
                       "Garmin Ltd. Garmin, fēnix, Garmin Connect and Garmin Express are "
                       "trademarks of Garmin Ltd. or its subsidiaries."),
        )
        # TRANSLATORS: a link in "About openExpress" to the program's code on GitHub
        about.add_link(_("Source Code"), "https://github.com/TomaszBojanowski/openExpress")
        # TRANSLATORS: a link in "About openExpress" to the page where one can support it
        about.add_link(_("Support the Project"), "https://buymeacoffee.com/sojer2005")
        # TRANSLATORS: replace with your name(s) in the translated version
        credits = _("translator-credits")
        if credits != "translator-credits":
            about.set_translator_credits(credits)
        about.present(self)
