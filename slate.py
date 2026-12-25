#!/usr/bin/python3
"""Slate: publica páginas HTML locais, com versões, e mostra numa janela própria.

Este arquivo é só a porta de entrada, para o terminal e para os testes. O programa está em app/."""

import sys

from app.cli import main
from app.errors import Conflict, NotEditable, NotFound, SlateError
from app.notes import MAX_MEMORY
from app.pages import project_name
from app.server import Server
from app.store import Store
from app.window import WINDOW_DEFAULTS, load_window_state, run_window, save_window_state

__all__ = [
    "MAX_MEMORY",
    "WINDOW_DEFAULTS",
    "Conflict",
    "NotEditable",
    "NotFound",
    "Server",
    "SlateError",
    "Store",
    "load_window_state",
    "main",
    "project_name",
    "run_window",
    "save_window_state",
]

if __name__ == "__main__":
    sys.exit(main())
