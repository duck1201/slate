"""Monta a janela e traduz entre o GTK e a interface em HTML."""

import json
import re
from pathlib import Path

from .. import toolkit
from ..covers import Covers
from ..desktop import free_name
from ..exporting import draw_cover, export_file
from ..server import Server
from .camera import Camera
from .dragging import BarDrag
from .notifier import SystemNotifier
from .state import load_window_state, save_window_state

# Roda num mundo JavaScript à parte e só no quadro principal: a página publicada não alcança a janela.
BRIDGE = """
document.documentElement.dataset.janela = %s;
document.addEventListener('janela', () =>
  webkit.messageHandlers.janela.postMessage(document.documentElement.dataset.recado));
"""

CSS = b"""
window, .slate-topo { background: #0d0d0d; }
decoration, .slate-topo { border-radius: 0; }
.slate-topo { min-height: 0; padding: 0; margin: 0; border: 0; box-shadow: none; }
"""

# (com Ctrl?, tecla): atalho da interface. Passa por aqui para valer mesmo com o foco dentro da página.
SHORTCUTS = {
    (True, "k"): "buscar",
    (True, "b"): "lista",
    (True, "r"): "recarregar",
    (True, "e"): "pedir",
    (False, "F5"): "recarregar",
    (True, "Page_Down"): "proxima",
    (True, "Page_Up"): "anterior",
    (False, "F1"): "ajuda",
}


