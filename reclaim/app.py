"""Native window hosting the interface (reclaim/webui) in WebKitGTK.

The window has no GTK title bar: the interface draws its own, like modern
desktop apps. Python makes it behave natively: dragging the title bar moves
the window (through the compositor), double-click maximizes, right-click shows
the window menu, and edges still resize. Window buttons follow the desktop's
button layout setting.

Prefers GTK 4 + libadwaita + WebKit 6.0; falls back to GTK 3 + WebKit2 4.1.

Bridge: the page calls window.webkit.messageHandlers.reclaim.postMessage(json)
with {id, method, params}; Python runs Api.call() on a worker thread (or a
native handler on the GTK thread) and answers with window.__rpcReply(). Python
pushes events with window.__rpcEvent(name, data). Only files in webui/ load.
"""
from __future__ import annotations

import glob
import json
import os
import sys
from concurrent.futures import ThreadPoolExecutor

import gi

WEBUI = os.path.join(os.path.dirname(os.path.abspath(__file__)), "webui")
APP_ID = "io.github.reclaim.Reclaim"


def _has_typelib(name: str) -> bool:
    dirs = ["/usr/lib/*/girepository-1.0", "/usr/lib/girepository-1.0", "/usr/lib64/girepository-1.0"]
    return any(glob.glob(os.path.join(d, name)) for d in dirs)


GTK4 = _has_typelib("WebKit-6.0.typelib") and os.environ.get("RECLAIM_GTK3") != "1"
if GTK4:
    gi.require_version("Gtk", "4.0")
    gi.require_version("Gdk", "4.0")
    gi.require_version("Adw", "1")
    gi.require_version("WebKit", "6.0")
    from gi.repository import Adw, Gdk, GLib, Gtk  # noqa: E402
    from gi.repository import WebKit  # noqa: E402
else:
    gi.require_version("Gtk", "3.0")
    gi.require_version("Gdk", "3.0")
    gi.require_version("WebKit2", "4.1")
    from gi.repository import Gdk, GLib, Gtk  # noqa: E402
    from gi.repository import WebKit2 as WebKit  # noqa: E402

from .api import Api  # noqa: E402

BG = "#0c1322"


def _rgba(hex_color: str):
    c = Gdk.RGBA()
    c.parse(hex_color)
    return c


class Bridge:
    def __init__(self, webview, api: Api):
        self.webview = webview
        self.api = api
        self.pool = ThreadPoolExecutor(max_workers=4)
        self.native_handlers = {}   # name -> fn(params) -> result, run on the GTK thread
        self.async_handlers = {}    # name -> fn(rid, params), answers later via reply()
        ucm = webview.get_user_content_manager()
        ucm.connect("script-message-received::reclaim", self._on_message)
        if GTK4:
            ucm.register_script_message_handler("reclaim", None)
        else:
            ucm.register_script_message_handler("reclaim")

    def js(self, script: str) -> bool:
        self.webview.evaluate_javascript(script, -1, None, None, None, None, None)
        return False

    def emit(self, name: str, data) -> None:
        GLib.idle_add(self.js, f"window.__rpcEvent({json.dumps(name)}, {json.dumps(data)})")

    def reply(self, rid, ok: bool, payload) -> None:
        GLib.idle_add(self.js, f"window.__rpcReply({json.dumps(rid)}, {str(ok).lower()}, {json.dumps(payload)})")

    def _on_message(self, _ucm, value):
        js = value.get_js_value() if hasattr(value, "get_js_value") else value
        try:
            msg = json.loads(js.to_string())
            rid, method, params = msg["id"], msg["method"], msg.get("params") or {}
        except (ValueError, KeyError, TypeError):
            return
        if method in self.async_handlers:
            try:
                self.async_handlers[method](rid, params)
            except Exception as e:
                self.reply(rid, False, str(e))
            return
        if method in self.native_handlers:  # GTK thread
            try:
                self.reply(rid, True, self.native_handlers[method](params))
            except Exception as e:
                self.reply(rid, False, str(e))
            return

        def work():
            try:
                self.reply(rid, True, self.api.call(method, params))
            except Exception as e:
                self.reply(rid, False, f"{e}")
        self.pool.submit(work)


