"""Tamanho e lista da última vez."""

import json

WINDOW_DEFAULTS = {"largura": 1280, "altura": 820, "maximizada": False, "lista": True}


def load_window_state(store):
    """Tamanho e lista da última vez; arquivo ausente ou estragado volta ao padrão."""
    state = dict(WINDOW_DEFAULTS)
    try:
        saved = json.loads((store.root / ".janela.json").read_text("utf-8"))
        state.update({key: saved[key] for key in state if type(saved.get(key)) is type(state[key])})
    except (OSError, ValueError, AttributeError):
        pass
    state["largura"], state["altura"] = max(480, state["largura"]), max(360, state["altura"])
    return state


def save_window_state(store, state):
    (store.root / ".janela.json").write_text(json.dumps(state), "utf-8")
