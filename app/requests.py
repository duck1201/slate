"""Pedidos: o que a pessoa apontou na janela, na ordem em que enviou.

Estados: novo, entregue (uma sessão leu), feito (uma versão resolveu) e descartado (ainda dá para desfazer).
"""

import re

from .errors import NotFound, SlateError
from .shelf import OPTION_KEYS, now

MAX_WISHES = 50
MAX_TEXT = 4000
MAX_ELEMENTS = 20
MAX_PHOTOS = 8
ELEMENT_FIELDS = {
    "seletor": 600,
    "trecho": 300,
    "html": 1500,
    "especie": 20,
    "medida": 60,
    "estilo": 500,
    "tela": 120,
    "lugar": 900,
}
PHOTO_RE = re.compile(r"[0-9a-f]{16}")
OPEN = ("novo", "entregue")
BLANK = dict.fromkeys(ELEMENT_FIELDS, "")


def clean_element(item):
    return {key: str(item.get(key) or "").strip()[:size] for key, size in ELEMENT_FIELDS.items()}


def clean_wish(wish, silent=False):
    """Só o campo 'pedido' é a voz da pessoa; o resto veio da página e entra cortado e como texto."""
    if not isinstance(wish, dict) or not (silent or str(wish.get("pedido") or "").strip()):
        raise SlateError("pedido sem texto")
    # um pedido pode apontar vários elementos; sem nenhum, vale para a página toda
    pointed = wish["elementos"] if isinstance(wish.get("elementos"), list) else [wish]
    elements = [clean_element(item) for item in pointed[:MAX_ELEMENTS] if isinstance(item, dict)]
    elements = [item for item in elements if item["seletor"]]
    more = wish["fotos"] if isinstance(wish.get("fotos"), list) else []  # uma por tela em que algo foi marcado
    return {
        "pedido": str(wish.get("pedido") or "").strip()[:MAX_TEXT],
        "contexto": str(wish.get("contexto") or "")[:300],
        "fotos": [str(name) for name in (wish.get("foto"), *more) if name][:MAX_PHOTOS],
        "rabisco": wish.get("rabisco") is True,
        "opcao": wish["opcao"] if wish.get("opcao") in tuple(OPTION_KEYS) else "",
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
            photos = self._keep_photos(page_id, number, wish.get("fotos", []))
            items.append({"n": number, "versao": version, "estado": "novo", "criado": now(), **wish, "fotos": photos})
        self._write(page_id, items)

    @staticmethod
    def _clean(wishes, silent=False):
        if not isinstance(wishes, list) or not 1 <= len(wishes) <= MAX_WISHES:
            raise SlateError(f"envie de 1 a {MAX_WISHES} pedidos")
        return [clean_wish(wish, silent) for wish in wishes]

    def ask(self, page_id, version, wishes):
        self.shelf.version_dir(page_id, version)
        clean = self._clean(wishes)
        with self.disk.lock():
            self._append(page_id, version, clean)
        return self.list(page_id)

    def hand(self, source_id, version, wishes, target_id):
        """Pedidos feitos sobre uma página para a sessão de outra: chegam lá com a origem, como material."""
        self.shelf.version_dir(source_id, version)
        source, target = self.shelf.get(source_id), self.shelf.get(target_id)
        clean = self._clean(wishes, silent=True)
        for wish in clean:
            wish["origem"] = {"id": source_id, "title": source["title"], "versao": version}
        with self.disk.lock():
            self._append(target_id, target["live"], clean)

    def tell(self, page_id, version, kind, text, **extra):
        """Aviso à sessão que não é pedido: uma opção escolhida, uma resposta. Quem chama já segura a trava."""
        self._append(page_id, version, [{"tipo": kind, "pedido": text, **extra, **BLANK}])

    def take(self, page_id, only_new=True):
        """Entrega os pedidos abertos a quem vai atender e marca que foram entregues."""
        wanted = ("novo",) if only_new else OPEN
        with self.disk.lock():
            items = self._all(page_id)
            taken = [item for item in items if item["estado"] in wanted]
            if any(item["estado"] == "novo" for item in taken):
                for item in taken:
                    if item.get("tipo"):  # é um aviso: ao ser lido, acabou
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
                item.update(estado="feito", feito_em=version)
                self._drop_photos(page_id, item)
        self._write(page_id, items)

    def finish(self, page_id, numbers):
        """Feitos sem publicar nada agora: a sessão resolveu antes e esqueceu de dizer."""
        with self.disk.lock():
            self.check(page_id, numbers)
            self.solve(page_id, self.shelf.get(page_id)["live"], numbers)

    def reword(self, page_id, number, text):
        """Troca o texto enquanto ninguém leu. Depois disso a mudança não chegaria a quem atende."""
        text = str(text or "").strip()[:MAX_TEXT]
        if not text:
            raise SlateError("pedido sem texto")
        with self.disk.lock():
            items = self._all(page_id)
            try:
                self._find(page_id, items, number, ("novo",))["pedido"] = text
            except NotFound:
                raise SlateError("O Claude já leu este pedido. Mande outro com a correção") from None
            self._write(page_id, items)

    def dismiss(self, page_id, number):
        """Fica guardado até o próximo descarte, para o "Desfazer" ter o que devolver."""
        with self.disk.lock():
            items = self._all(page_id)
            wanted = self._find(page_id, items, number, OPEN)
            for item in items:
                if item["estado"] == "descartado":
                    self._drop_photos(page_id, item)
            items = [item for item in items if item["estado"] != "descartado"]
            wanted["estado"] = "descartado"
            self._write(page_id, items)

    def reclaim(self, page_id, number):
        with self.disk.lock():
            items = self._all(page_id)
            self._find(page_id, items, number, ("descartado",))["estado"] = "novo"
            self._write(page_id, items)

    def photos(self, page_id, item):
        count = item.get("fotos", int(bool(item.get("foto"))))  # pedidos antigos só diziam se havia foto
        paths = [self.photo_path(page_id, item["n"], place) for place in range(1, count + 1)]
        return [path for path in paths if path.is_file()]

    def photo_path(self, page_id, number, place=1):
        return self.shelf.root / page_id / "fotos" / (f"{number}.png" if place == 1 else f"{number}-{place}.png")

    def _drop_photos(self, page_id, item):
        for path in self.photos(page_id, item):
            path.unlink(missing_ok=True)

    def _keep_photos(self, page_id, number, tokens):
        """Traz para a página as fotos que a janela deixou em .fotos. Só aceita o nome que ela mesma dá."""
        kept = 0
        for token in tokens:
            source = self.shelf.root / ".fotos" / f"{token}.png"
            if not PHOTO_RE.fullmatch(token) or not source.is_file():
                continue
            kept += 1
            target = self.photo_path(page_id, number, kept)
            target.parent.mkdir(exist_ok=True)
            source.replace(target)
        return kept
