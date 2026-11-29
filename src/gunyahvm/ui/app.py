# SPDX-License-Identifier: GPL-2.0-only
# Copyright (C) 2026 yzddMr6
# Adapted from iceland-vms (mzakamin-hub) d628b9b25d08e074b34a2f1a6113ab23767b78d7.
"""GTK frontend; VM management, state and settings all go through the core API."""

import os
from pathlib import Path

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gio, GLib, Gtk

from .. import __version__, capabilities, core, updates, windows_agent
from ..monitor import StateMonitor
from . import text, util
from .console import ConsoleDialog
from .hostinfo import SystemCheck
from .i18n import _, ngettext
from .settings import Preferences, VmSettings
from .vmpage import VmPage
from .wizard import CreateDialog
from .snapshots import SnapshotDialog, clone_dialog
from .clipboard import ClipboardDialog

from . import APP_ID

# Actions that keep a VM busy until the backend call returns.
BUSY_ACTIONS = ("start", "stop", "restart", "force", "delete")


def failure_heading(action, name):
    return {
        "start": _("Couldn't Start “{name}”"),
        "stop": _("Couldn't Shut Down “{name}”"),
        "restart": _("Couldn't Restart “{name}”"),
        "force": _("Couldn't Force Off “{name}”"),
        "delete": _("Couldn't Delete “{name}”"),
        "view": _("Couldn't Open the Display"),
        "rdp": _("Couldn't Open Remote Desktop"),
    }[action].format(name=name)


def main_menu():
    menu = Gio.Menu()
    section = Gio.Menu()
    section.append(_("System Check"), "win.system-check")
    menu.append_section(None, section)
    section = Gio.Menu()
    section.append(_("_Preferences"), "win.preferences")
    section.append(_("_About GunyahVM"), "win.about")
    menu.append_section(None, section)
    return Gtk.MenuButton(
        icon_name="open-menu-symbolic", menu_model=menu, primary=True,
        tooltip_text=_("Main Menu"),
    )


SIDEBAR_WIDTH = (260, 320)


def new_button():
    return Gtk.Button(
        icon_name="list-add-symbolic", action_name="win.new-vm",
        tooltip_text=_("New Virtual Machine"),
    )


