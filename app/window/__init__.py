"""A janela do Slate."""

from .launcher import open_window, run_window
from .state import WINDOW_DEFAULTS, load_window_state, save_window_state

__all__ = ["WINDOW_DEFAULTS", "load_window_state", "open_window", "run_window", "save_window_state"]
