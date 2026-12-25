"""Imagem pequena de cada página para a lista, e de cada opção para a coluna ao lado: em segundo plano, uma por vez."""

import itertools
import queue
import re
import threading
import time

from .errors import SlateError

PATIENCE = 5  # segundos: abrir a janela vem antes de enfeitar a lista
BREATH = 0.5
NAME_RE = re.compile(r"(.+)-([^-]+)")


class Covers:
    def __init__(self, store, draw):
        self.store, self.draw = store, draw
        self.folder = store.root / ".capas"
        self.folder.mkdir(exist_ok=True)
        self.asked, self.failed = set(), set()
        self.line, self.turn = queue.PriorityQueue(), itertools.count()

    def start(self):
        threading.Thread(target=self._work, daemon=True).start()
        return self

    def path(self, page_id, number):
        return self.folder / f"{page_id}-{number}.png"

    def option_path(self, page_id, token, key):
        return self.folder / f"{page_id}-{token}{key}.png"

    def ready(self, page):
        """Já existe? Se não, entra na fila. Uma que falhou não é tentada de novo nesta janela."""
        key = (page["id"], page["live"])
        return self._ready(self.path(*key), 1, self.make, *key)

    def option_ready(self, page, key):
        """Como ready, mas passa na frente das capas. None: esta não vai ter imagem."""
        key = (page["id"], page["options"]["token"], key)
        path = self.option_path(*key)
        return self._ready(path, 0, self.make_option, *key) or (None if path in self.failed else False)

    def _ready(self, path, rank, make, *key):
        if path.is_file():
            return True
        if path not in self.asked:
            self.asked.add(path)
            self.line.put((rank, next(self.turn), make, key))
        return False

    def _work(self):
        time.sleep(PATIENCE)
        self.forget_old()
        while True:
            rank, _, make, key = self.line.get()
            make(*key)
            if rank:  # a pessoa está olhando para o lugar das miniaturas: entre elas não há pausa
                time.sleep(BREATH)

    def make(self, page_id, number):
        self._make(self.path(page_id, number), page_id, number, "capa")

    def make_option(self, page_id, token, key):
        self._make(self.option_path(page_id, token, key), page_id, key, "miniatura")

    def _make(self, target, page_id, number, look):
        draft = target.with_name(f".{target.name}")
        try:
            if target not in self._current(self.store.get(page_id)):
                return  # a página já andou: a imagem nova vem atrás
            draft.unlink(missing_ok=True)
            self.draw(self.store, page_id, number, draft, look)
            draft.replace(target)
            current = self._current(self.store.get(page_id))
        except (OSError, SlateError):
            self.failed.add(target)
        else:
            for old in self.folder.glob(f"{page_id}-*.png"):
                if old not in current and NAME_RE.fullmatch(old.stem).group(1) == page_id:
                    old.unlink(missing_ok=True)
        self.store.disk.touch()

    def _current(self, page):
        offer = page.get("options") or {"items": []}
        options = {self.option_path(page["id"], offer["token"], item["key"]) for item in offer["items"]}
        return {self.path(page["id"], page["live"])} | options

    def forget_old(self):
        """Imagem de página que não existe mais."""
        known = {page["id"] for page in (*self.store.list(), *self.store.trashed())}
        for path in self.folder.glob("*.png"):
            found = NAME_RE.fullmatch(path.stem)
            if not found or found.group(1) not in known:
                path.unlink(missing_ok=True)
