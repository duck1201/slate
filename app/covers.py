"""Capa de cada página para a lista: uma imagem pequena por versão, feita em segundo plano, uma por vez."""

import queue
import re
import threading
import time

from .errors import SlateError

PATIENCE = 5  # segundos: abrir a janela vem antes de enfeitar a lista
BREATH = 0.5
NAME_RE = re.compile(r"(.+)-(\d+)")


class Covers:
    def __init__(self, store, draw):
        self.store, self.draw = store, draw
        self.folder = store.root / ".capas"
        self.folder.mkdir(exist_ok=True)
        self.asked, self.line = set(), queue.SimpleQueue()

    def start(self):
        threading.Thread(target=self._work, daemon=True).start()
        return self

    def path(self, page_id, number):
        return self.folder / f"{page_id}-{number}.png"

    def ready(self, page):
        """Já existe? Se não, entra na fila. Uma que falhou não é tentada de novo nesta janela."""
        key = (page["id"], page["live"])
        if self.path(*key).is_file():
            return True
        if key not in self.asked:
            self.asked.add(key)
            self.line.put(key)
        return False

    def _work(self):
        time.sleep(PATIENCE)
        self.forget_old()
        while True:
            self.make(*self.line.get())
            time.sleep(BREATH)

    def make(self, page_id, number):
        target = self.path(page_id, number)
        draft = target.with_name(f".{target.name}")
        try:
            if self.store.get(page_id)["live"] != number:
                return  # já saiu outra versão: a capa dela vem atrás
            draft.unlink(missing_ok=True)
            self.draw(self.store, page_id, number, draft)
            draft.replace(target)
        except (OSError, SlateError):
            return
        for old in self.folder.glob(f"{page_id}-*.png"):
            if old != target and NAME_RE.fullmatch(old.stem).group(1) == page_id:
                old.unlink(missing_ok=True)
        self.store.disk.touch()

    def forget_old(self):
        """Capa de página que não existe mais."""
        known = {page["id"] for page in (*self.store.list(), *self.store.trashed())}
        for path in self.folder.glob("*.png"):
            found = NAME_RE.fullmatch(path.stem)
            if not found or found.group(1) not in known:
                path.unlink(missing_ok=True)
