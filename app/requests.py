"""Pedidos: o que a pessoa apontou na janela, na ordem em que enviou.

Estados: novo, entregue (uma sessão leu), feito (uma versão resolveu) e descartado (ainda dá para desfazer).
"""

import re

from .errors import NotFound, SlateError
from .shelf import now

MAX_WISHES = 50
MAX_ELEMENTS = 20
ELEMENT_FIELDS = {"seletor": 600, "trecho": 300, "html": 1500, "especie": 20, "medida": 60, "estilo": 500}
PHOTO_RE = re.compile(r"[0-9a-f]{16}")
OPEN = ("novo", "entregue")
BLANK = dict.fromkeys(ELEMENT_FIELDS, "")


def clean_element(item):
    return {key: str(item.get(key) or "").strip()[:size] for key, size in ELEMENT_FIELDS.items()}


def clean_wish(wish):
    """Só o campo 'pedido' é a voz da pessoa; o resto veio da página e entra cortado e como texto."""
    if not isinstance(wish, dict) or not str(wish.get("pedido") or "").strip():
        raise SlateError("pedido sem texto")
    # um pedido pode apontar vários elementos; sem nenhum, vale para a página toda
    pointed = wish["elementos"] if isinstance(wish.get("elementos"), list) else [wish]
    elements = [clean_element(item) for item in pointed[:MAX_ELEMENTS] if isinstance(item, dict)]
    elements = [item for item in elements if item["seletor"]]
    return {
        "pedido": str(wish["pedido"]).strip()[:4000],
        "contexto": str(wish.get("contexto") or "")[:300],
        "foto": str(wish.get("foto") or ""),
        "rabisco": wish.get("rabisco") is True,
        **(elements[0] if elements else BLANK),
        "mais": elements[1:],
    }


class RequestBox:
    def __init__(self, shelf):
        self.shelf, self.disk = shelf, shelf.disk

    def _path(self, page_id):
        return self.shelf.folder(page_id) / "pedidos.json"

    def _all(self, page_id):
        return self.disk.read_json(self._path(page_id), [])

    def _write(self, page_id, items):
        self.disk.write_json(self._path(page_id), items)

    def _find(self, page_id, items, number, states):
        for item in items:
            if item["n"] == number and item["estado"] in states:
                return item
        raise NotFound(f"não há pedido {number} para isso em {page_id}")

    def list(self, page_id):
        return [item for item in self._all(page_id) if item["estado"] != "descartado"]

    def _append(self, page_id, version, wishes):
        items = self._all(page_id)
        for wish in wishes:
            number = max((item["n"] for item in items), default=0) + 1
            photo = self._keep_photo(page_id, number, wish.get("foto") or "")
            items.append({"n": number, "versao": version, "estado": "novo", "criado": now(), **wish, "foto": photo})
        self._write(page_id, items)

    def ask(self, page_id, version, wishes):
        self.shelf.version_dir(page_id, version)
        if not isinstance(wishes, list) or not 1 <= len(wishes) <= MAX_WISHES:
            raise SlateError(f"envie de 1 a {MAX_WISHES} pedidos")
        clean = [clean_wish(wish) for wish in wishes]
        with self.disk.lock():
            self._append(page_id, version, clean)
        return self.list(page_id)

    def tell_choice(self, page_id, version, label):
        """Aviso à sessão de que uma opção foi escolhida. Quem chama já segura a trava."""
        self._append(page_id, version, [{"tipo": "escolha", "pedido": label, **BLANK}])

    def take(self, page_id, only_new=True):
        """Entrega os pedidos abertos a quem vai atender e marca que foram entregues."""
        wanted = ("novo",) if only_new else OPEN
        with self.disk.lock():
            items = self._all(page_id)
            taken = [item for item in items if item["estado"] in wanted]
            if any(item["estado"] == "novo" for item in taken):
                for item in taken:
                    if item.get("tipo") == "escolha":  # é um aviso: ao ser lido, acabou
                        item.update(estado="feito", feito_em=item["versao"])
                    else:
                        item["estado"] = "entregue"
                self._write(page_id, items)
        return taken

    def check(self, page_id, numbers):
        missing = set(numbers) - {item["n"] for item in self.list(page_id)}
        if missing:
            raise NotFound(f"não existe o pedido {min(missing)}")

    def solve(self, page_id, version, numbers):
        """Marca como feitos. Quem chama já segura a trava."""
        if not numbers:
            return
        items = self._all(page_id)
        for item in items:
            if item["n"] in numbers:
                item.update(estado="feito", feito_em=version, foto=False)
                self.photo_path(page_id, item["n"]).unlink(missing_ok=True)
        self._write(page_id, items)

    def dismiss(self, page_id, number):
        """Fica guardado até o próximo descarte, para o "Desfazer" ter o que devolver."""
        with self.disk.lock():
            items = self._all(page_id)
            wanted = self._find(page_id, items, number, OPEN)
            for item in items:
                if item["estado"] == "descartado":
                    self.photo_path(page_id, item["n"]).unlink(missing_ok=True)
            items = [item for item in items if item["estado"] != "descartado"]
            wanted["estado"] = "descartado"
            self._write(page_id, items)

    def reclaim(self, page_id, number):
        with self.disk.lock():
            items = self._all(page_id)
            self._find(page_id, items, number, ("descartado",))["estado"] = "novo"
            self._write(page_id, items)

    def photo_path(self, page_id, number):
        return self.shelf.root / page_id / "fotos" / f"{number}.png"

    def _keep_photo(self, page_id, number, token):
        """Traz para a página a foto que a janela deixou em .fotos. Só aceita o nome que ela mesma dá."""
        source = self.shelf.root / ".fotos" / f"{token}.png"
        if not PHOTO_RE.fullmatch(token) or not source.is_file():
            return False
        target = self.photo_path(page_id, number)
        target.parent.mkdir(exist_ok=True)
        source.replace(target)
        return True