class MainWindow(Adw.ApplicationWindow):
    shown_probe = 0  # util.probe_order() of the probe whose snapshot self.snapshot is

    def __init__(self, app):
        super().__init__(
            application=app, title="GunyahVM", default_width=1200, default_height=820
        )
        self.set_size_request(360, 520)
        self.store = app.store
        self.snapshot = capabilities.Snapshot()
        self.probed = False  # self.snapshot is a placeholder until the first probe returns
        self.host_ready = True
        self.values = {}
        self.pending = {}
        self.order = []
        self.items = {}
        self.selected = None
        self.busy = {}
        self.syncing = False
        self.console = None
        self.settings = None
        self.update_release = None
        self.update_pending = False
        self.update_dismissed = False
        self.displays = {}
        self.display_hold = False
        self.setup_actions()

        self.host_banners, self.update_banners = [], []
        self.main = Gtk.Stack(transition_type=Gtk.StackTransitionType.CROSSFADE)
        self.main.add_named(self.build_empty(), "empty")
        self.main.add_named(self.build_split(), "split")
        self.toasts = Adw.ToastOverlay(child=self.main)
        self.set_content(self.toasts)

        breakpoint = Adw.Breakpoint.new(Adw.BreakpointCondition.parse("max-width: 640sp"))
        breakpoint.add_setter(self.split, "collapsed", True)
        breakpoint.connect("apply", lambda *_: self.sidebar.set_mode(Adw.SidebarMode.PAGE))
        breakpoint.connect("unapply", lambda *_: self.sidebar.set_mode(Adw.SidebarMode.SIDEBAR))
        self.add_breakpoint(breakpoint)

        self.monitor = StateMonitor(
            lambda states, _n: GLib.idle_add(self.on_states, states), collect=self.collect
        )
        self.monitor.start()
        self.connect("close-request", self.closed)
        self.full = self.view_queued = False
        for source, change in ((self, "fullscreened"), (self.content, "visible-child"), (self.split, "collapsed")):
            source.connect("notify::" + change, self.queue_display_view)
        pointer = Gtk.EventControllerMotion(propagation_phase=Gtk.PropagationPhase.CAPTURE)
        pointer.connect("motion", self.on_pointer)
        self.add_controller(pointer)
        self.sync_display_view()
        self.refresh_host()

    # Layout ---------------------------------------------------------------

    def banners(self, host_problems):
        """Update notice, plus the host notice where no VM page explains it."""
        update = Adw.Banner(button_label=_("_View"))
        update.connect("button-clicked", self.open_release)
        self.update_banners.append(update)
        if not host_problems:
            return (update,)
        host = Adw.Banner(
            title=_("This device can't run virtual machines yet"),
            button_label=_("_Details"),
        )
        host.set_action_name("win.system-check")
        self.host_banners.append(host)
        return host, update

    def build_empty(self):
        view = Adw.ToolbarView()
        header = Adw.HeaderBar()
        header.pack_start(new_button())
        header.pack_end(main_menu())
        view.add_top_bar(header)
        for banner in self.banners(host_problems=True):
            view.add_top_bar(banner)
        create = util.button(
            label=_("_Create Virtual Machine"), css=("pill", "suggested-action"),
        )
        create.set_action_name("win.new-vm")
        create.set_halign(Gtk.Align.CENTER)
        self.empty = Adw.StatusPage(
            icon_name=APP_ID, title=_("No Virtual Machines"), child=create
        )
        view.set_content(self.empty)
        return view

    def build_split(self):
        self.sidebar = Adw.Sidebar()
        self.section = Adw.SidebarSection()
        self.sidebar.append(self.section)
        self.sidebar.connect("notify::selected", self.on_sidebar_selected)
        self.sidebar.connect("activated", self.on_sidebar_activated)
        side = Adw.ToolbarView()
        header = Adw.HeaderBar()
        header.pack_start(new_button())
        header.pack_end(main_menu())
        # Several VMs can run at once; the header says how many do.
        self.sidebar_title = Adw.WindowTitle(title="GunyahVM")
        header.set_title_widget(self.sidebar_title)
        side.add_top_bar(header)
        side.set_content(self.sidebar)

        self.page = VmPage(self)
        self.creating = Adw.StatusPage()
        self.creating.set_paintable(Adw.SpinnerPaintable(widget=self.creating))
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=18, halign=Gtk.Align.CENTER)
        self.creating_progress = Gtk.ProgressBar(show_text=True)
        self.creating_progress.set_size_request(360, -1)
        self.creating_pause = util.button(label=_("_Pause"), css=("pill",))
        self.creating_pause.set_halign(Gtk.Align.CENTER)
        self.creating_pause.connect("clicked", lambda *_: self.pause_creation(self.selected))
        box.append(self.creating_progress)
        box.append(self.creating_pause)
        self.creating.set_child(box)
        self.paused = Adw.StatusPage(icon_name="media-playback-pause-symbolic")
        self.failed = Adw.StatusPage(icon_name="dialog-error-symbolic")
        self.failed_key = None
        self.nothing = Adw.StatusPage(
            icon_name="computer-symbolic", title=_("No Virtual Machine Selected")
        )
        self.content = Gtk.Stack(transition_type=Gtk.StackTransitionType.CROSSFADE)
        for name, child in (
            ("vm", self.page), ("creating", self.creating),
            ("failed", self.failed), ("paused", self.paused), ("nothing", self.nothing),
        ):
            self.content.add_named(child, name)
        view = Adw.ToolbarView()
        self.content_header = Adw.HeaderBar(show_title=False)
        self.vm_menu = Gtk.MenuButton(
            icon_name="view-more-symbolic", menu_model=self.page.menu(),
            tooltip_text=_("More"),
        )
        self.settings_button = Gtk.Button(
            icon_name="emblem-system-symbolic", action_name="win.settings",
            tooltip_text=_("Settings"),
        )
        self.content_header.pack_end(self.vm_menu)
        self.content_header.pack_end(self.settings_button)
        back = Gtk.Button(icon_name="go-previous-symbolic", tooltip_text=_("Overview"))
        back.connect("clicked", lambda *_: self.content.set_visible_child_name("vm"))
        self.content_header.pack_start(back)
        self.fullscreen_button = Gtk.Button()
        self.fullscreen_button.connect(
            "clicked", lambda *_: self.unfullscreen() if self.is_fullscreen() else self.fullscreen())
        self.content_header.pack_end(self.fullscreen_button)
        self.content_bars = (self.content_header, *self.banners(host_problems=False))
        for bar in self.content_bars:
            view.add_top_bar(bar)
        view.set_content(self.content)
        self.content_view = view

        self.content_page = Adw.NavigationPage(title="GunyahVM", child=view, tag="content")
        self.split = Adw.NavigationSplitView(
            sidebar=Adw.NavigationPage(title="GunyahVM", child=side, tag="sidebar"),
            content=self.content_page,
            min_sidebar_width=SIDEBAR_WIDTH[0], max_sidebar_width=SIDEBAR_WIDTH[1],
        )
        self.split.connect("notify::show-content", self.on_show_content)
        return self.split

    def queue_display_view(self, *_args):
        """Look once the changes of this turn of the main loop are in: a start shows the VM page for a moment."""
        if not self.view_queued:
            self.view_queued = True
            GLib.idle_add(self.sync_display_view, priority=GLib.PRIORITY_DEFAULT)

    def sync_display_view(self):
        """An open display has the window to itself; in full screen it has the screen."""
        self.view_queued = False
        shown = (self.content.get_visible_child_name() or "").startswith("display-")
        if self.is_fullscreen() and not shown:
            self.unfullscreen()  # the VM shut down, or the user went back: bring the header bar back
        full = self.is_fullscreen() and shown
        if full and not self.full:
            self.toasts.add_toast(Adw.Toast(timeout=3, title=_(
                "To leave full screen, move the pointer to the top edge of the screen or swipe down from it")))
        self.full = full
        self.fullscreen_button.set_visible(shown)
        self.fullscreen_button.set_icon_name("view-restore-symbolic" if full else "view-fullscreen-symbolic")
        self.fullscreen_button.set_tooltip_text(_("Leave Full Screen") if full else _("Full Screen"))
        # In full screen the header bar lies over the display, so a guest that follows its window keeps
        # its resolution while the bar is shown. The bars come and go at once: one sliding back into
        # place when full screen ends would resize such a guest on every frame.
        self.content_view.set_extend_content_to_top_edge(full)
        self.content_view.set_top_bar_style(Adw.ToolbarStyle.RAISED if full else Adw.ToolbarStyle.FLAT)
        for bar in self.content_bars:
            bar.set_visible(not full)
        # The sidebar gives up its width. Collapsing the split view instead would move the display
        # to another parent and rebuild it; a view that is already collapsed shows one page anyway.
        alone = shown and not self.split.get_collapsed()
        self.split.get_sidebar().set_visible(not alone)
        self.split.set_min_sidebar_width(0 if alone else SIDEBAR_WIDTH[0])
        self.split.set_max_sidebar_width(0 if alone else SIDEBAR_WIDTH[1])

    def on_pointer(self, _controller, _x, y):
        """In full screen, show the header bar while the pointer is at the top edge or on the bar."""
        if self.full and not self.vm_menu.get_active():  # the open menu reaches below the bar
            self.content_header.set_visible(y < max(1, self.content_view.get_top_bar_height()))

    def setup_actions(self):
        for name, callback in (
            ("new-vm", self.new_vm),
            ("system-check", lambda: SystemCheck(self).present(self)),
            ("preferences", lambda: Preferences(self).present(self)),
            ("about", self.about),
            ("start", lambda: self.run(self.selected, "start")),
            ("shutdown", lambda: self.shut_down(self.selected)),
            ("restart", lambda: self.run(self.selected, "restart")),
            ("force-off", lambda: self.confirm_force_off(self.selected)),
            ("delete", lambda: self.confirm_delete(self.selected)),
            ("display", lambda: self.run(self.selected, "view")),
            ("rdp", lambda: self.run(self.selected, "rdp")),
            ("console", self.open_console),
            ("settings", self.open_settings),
            ("copy-ssh", self.copy_ssh),
            ("setup-details", lambda: self.setup_details(self.selected)),
            ("snapshots", lambda: SnapshotDialog(self).present(self)),
            ("clone", lambda: clone_dialog(self)),
            ("clipboard", lambda: ClipboardDialog(self).present(self)),
            ("gpu-driver", lambda: self.install_gpu_driver(self.selected)),
        ):
            action = Gio.SimpleAction.new(name, None)
            action.connect("activate", lambda _a, _p, cb=callback: cb())
            self.add_action(action)
        select = Gio.SimpleAction.new("select", GLib.VariantType.new("s"))
        select.connect("activate", lambda _a, value: self.select(value.get_string(), show=True))
        self.add_action(select)

    # Host and updates -----------------------------------------------------

    def refresh_host(self):
        order = util.probe_order()
        util.in_thread(capabilities.probe, lambda snapshot, error: self.host_loaded(snapshot, error, order))

    def host_snapshot(self):
        """The host snapshot to decide from now.

        Until the window's first probe returns, self.snapshot is an empty placeholder: it offers
        only the Off graphics mode, no Windows and no window following. A decision that cannot
        wait for that probe (a display the command line waits for, a settings dialog) probes now.
        """
        if not self.probed:
            order = util.probe_order()
            self.host_loaded(capabilities.probe(), None, order)
        return self.snapshot

    def host_loaded(self, snapshot, error, order=None):
        """Show a probe's result, unless a probe that started after it has been shown already.

        Probes run in threads and can return out of order: the window's own first probe can
        return after the one a display or New Virtual Machine started, with what it saw before.
        """
        if order is not None:
            if order < self.shown_probe:
                return False
            self.shown_probe = order
        if error:
            self.host_ready = False
        else:
            self.snapshot = snapshot
            self.probed = True
            # Drivers that are not loaded yet load when a VM starts or is created.
            self.host_ready = (
                snapshot.device_access or snapshot.drivers_loadable
            ) and snapshot.features()["headless"]
        for banner in self.host_banners:
            banner.set_revealed(not self.host_ready)
        self.sync()
        return False

    def new_vm(self):
        """Load drivers a creation would load anyway before the dialog offers graphics.

        Native GPU and Vulkan modes are offered only once the loaded device reports
        protected memory sharing. Before the window's first probe has returned,
        its snapshot is an empty placeholder: probe now rather than offer only "Off".
        """
        if self.probed and not self.snapshot.drivers_loadable:
            CreateDialog(self).present(self)
            return
        action = self.lookup_action("new-vm")
        action.set_enabled(False)

        def prepare():
            order, snapshot = util.probe_order(), capabilities.probe()
            if snapshot.drivers_loadable:
                from ..privilege import call

                call("load")
                order, snapshot = util.probe_order(), capabilities.probe()
            return order, snapshot

        def done(result, error):
            action.set_enabled(True)
            if error:
                util.error(self, _("Couldn't Load the Drivers"), error)
                return False
            order, snapshot = result
            self.host_loaded(snapshot, None, order)
            CreateDialog(self).present(self)
            return False

        util.in_thread(prepare, done)

    def check_updates(self):
        if self.update_pending or not updates.enabled():
            return
        self.update_pending = True
        util.in_thread(updates.check, self.update_loaded)

    def update_loaded(self, release, error):
        self.update_pending = False
        if self.monitor.stopped or not updates.enabled() or error or not release:
            return False
        self.update_release = release
        for banner in self.update_banners:
            banner.set_title(
                _("GunyahVM {version} is available").format(version=release["version"])
            )
            banner.set_revealed(not self.update_dismissed)
        return False

    def hide_update(self):
        for banner in self.update_banners:
            banner.set_revealed(False)

    def open_release(self, *_):
        if not self.update_release:
            return
        try:
            Gio.AppInfo.launch_default_for_uri(self.update_release["url"], None)
        except GLib.Error as exc:
            util.error(self, _("Couldn't Open the Release Page"), str(exc))
            return
        self.update_dismissed = True
        self.hide_update()

    # State ----------------------------------------------------------------

    def collect(self, _ids):
        values = core.list_vms(self.store)
        result = {v["config"]["name"]: v for v in values}
        dialog = self.console  # read once: the main loop may close it meanwhile
        console = dialog.name if dialog else None
        if console in result:
            try:
                result[console]["console"] = core.console_text(self.store, console)
            except (OSError, ValueError, RuntimeError):
                pass
        return result, sum(v["status"]["state"] == "running" for v in values)

    def reload(self):
        self.monitor.kick()

    def closed(self, *_):
        if self.display_hold or self.busy:
            util.give_back_shortcuts(self)
            self.set_visible(False)
            return True
        self.monitor.stop()
        for display in self.displays.values():
            self.content.remove(display)
            display.dispose_display()
        self.displays.clear()
        return False

    def on_states(self, values):
        if self.monitor.stopped:
            return False
        self.values = values
        self.paused_creations()
        active_display = any(n in self.displays and v["status"]["state"] in text.ACTIVE
                             for n, v in values.items())
        if active_display != self.display_hold:
            self.display_hold = active_display
            if active_display:
                self.get_application().hold()
            else:
                self.get_application().release()
        for name in [n for n, p in self.pending.items() if p.get("done") and n in values]:
            del self.pending[name]
        self.sync()
        self.get_application().show_requested_display()
        return False

    def names(self):
        return sorted(set(self.values) | set(self.pending))

    def update_running(self):
        count = sum(v["status"]["state"] in text.ACTIVE for v in self.values.values())
        self.sidebar_title.set_subtitle(
            ngettext("{count} running", "{count} running", count).format(count=count)
            if count else ""
        )

    def sync(self):
        names = self.names()
        self.syncing = True
        try:
            if names != self.order:
                self.section.remove_all()
                self.items = {}
                for name in names:
                    item = Adw.SidebarItem(title=name, icon_name="computer-symbolic")
                    item.kind = None
                    self.section.append(item)
                    self.items[name] = item
                self.order = names
            for name in names:
                self.update_item(name)
            if self.selected not in names:
                self.selected = None
                if names and not self.split.get_collapsed():
                    self.selected = names[0]
                elif self.split.get_collapsed():
                    self.split.set_show_content(False)
            self.sidebar.set_selected(
                names.index(self.selected) if self.selected in names
                else Gtk.INVALID_LIST_POSITION
            )
        finally:
            self.syncing = False
        if names:
            self.main.set_visible_child_name("split")
        else:
            windows = self.snapshot.features()["windows"]
            self.empty.set_description(
                _("Run Ubuntu or Windows 11 alongside this device's system.") if windows
                else _("Run Ubuntu or another Linux system alongside this device's system.")
            )
            self.main.set_visible_child_name("empty")
        self.update_running()
        self.update_page()
        self.update_actions()
        if self.console and self.console.name in self.values:
            value = self.values[self.console.name]
            self.console.set_text(value.get("console"), value["status"]["state"])
        if self.settings and self.settings.name in self.values:
            state = self.values[self.settings.name]["status"]["state"]
            self.settings.set_running(state in text.ACTIVE)

    def status_of(self, name):
        """(subtitle, kind) for the sidebar and page header."""
        if name in self.pending:
            if self.pending[name].get("error"):
                return _("Creation failed"), "error"
            if self.pending[name].get("paused"):
                return _("Creation paused"), "warning"
            progress = self.pending[name].get("progress")
            if progress:
                return _("Creating… {percent}%").format(percent=int(progress[0] * 100)), "busy"
            return _("Creating…"), "busy"
        status = self.values[name]["status"]
        if name in self.busy:
            return text.busy(self.busy[name]), "busy"
        return text.state(status)

    def update_item(self, name):
        item = self.items[name]
        subtitle, kind = self.status_of(name)
        item.set_subtitle(subtitle)
        if kind != item.kind:
            item.kind = kind
            if kind == "busy":
                item.set_suffix(Adw.Spinner())
            elif kind in ("running", "warning", "error"):
                dot = Gtk.Box(valign=Gtk.Align.CENTER)
                dot.add_css_class("status-dot")
                dot.add_css_class(kind)
                item.set_suffix(dot)
            else:
                item.set_suffix(None)

    def context(self, name):
        return {"host_ready": self.host_ready, "busy": self.busy.get(name)}

    def update_page(self):
        name = self.selected
        self.content_page.set_title(name or "GunyahVM")
        vm = name in self.values and name not in self.pending
        controls = vm and self.values[name]["status"]["state"] != "requires-update"
        self.settings_button.set_visible(controls)
        self.vm_menu.set_visible(controls)
        if name in self.pending:
            pending = self.pending[name]
            if pending.get("error"):
                self.show_failed(name, pending["error"])
            elif pending.get("paused"):
                self.show_paused(name)
            else:
                progress = pending.get("progress")
                downloading = pending["kind"] == "macos-download"
                self.creating_progress.set_visible(downloading)
                self.creating_pause.set_visible(downloading and not pending.get("pausing"))
                if downloading:
                    fraction, detail = progress or (0.0, _("Starting"))
                    self.creating_progress.set_fraction(fraction)
                    self.creating_progress.set_text(detail or "{:.0f}%".format(fraction * 100))
                self.creating.set_title(_("Creating “{name}”…").format(name=name))
                self.creating.set_description({
                    "cloud": _("Downloading Ubuntu and preparing its disk. This can take several minutes."),
                    "linux": _("Copying the disk image. This can take a few minutes."),
                    "windows11": _("Preparing the Windows installation. This can take several minutes."),
                    "macos": _("Verifying and copying the local boot bundle. This can take several minutes."),
                    "macos-download": _("Downloading macOS from Apple and setting it up on this tablet. "
                                        "This takes a while; you can keep using the tablet."),
                }[pending["kind"]])
                self.content.set_visible_child_name("creating")
        elif vm:
            self.page.update(self.values[name], self.context(name))
            if not (self.content.get_visible_child_name() == "display-" + name
                    and (self.values[name]["status"]["state"] in text.ACTIVE or name in self.busy)):
                self.content.set_visible_child_name("vm")
        else:
            self.content.set_visible_child_name("nothing")

    def show_failed(self, name, error):
        self.content.set_visible_child_name("failed")
        if self.failed_key == (name, error):
            return  # keep the Details expander as the user left it
        self.failed_key = (name, error)
        self.failed.set_title(_("Couldn't Create “{name}”").format(name=name))
        self.failed.set_description(text.explain(util.clean(error)) or _("Something went wrong."))
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=18, halign=Gtk.Align.CENTER)
        expander = util.details(error)
        expander.set_size_request(360, -1)
        box.append(expander)
        if self.pending.get(name, {}).get("kind") == "macos-download":
            # The work directory stays: retry from the failed step, or give it up.
            buttons = Gtk.Box(spacing=12, halign=Gtk.Align.CENTER)
            retry = util.button(label=_("_Resume"), css=("pill", "suggested-action"))
            retry.connect("clicked", lambda *_: self.create_vm(name, "macos-download", None, None))
            discard = util.button(label=_("_Discard"), css=("pill", "destructive-action"))
            discard.connect("clicked", lambda *_: self.discard_creation(name))
            buttons.append(retry)
            buttons.append(discard)
            box.append(buttons)
        else:
            remove = util.button(label=_("_Remove"), css=("pill",))
            remove.set_halign(Gtk.Align.CENTER)
            remove.connect("clicked", lambda *_: self.forget_pending(name))
            box.append(remove)
        self.failed.set_child(box)

    def forget_pending(self, name):
        self.pending.pop(name, None)
        self.selected = None
        self.sync()

    def show_paused(self, name):
        self.content.set_visible_child_name("paused")
        if self.failed_key == ("paused", name):
            return
        self.failed_key = ("paused", name)
        self.paused.set_title(_("Creating “{name}” Is Paused").format(name=name))
        self.paused.set_description(_("Downloaded files are kept. Resume continues where it stopped."))
        box = Gtk.Box(spacing=12, halign=Gtk.Align.CENTER)
        resume = util.button(label=_("_Resume"), css=("pill", "suggested-action"))
        resume.connect("clicked", lambda *_: self.create_vm(name, "macos-download", None, None))
        discard = util.button(label=_("_Discard"), css=("pill", "destructive-action"))
        discard.connect("clicked", lambda *_: self.discard_creation(name))
        box.append(resume)
        box.append(discard)
        self.paused.set_child(box)

    def pause_creation(self, name):
        pending = self.pending.get(name)
        if pending and pending.get("cancel"):
            pending["cancel"].set()
            pending["pausing"] = True
            pending["progress"] = (pending.get("progress") or (0.0, ""))[0], _("Pausing…")
            self.update_page()

    def discard_creation(self, name):
        from .. import macos_create
        macos_create.discard(self.store, name)
        self.forget_pending(name)

    def paused_creations(self):
        """Unfinished macOS creations left by an earlier session appear as paused."""
        try:
            from .. import macos_create
            names = macos_create.pending(self.store)
        except (OSError, ValueError):
            return
        for name in names:
            if name not in self.pending and name not in self.values:
                self.pending[name] = {"kind": "macos-download", "paused": True}

    def update_actions(self):
        value = self.values.get(self.selected) if self.selected not in self.pending else None
        status = value["status"] if value else {}
        cfg = value["config"] if value else {}
        state = status.get("state")
        busy = self.selected in self.busy
        running = state == "running"
        active = state in text.ACTIVE
        windows = cfg.get("os") == "windows11"
        display = cfg.get("display", {})
        usable = bool(value) and state not in ("invalid", "requires-update")
        enabled = {
            "start": usable and not busy and not active and self.host_ready,
            "shutdown": running and not busy,
            "restart": running and not busy and not text.starting(cfg, status),
            "force-off": active or state == "interrupted",
            "delete": usable and not busy and not active,
            "display": running and display.get("gpu") != "none",
            "rdp": running and windows and bool(status.get("ipv4")),
            "console": usable,
            "settings": usable,
            "copy-ssh": bool(value) and cfg.get("os") == "linux" and bool(cfg.get("ssh_public_key")),
            "setup-details": bool(value) and bool(text.setup_result(status)),
            "snapshots": usable and not busy and not active,
            "clone": usable and not busy and not active and not cfg.get("install_media"),
            "clipboard": bool(value) and not busy and active,
            # Windows created before its media carried the GPU driver.
            "gpu-driver": running and windows and not busy and bool(status.get("guest_ready"))
            and not cfg.get("windows", {}).get("gpu_driver")
            and "native" in self.snapshot.modes(guest_os="windows11"),
        }
        for name, on in enabled.items():
            self.lookup_action(name).set_enabled(bool(on))

    # Selection ------------------------------------------------------------

    def on_sidebar_selected(self, *_):
        if self.syncing:
            return
        index = self.sidebar.get_selected()
        if 0 <= index < len(self.order):
            self.select(self.order[index])

    def on_sidebar_activated(self, _sidebar, index):
        if 0 <= index < len(self.order):
            self.select(self.order[index], show=True)

    def on_show_content(self, *_):
        if self.split.get_collapsed() and not self.split.get_show_content():
            self.selected = None
            self.syncing = True
            self.sidebar.set_selected(Gtk.INVALID_LIST_POSITION)
            self.syncing = False

    def select(self, name, show=False):
        if name not in self.names():
            return
        self.selected = name
        self.syncing = True
        self.sidebar.set_selected(self.order.index(name) if name in self.order else Gtk.INVALID_LIST_POSITION)
        self.syncing = False
        self.update_page()
        self.update_actions()
        if show:
            self.split.set_show_content(True)

    # Actions --------------------------------------------------------------

    def ensure_display(self, name, cfg):
        from .display import VmDisplay
        from ..crosvmargs import follows_window

        width, height = cfg["display"]["width"], cfg["display"]["height"]
        if name not in self.displays:
            display = VmDisplay(cfg["id"], width, height)
            self.content.add_named(display, "display-" + name)
            self.displays[name] = display
        display = self.displays[name]
        display.guest_width, display.guest_height = width, height
        display.follow = follows_window(cfg, self.host_snapshot().features()["follow_window"])
        display.queue_resize()
        return display

    def run(self, name, action):
        if name not in self.values or self.values[name]["status"]["state"] == "requires-update":
            return
        display_socket = None
        reconnect = False
        if action in ("start", "restart", "view"):
            cfg = self.values[name]["config"]
            if cfg["display"]["gpu"] != "none":
                try:
                    if action == "view" and cfg["display"]["vnc"]:
                        raise ValueError("Restart this VM to switch from VNC to the embedded display")
                    reconnect = action == "view" and name not in self.displays
                    display = self.ensure_display(name, cfg)
                    self.content.set_visible_child(display)
                    display.focus()
                    if action == "start" and cfg["display"].get("fullscreen"):
                        self.fullscreen()
                    display_socket = display.socket_path
                except Exception as exc:
                    util.error(self, _("Couldn't Open the Display"), str(exc))
                    return
                if action == "view" and not reconnect:
                    return
        if action in BUSY_ACTIONS:
            self.busy[name] = action
            self.sync()

        def work():
            vm, cfg = core.owned_vm(self.store, name, os.getuid(), inputs=False)
            if action == "start":
                return core.start_vm(self.store, name, display_socket=display_socket)
            if action in ("stop", "force"):
                return core.stop_vm(vm, cfg, force=action == "force")
            if action == "restart":
                return core.restart_vm(self.store, name, display_socket=display_socket)
            if action == "delete":
                return core.delete_vm(self.store, name)
            if action == "view":
                return core.reconnect_display(vm, cfg, display_socket)
            state = core.status(vm, cfg)
            if not state.get("ipv4"):
                raise ValueError("Guest has not reported an IP address")
            return core.subprocess.Popen(
                windows_agent.rdp_argv(state["ipv4"]), start_new_session=True
            )

        def done(_result, error):
            self.get_application().release()
            self.busy.pop(name, None)
            if action == "start" and (self.snapshot.drivers_loadable or not self.probed):
                self.refresh_host()  # the start loaded any drivers that were not loaded
            if action == "delete" and not error:
                if self.selected == name:
                    self.selected = None
                self.toasts.add_toast(
                    Adw.Toast(title=_("“{name}” was deleted").format(name=name))
                )
            self.sync()
            self.reload()
            if action == "start" and not error and name in self.displays:
                self.content.set_visible_child(self.displays[name])
            if error:
                if reconnect and name in self.displays:
                    failed = self.displays.pop(name)
                    self.content.remove(failed)
                    failed.dispose_display()
                util.error(self, failure_heading(action, name), error)
            return False

        self.get_application().hold()
        util.in_thread(work, done)

    def shut_down(self, name):
        value = self.values.get(name)
        if value and text.starting(value["config"], value["status"]):
            # The backend would refuse: only a booted guest can power itself off.
            util.alert(
                self,
                _("“{name}” Is Still Starting").format(name=name),
                _("It can shut down cleanly once its system has finished starting. The first start "
                  "installs software; with a desktop this can take 20 minutes or more. Try again later, "
                  "or force it off and lose unsaved work in the virtual machine."),
                responses=(("cancel", _("_Cancel")), ("force", _("_Force Off"))),
                destructive="force",
                callback=lambda answer: self.run(name, "force") if answer == "force" else None,
            )
            return
        self.run(name, "stop")

    def setup_details(self, name):
        value = self.values.get(name)
        problem = value and text.setup_result(value["status"])
        if not problem:
            return
        util.alert(
            self,
            _("Setup Problems in “{name}”").format(name=name),
            _("These setup steps didn't finish. The console has the full log."),
            responses=(("close", _("_Close")), ("console", _("_Console"))),
            default="close",
            callback=lambda answer: self.open_console() if answer == "console" else None,
            extra=util.text_block("\n\n".join(problem[1]) or _("No details were reported.")),
        )

    def confirm_force_off(self, name):
        util.alert(
            self,
            _("Force Off “{name}”?").format(name=name),
            _("This is like pulling the power plug. Unsaved work in the virtual machine will be lost."),
            responses=(("cancel", _("_Cancel")), ("force", _("_Force Off"))),
            destructive="force",
            callback=lambda answer: self.run(name, "force") if answer == "force" else None,
        )

    def confirm_delete(self, name):
        cfg = self.values[name]["config"]
        util.alert(
            self,
            _("Delete “{name}”?").format(name=name),
            _("The virtual machine and its {size} disk will be permanently deleted.").format(
                size=text.disk(cfg["disk_gib"])
            ),
            responses=(("cancel", _("_Cancel")), ("delete", _("_Delete"))),
            destructive="delete",
            callback=lambda answer: self.run(name, "delete") if answer == "delete" else None,
        )

    def open_console(self):
        if self.selected not in self.values:
            return
        if self.console:
            self.console.close()
        self.console = ConsoleDialog(self.selected)
        self.console.connect("closed", self.console_closed)
        self.console.present(self)
        self.reload()

    def console_closed(self, dialog):
        if self.console is dialog:
            self.console = None

    def open_settings(self):
        if self.selected not in self.values:
            return
        value = self.values[self.selected]
        self.host_snapshot()  # the dialog offers what window.snapshot has while it is open
        self.settings = VmSettings(self, value)
        self.settings.connect("closed", self.settings_closed)
        self.settings.set_running(value["status"]["state"] in text.ACTIVE)
        self.settings.present(self)

    def settings_closed(self, dialog):
        if self.settings is dialog:
            self.settings = None

    def install_gpu_driver(self, name):
        if name not in self.values:
            return
        self.busy[name] = "gpu-driver"
        self.sync()

        def done(_result, error):
            self.get_application().release()
            self.busy.pop(name, None)
            self.sync()
            self.reload()
            if error:
                util.error(self, _("Couldn't Install the GPU Driver"), error)
                return False
            toast = Adw.Toast(
                title=_("GPU driver installed. Restart “{name}” to use GPU acceleration.").format(name=name),
                button_label=_("_Restart"), action_name="win.restart", timeout=0,
            )
            self.toasts.add_toast(toast)
            return False

        self.get_application().hold()
        util.in_thread(lambda: core.install_windows_gpu_driver(self.store, name), done)

    def copy_ssh(self):
        if self.selected not in self.values:
            return
        command = "gunyahvm ssh " + self.selected
        util.copy(self, command)
        self.toasts.add_toast(Adw.Toast(title=_("Copied “{command}”").format(command=command)))

    def create_vm(self, name, kind, request, password):
        """Run creation in the background; the sidebar shows it until the VM exists."""
        import threading
        cancel = threading.Event()
        self.pending[name] = {"kind": kind, "cancel": cancel}
        self.failed_key = None
        self.selected = name
        self.sync()
        self.split.set_show_content(True)
        app = self.get_application()
        app.hold()

        def report(phase, fraction, detail=""):
            def apply():
                if name in self.pending and not self.pending[name].get("pausing"):
                    self.pending[name]["progress"] = (fraction, text.creation_phase(phase, detail))
                    self.update_item(name) if name in self.items else None
                    if self.selected == name:
                        self.update_page()
                return False
            GLib.idle_add(apply)

        def work():
            if kind == "macos":
                from .. import macos
                return macos.import_bundle(self.store, name, request)
            if kind == "macos-download":
                from .. import macos_create
                saved = macos_create.saved_request(self.store, name) or {}
                options = {**saved, **(request or {})}
                if "account" not in options:
                    raise macos_create.Failed(_("This creation was discarded; create the VM again"))
                creation = macos_create.Creation(
                    self.store, name, options["account"], password,
                    options.get("disk_gib", 64), progress=report, cancel=cancel.is_set,
                    keep_downloads=options.get("keep_downloads", False))
                try:
                    return creation.run()
                except macos_create.Cancelled:
                    return "paused"
            if password is None:
                return core.create(request)
            reader, writer = os.pipe()
            try:
                with os.fdopen(writer, "wb") as stream:
                    stream.write((password + "\n").encode())
                request.password_fd = reader
                return core.create(request)
            finally:
                os.close(reader)

        def done(result, error):
            app.release()
            self.pending[name].pop("cancel", None)
            self.pending[name].pop("pausing", None)
            if result == "paused":
                self.pending[name] = {"kind": kind, "paused": True}
            elif error:
                self.pending[name]["error"] = error
            else:
                self.pending[name]["done"] = True
                self.toasts.add_toast(
                    Adw.Toast(title=_("“{name}” is ready").format(name=name))
                )
            self.sync()
            self.reload()
            return False

        util.in_thread(work, done)

    def about(self):
        about = Adw.AboutDialog(
            application_name="GunyahVM",
            application_icon=APP_ID,
            version=__version__,
            developer_name="yzddMr6",
            comments=_("Linux and Windows virtual machines on Qualcomm Gunyah."),
            website="https://github.com/yzddmr6/GunyahVM",
            issue_url="https://github.com/yzddmr6/GunyahVM/issues",
            license_type=Gtk.License.GPL_2_0_ONLY,
            copyright="© 2026 yzddMr6",
        )
        about.add_acknowledgement_section(
            _("Open Source Projects"),
            [
                "iceland-gvm (mzakamin-hub)",
                "DroidVM (Droid-VM)",
                "crosvm, minijail (ChromiumOS Authors)",
                "edk2, edk2-gunyah",
                "virtio-win (Red Hat)",
            ],
        )
        about.present(self)


