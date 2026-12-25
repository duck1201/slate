"""Janela única por acervo: a segunda chamada fala com a que já está aberta."""

import os
import subprocess
import sys
import zlib

from .. import toolkit
from ..assets import PROGRAM
from .window import SlateWindow

MAX_LOG = 1_000_000


def run_window(store, page_id="", quiet=False):
    """Com quiet, a janela aberta fica como está: quem publica avisa, quem está lendo decide."""
    kit = toolkit.load()
    kit.GLib.set_prgname("slate")  # é por este nome que o GNOME liga a janela ao ícone
    kit.GLib.set_application_name("Slate")
    application = kit.Gtk.Application(
        application_id=f"local.slate.a{zlib.crc32(str(store.root).encode()):08x}",
        flags=kit.Gio.ApplicationFlags.HANDLES_COMMAND_LINE,
    )
    current = None

    def called(_, command):
        nonlocal current
        target, silent = command.get_arguments()[1:3]
        if current and silent:
            return 0
        if not current:
            current = SlateWindow(kit, application, store)
            current.load(target)
        elif target:  # recarregar apagaria pedidos ainda não enviados
            current.call("visit", target)
        current.window.present()
        return 0

    application.connect("command-line", called)
    status = application.run(["slate", page_id, "quieta" if quiet else ""])
    if current:
        current.server.stop()
        if current.reopen is not None:
            os.execv(sys.executable, [sys.executable, str(PROGRAM), "janela", current.reopen])
    return status


def open_window(store, page_id="", quiet=False):
    """Abre a janela em outro processo, que continua depois que o comando termina."""
    if not (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")):
        print("sem tela gráfica: use 'slate servir'", file=sys.stderr)
        return
    log_path = store.root / ".janela.log"
    if log_path.exists() and log_path.stat().st_size > MAX_LOG:
        log_path.unlink()
    with open(log_path, "a") as log:
        subprocess.Popen(
            [sys.executable, str(PROGRAM), "janela", page_id, *(["--avisar"] if quiet else [])],
            env={**os.environ, "SLATE_DIR": str(store.root)},
            stdin=subprocess.DEVNULL,
            stdout=log,
            stderr=log,
            start_new_session=True,
        )
