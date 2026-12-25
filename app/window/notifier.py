"""Adaptador dos avisos do sistema (org.freedesktop.Notifications)."""

import sys
from html import escape

SERVICE = "org.freedesktop.Notifications"
PATH = "/org/freedesktop/Notifications"


class SystemNotifier:
    """Um aviso por vez: o novo toma o lugar do anterior. 'opened' recebe a página quando a pessoa clica."""

    def __init__(self, kit, opened):
        self.kit, self.opened, self.bus, self.number, self.page_id = kit, opened, None, 0, ""

    def show(self, page_id, title, text):
        Gio, GLib = self.kit.Gio, self.kit.GLib
        try:
            if not self.bus:
                self.bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
                self.bus.signal_subscribe(
                    SERVICE, SERVICE, "ActionInvoked", PATH, None, Gio.DBusSignalFlags.NONE, self._clicked
                )
            hints = {"desktop-entry": GLib.Variant("s", "slate")}
            values = ("Slate", self.number, "slate", title, escape(text), ["default", "Abrir"], hints, -1)
            self.number = self.bus.call_sync(
                SERVICE,
                PATH,
                SERVICE,
                "Notify",
                GLib.Variant("(susssasa{sv}i)", values),
                None,
                Gio.DBusCallFlags.NONE,
                1000,
                None,
            ).unpack()[0]
            self.page_id = page_id
        except GLib.Error as error:  # sem serviço de avisos, a janela segue normal
            print(f"sem aviso: {error.message}", file=sys.stderr)

    def _clicked(self, *signal):
        number, _ = signal[5].unpack()
        if number == self.number:
            self.opened(self.page_id)
