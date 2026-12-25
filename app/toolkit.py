"""Adaptador do GTK e do WebKit: carrega as versões certas e guarda as manhas dos dois."""

import gc
from types import SimpleNamespace


def load():
    """Os módulos do GTK, com versão travada. Só é chamado por quem abre janela ou desenha página."""
    import gi

    for name, version in (("Gdk", "3.0"), ("Gtk", "3.0"), ("WebKit2", "4.1")):
        gi.require_version(name, version)
    from gi.repository import Gdk, Gio, GLib, Gtk, WebKit2

    collect_on_main_loop(GLib)
    return SimpleNamespace(Gdk=Gdk, Gio=Gio, GLib=GLib, Gtk=Gtk, WebKit2=WebKit2)


def collect_on_main_loop(glib):
    """Coleta de lixo só na thread principal.

    O Python coleta em qualquer thread, inclusive nas do servidor. Se ali cair um objeto do WebKit,
    que só pode morrer na principal, o processo inteiro aborta."""
    gc.disable()
    glib.timeout_add_seconds(20, lambda: (gc.collect(), True)[1])


def unlock_frame_rate(kit, settings):
    """O WebKit segura a página perto de 60 quadros; assim ela acompanha o monitor."""
    features = kit.WebKit2.Settings.get_all_features()
    for feature in map(features.get, range(features.get_length())):
        if feature.get_identifier() == "PreferPageRenderingUpdatesNear60FPS":
            settings.set_feature_enabled(feature, False)