class App(Adw.Application):
    def __init__(self, store, service=False):
        flags = Gio.ApplicationFlags.HANDLES_COMMAND_LINE
        if service:
            flags |= Gio.ApplicationFlags.IS_SERVICE
        super().__init__(application_id=APP_ID, flags=flags)
        self.prepared_display = None
        self.store, self.win = Path(store), None
        self.requested_display = None

    def do_command_line(self, command_line):
        import argparse

        parser = argparse.ArgumentParser(add_help=False, exit_on_error=False)
        parser.add_argument("--store", type=Path, default=self.store)
        group = parser.add_mutually_exclusive_group()
        group.add_argument("--view")
        group.add_argument("--prepare-display")
        try:
            args, extra = parser.parse_known_args(command_line.get_arguments()[1:])
            if self.win is None and self.get_flags() & Gio.ApplicationFlags.IS_SERVICE:
                self.store = args.store.resolve()
            if extra or args.store.resolve() != self.store.resolve():
                raise ValueError("The open GunyahVM application uses another VM store")
            if args.prepare_display:
                name = core.vm_name(args.prepare_display)
                vm, cfg = core.owned_vm(self.store, name, os.getuid(), inputs=False)
                previous_run = core.status(vm, cfg).get("run_dir")
                self.activate()
                self.win.ensure_display(name, cfg)
                self.prepared_display = (name, previous_run)
                self.win.reload()
                return 0
            if args.view:
                self.requested_display = core.vm_name(args.view)
        except (argparse.ArgumentError, argparse.ArgumentTypeError, OSError, RuntimeError, ValueError) as exc:
            command_line.printerr_literal(str(exc) + "\n")
            return 1
        self.activate()
        if self.requested_display:
            self.win.reload()
        return 0

    def show_requested_display(self):
        prepared, previous_run = self.prepared_display or (None, None)
        if prepared in self.win.values:
            status = self.win.values[prepared]["status"]
            if status["state"] == "running":
                self.win.select(prepared, show=True)
                self.win.content.set_visible_child(self.win.displays[prepared])
                self.win.displays[prepared].focus()
                self.prepared_display = None
            elif status["state"] == "failed" and status.get("run_dir") != previous_run:
                self.prepared_display = None
        name = self.requested_display
        if not name:
            return
        self.requested_display = None
        if name not in self.win.values:
            util.error(self.win, _("Couldn't Open the Display"), "No such VM: " + name)
            return
        self.win.select(name, show=True)
        self.win.run(name, "view")

    def do_startup(self):
        Adw.Application.do_startup(self)
        util.install_css()
        quit_action = Gio.SimpleAction.new("quit", None)
        quit_action.connect("activate", lambda *_: self.win.close() if self.win else self.quit())
        self.add_action(quit_action)
        for action, accels in (
            ("app.quit", ["<Control>q"]),
            ("win.new-vm", ["<Control>n"]),
            ("win.preferences", ["<Control>comma"]),
            ("window.close", ["<Control>w"]),
        ):
            self.set_accels_for_action(action, accels)

    def do_activate(self):
        created = self.win is None
        if created:
            self.win = MainWindow(self)
        self.win.present()
        if created:
            self.win.check_updates()


def main(store, view=None, service=False):
    Adw.init()
    if service:
        return App(store, service=True).run(["gunyahvm"])
    args = ["gunyahvm", "--store", str(Path(store).resolve())]
    if view:
        args += ["--view", view]
    return App(store).run(args)