def _make_webview():
    wv = WebKit.WebView()
    s = wv.get_settings()
    debug = os.environ.get("RECLAIM_DEBUG") == "1"
    s.set_enable_developer_extras(debug)
    s.set_allow_file_access_from_file_urls(False)
    s.set_allow_universal_access_from_file_urls(False)
    s.set_javascript_can_open_windows_automatically(False)
    for setter, value in (("set_enable_back_forward_navigation_gestures", False),
                          ("set_enable_smooth_scrolling", True),
                          ("set_enable_spatial_navigation", False)):
        try:
            getattr(s, setter)(value)
        except Exception:
            pass
    try:
        s.set_hardware_acceleration_policy(WebKit.HardwareAccelerationPolicy.ALWAYS)
    except Exception:
        pass
    wv.set_background_color(_rgba(BG))

    def on_policy(_wv, decision, _type):
        try:
            uri = decision.get_navigation_action().get_request().get_uri()
        except Exception:
            return False
        if uri.startswith("file://" + WEBUI + "/") or uri.startswith("about:"):
            return False
        decision.ignore()
        return True
    wv.connect("decide-policy", on_policy)
    if not debug:
        wv.connect("context-menu", lambda *a: True)  # the page shows its own menus
    return wv


class Window:
    def __init__(self, app, home: str | None, sandbox: bool):
        self.webview = _make_webview()
        self.api = Api(home, sandbox)
        self.bridge = Bridge(self.webview, self.api)
        self.api.emit = self.bridge.emit
        self.drag_rect = None          # title bar area, in page pixels
        self.no_drag: list = []        # buttons/search inside it
        self._last_press = (0, 0.0, 0.0)
        self.bridge.native_handlers = {
            "set_chrome": self.set_chrome,
            "window": self.window_action, "window_info": self.window_info, "drag_regions": self.set_drag_regions,
        }
        self.bridge.async_handlers = {"pick_folder": self.pick_folder}
        title = "Reclaim" + (" (test mode)" if sandbox else "")
        if GTK4:
            self.win = Adw.ApplicationWindow(application=app, title=title, default_width=1320, default_height=880)
            self.win.set_size_request(960, 640)
            self.webview.set_hexpand(True)
            self.webview.set_vexpand(True)
            self.win.set_content(self.webview)
            click = Gtk.GestureClick(button=0)
            click.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
            click.connect("pressed", self._on_press_gtk4)
            self.webview.add_controller(click)
            self.win.connect("notify::maximized", self._on_state)
            self.win.connect("notify::fullscreened", self._on_state)
            self.win.connect("notify::is-active", self._on_state)
            Adw.StyleManager.get_default().set_color_scheme(Adw.ColorScheme.FORCE_DARK)
        else:
            self.win = Gtk.ApplicationWindow(application=app, title=title)
            self.win.set_default_size(1320, 880)
            self.win.set_size_request(960, 640)
            self.win.set_titlebar(Gtk.Box())  # client-side frame, no visible title bar
            self.win.add(self.webview)
            self.webview.connect("button-press-event", self._on_press_gtk3)
            self.win.connect("window-state-event", lambda *a: self._on_state())
            self.win.connect("notify::is-active", self._on_state)
        self.webview.load_uri("file://" + os.path.join(WEBUI, "index.html"))

    def present(self):
        self.win.present() if GTK4 else self.win.show_all()

    # ---- title bar behaviour --------------------------------------------------

    def _in_drag_region(self, x: float, y: float) -> bool:
        if not self.drag_rect:
            return False
        rx, ry, rw, rh = self.drag_rect
        if not (rx <= x <= rx + rw and ry <= y <= ry + rh):
            return False
        return not any(nx <= x <= nx + nw and ny <= y <= ny + nh for nx, ny, nw, nh in self.no_drag)

    def _is_double(self, button: int, x: float, y: float, t_ms: int) -> bool:
        settings = Gtk.Settings.get_default()
        dt = settings.props.gtk_double_click_time if settings else 400
        lb, lt, lx = self._last_press
        double = button == lb and 0 < t_ms - lt < dt
        self._last_press = (button, t_ms, x)
        return double

    def _toggle_max(self):
        if self.win.is_maximized():
            self.win.unmaximize()
        else:
            self.win.maximize()

    def _to_window(self, x: float, y: float) -> tuple[float, float]:
        try:
            r = self.webview.translate_coordinates(self.win, x, y)
            return (r[-2], r[-1]) if r and r[-1] is not None else (x, y)  # (x, y) or (ok, x, y)
        except Exception:
            return x, y

    def _on_press_gtk4(self, gesture, n_press, x, y):
        if not self._in_drag_region(x, y):
            return
        gesture.set_state(Gtk.EventSequenceState.CLAIMED)  # the page doesn't get title bar presses
        button = gesture.get_current_button()
        surface = self.win.get_surface()
        if button == 1 and n_press == 2:
            self._toggle_max()
        elif button == 1:
            # web view coords -> surface coords (the window may have a shadow margin)
            wx, wy = self._to_window(x, y)
            tx, ty = self.win.get_surface_transform() if hasattr(self.win, "get_surface_transform") else (0, 0)
            surface.begin_move(gesture.get_device(), 1, wx + tx, wy + ty, gesture.get_current_event_time())
        elif button == 3:
            event = gesture.get_last_event(gesture.get_current_sequence())
            if event is not None:
                surface.show_window_menu(event)

    def _on_press_gtk3(self, widget, event):
        if not self._in_drag_region(event.x, event.y):
            return False
        if event.button == 1:
            if event.type == Gdk.EventType._2BUTTON_PRESS:
                self._toggle_max()
            elif event.type == Gdk.EventType.BUTTON_PRESS:
                self.win.begin_move_drag(1, int(event.x_root), int(event.y_root), event.time)
        elif event.button == 3:
            self.win.get_window().show_window_menu(event)
        return True

    def _on_state(self, *args):
        self.bridge.emit("window-state", self.window_info({}))

    # ---- native handlers (GTK thread) ---------------------------------------------

    def set_drag_regions(self, params):
        def rect(r):
            return tuple(float(v) for v in r[:4])
        self.drag_rect = rect(params["drag"]) if params.get("drag") else None
        self.no_drag = [rect(r) for r in params.get("nodrag", [])][:100]
        return True

    def window_info(self, params):
        settings = Gtk.Settings.get_default()
        layout = settings.props.gtk_decoration_layout if settings else ":minimize,maximize,close"
        left, _, right = (layout or ":close").partition(":")
        clean = lambda s: [b for b in s.split(",") if b in ("minimize", "maximize", "close")]  # noqa: E731
        return {"left": clean(left), "right": clean(right), "maximized": bool(self.win.is_maximized()),
                "active": bool(self.win.is_active()), "toolkit": "gtk4" if GTK4 else "gtk3"}

    def window_action(self, params):
        action = params.get("action")
        if action == "minimize":
            self.win.minimize() if GTK4 else self.win.iconify()
        elif action == "maximize":
            self._toggle_max()
        elif action == "close":
            self.win.close()
        else:
            raise ValueError("unknown window action")
        return True

    def set_chrome(self, params):
        bg = str(params.get("bg", BG))[:32]
        if not all(ch.isalnum() or ch in "#(),. %" for ch in bg):
            raise ValueError("bad colour")
        dark = bool(params.get("dark", True))
        if GTK4:
            Adw.StyleManager.get_default().set_color_scheme(
                Adw.ColorScheme.FORCE_DARK if dark else Adw.ColorScheme.FORCE_LIGHT)
        else:
            Gtk.Settings.get_default().set_property("gtk-application-prefer-dark-theme", dark)
        self.webview.set_background_color(_rgba(bg))
        return True

    def pick_folder(self, rid, params):
        reply = self.bridge.reply
        if GTK4:
            dialog = Gtk.FileDialog(title="Choose a folder to exclude")

            def done(d, res):
                try:
                    f = d.select_folder_finish(res)
                    reply(rid, True, f.get_path() if f else None)
                except GLib.Error:
                    reply(rid, True, None)
            dialog.select_folder(self.win, None, done)
        else:
            dialog = Gtk.FileChooserNative(title="Choose a folder to exclude", transient_for=self.win,
                                           action=Gtk.FileChooserAction.SELECT_FOLDER)
            reply(rid, True, dialog.get_filename() if dialog.run() == Gtk.ResponseType.ACCEPT else None)


def main(argv=None) -> int:
    import argparse
    ap = argparse.ArgumentParser(prog="reclaim")
    ap.add_argument("--home", help="test mode: work on this folder instead of your home")
    args = ap.parse_args(argv)
    home = os.path.abspath(args.home) if args.home else None
    app_id = APP_ID + (".Test" if home else "")
    app = Adw.Application(application_id=app_id) if GTK4 else Gtk.Application(application_id=app_id)
    holder = {}

    def activate(a):
        if "w" not in holder:
            holder["w"] = Window(a, home, sandbox=home is not None)
        holder["w"].present()
    app.connect("activate", activate)
    return app.run([sys.argv[0]])