class SlateWindow:
    def __init__(self, kit, application, store):
        self.kit, self.store, self.state = kit, store, load_window_state(store)
        self.full = False
        self.reopen = None  # página em que a janela deve voltar, já com o programa novo
        self.server = Server(store, export=export_file, covers=Covers(store, draw_cover).start()).start()
        self.view = self._build_view()
        self.window = self._build_window(application)
        self.bar = BarDrag(kit, self.window, self.view, pressed=lambda: self.call("closeMenu"))
        self.camera = Camera(kit, self.view, store.root / ".fotos")
        self.camera.forget_old()
        self.notifier = SystemNotifier(kit, self._bring)
        self.messages = {
            "foto": lambda data: self.camera.shoot(data["area"], lambda name: self.call("photo", name)),
            "aviso": self._notify,
            "reabrir": self._reopen,
            "barra": lambda data: setattr(self.bar, "on_bar", data["dentro"]),
            "lista": lambda data: self.state.update(lista=data["aberta"]),
            "minimizar": lambda _: self.window.iconify(),
            "maximizar": lambda _: self.bar.toggle_maximized(),
            "fechar": lambda _: self.window.close(),
            "cheia": lambda _: self.toggle_full(),
        }

    # interface em HTML

    def load(self, page_id):
        self.view.load_uri(self.server.url + (f"#{page_id}" if page_id else ""))

    def call(self, function, *values):
        """Chama uma função que a interface oferece à janela (web/js/porta.js)."""
        code = f"{function}({', '.join(json.dumps(value) for value in values)})"
        self.view.evaluate_javascript(code, -1, None, None, None, None)

    def _message(self, _, result):
        data = json.loads(result.get_js_value().to_string())
        self.messages[data["tipo"]](data)

    def _notify(self, data):
        if not self.window.is_active():  # com a janela na frente, a interface já avisa
            self.notifier.show(str(data["id"]), str(data["titulo"]), str(data["texto"]))

    def _bring(self, page_id):
        self.call("visit", page_id)
        self.window.present_with_time(self.kit.GLib.get_monotonic_time() // 1000)

    def _reopen(self, data):
        self.reopen = data["id"]
        self.window.close()

    # montagem

    def _build_view(self):
        Gdk, Gtk, WebKit2 = self.kit.Gdk, self.kit.Gtk, self.kit.WebKit2
        layout = re.split(r"[:,]", Gtk.Settings.get_default().get_property("gtk-decoration-layout") or "close")
        about = {
            "controles": [name for name in ("minimize", "maximize", "close") if name in layout],
            "lista": self.state["lista"],
        }
        manager = WebKit2.UserContentManager()
        manager.add_script(
            WebKit2.UserScript.new_for_world(
                BRIDGE % json.dumps(json.dumps(about)),
                WebKit2.UserContentInjectedFrames.TOP_FRAME,
                WebKit2.UserScriptInjectionTime.START,
                "slate",
                None,
                None,
            )
        )
        manager.connect("script-message-received::janela", self._message)
        manager.register_script_message_handler_in_world("janela", "slate")
        context = WebKit2.WebContext.new_ephemeral()
        context.connect("download-started", self._download)
        view = WebKit2.WebView(web_context=context, user_content_manager=manager)
        view.set_background_color(Gdk.RGBA(13 / 255, 13 / 255, 13 / 255, 1))
        view.get_settings().set_enable_developer_extras(True)
        toolkit.unlock_frame_rate(self.kit, view.get_settings())
        view.connect("decide-policy", self._policy)
        return view

    def _build_window(self, application):
        Gdk, Gtk = self.kit.Gdk, self.kit.Gtk
        Gtk.Settings.get_default().set_property("gtk-application-prefer-dark-theme", True)
        style = Gtk.CssProvider()
        style.load_from_data(CSS)
        Gtk.StyleContext.add_provider_for_screen(Gdk.Screen.get_default(), style, Gtk.STYLE_PROVIDER_PRIORITY_USER + 1)
        window = Gtk.ApplicationWindow(application=application, title="Slate")
        # Barra vazia: o GTK mantém sombra e bordas de redimensionar, e a barra visível é a do HTML.
        top = Gtk.Box()
        top.get_style_context().add_class("slate-topo")
        window.set_titlebar(top)
        window.set_default_size(self.state["largura"], self.state["altura"])
        if self.state["maximizada"]:
            window.maximize()
        window.connect("key-press-event", self._key)
        window.connect("window-state-event", self._window_state)
        window.connect("size-allocate", self._size)
        window.connect("delete-event", lambda *_: save_window_state(self.store, self.state))
        self.view.connect("notify::title", lambda view, _: window.set_title(view.get_title() or "Slate"))
        window.add(self.view)
        window.show_all()
        self.view.grab_focus()
        return window

    # teclado e tamanho

    def toggle_full(self):
        (self.window.unfullscreen if self.full else self.window.fullscreen)()

    def _key(self, _, event):
        Gdk = self.kit.Gdk
        held = event.state & self.kit.Gtk.accelerator_get_default_mod_mask()
        if held not in (0, Gdk.ModifierType.CONTROL_MASK):
            return False
        ctrl, key = held != 0, Gdk.keyval_name(Gdk.keyval_to_lower(event.keyval))
        if (ctrl, key) in SHORTCUTS:
            self.call("shortcut", SHORTCUTS[ctrl, key])
        elif not ctrl and (key == "F11" or (key == "Escape" and self.full)):
            self.toggle_full()
        elif ctrl and key == "w":
            self.window.close()
        else:
            return False
        return True

    def _window_state(self, _, event):
        states = self.kit.Gdk.WindowState
        self.state["maximizada"] = bool(event.new_window_state & states.MAXIMIZED)
        full = bool(event.new_window_state & states.FULLSCREEN)
        if full != self.full:
            self.full = full
            self.call("setOnly", full)

    def _size(self, window, _):
        if not self.full and not window.is_maximized():
            self.state["largura"], self.state["altura"] = window.get_size()

    # links e downloads

    def _policy(self, _, decision, kind):
        kinds = self.kit.WebKit2.PolicyDecisionType
        if kind not in (kinds.NEW_WINDOW_ACTION, kinds.NAVIGATION_ACTION):
            return False
        action = decision.get_navigation_action()
        uri = action.get_request().get_uri()
        local = uri.startswith((self.server.url, "about:", "blob:", "data:"))
        if local and kind == kinds.NAVIGATION_ACTION:
            return False
        # Link para fora é o único caso que vai ao navegador, e só com clique da pessoa.
        if not local and action.is_user_gesture() and uri.startswith(("http:", "https:", "mailto:")):
            self.kit.Gio.AppInfo.launch_default_for_uri(uri, None)
        decision.ignore()
        return True

    def _download(self, _, download):
        GLib = self.kit.GLib

        def choose(item, suggested):
            folder = GLib.get_user_special_dir(GLib.UserDirectory.DIRECTORY_DOWNLOAD) or Path.home()
            item.set_destination(free_name(Path(folder) / (Path(suggested).name or "download")).as_uri())
            return True

        download.connect("decide-destination", choose)
