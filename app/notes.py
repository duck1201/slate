"""O que a janela guarda ao lado da página: a memória dela e os pedidos ainda não enviados."""

import json

from .errors import SlateError
from .requests import MAX_WISHES

MAX_MEMORY = 256 * 1024


class Notes:
    def __init__(self, shelf):
        self.shelf, self.disk = shelf, shelf.disk

    def _save(self, page_id, name, data):
        """Não avisa a janela: é ela mesma quem escreve aqui."""
        text = json.dumps(data, ensure_ascii=False, indent=1)
        if len(text.encode()) > MAX_MEMORY:
            raise SlateError(f"passa de {MAX_MEMORY // 1024} KB, o limite de uma página")
        with self.disk.lock():
            path = self.shelf.folder(page_id) / name
            if data:
                self.disk.replace(path, text)
            else:
                path.unlink(missing_ok=True)

    def memory(self, page_id):
        return self.disk.read_json(self.shelf.folder(page_id) / "memoria.json", {})

    def remember(self, page_id, data):
        if not isinstance(data, dict):
            raise SlateError("memória malformada")
        self._save(page_id, "memoria.json", data)

    def drafts(self, page_id):
        return self.disk.read_json(self.shelf.folder(page_id) / "rascunhos.json", [])

    def keep_drafts(self, page_id, items):
        if not isinstance(items, list) or len(items) > MAX_WISHES:
            raise SlateError("rascunhos malformados")
        self._save(page_id, "rascunhos.json", items)
