"""Páginas e versões no disco: uma pasta por página, com meta.json e uma subpasta imutável por versão."""

import contextlib
import re
import shutil
from datetime import UTC, datetime
from pathlib import Path

from .errors import NotFound, SlateError

ID_RE = re.compile(r"[a-z0-9][a-z0-9-]{0,63}")
OPTION_KEYS = "abcd"
PAGE_KEYS = {"id", "title", "live", "updated", "versions"}


def now():
    return datetime.now(UTC).isoformat(timespec="seconds")


class Shelf:
    def __init__(self, disk):
        self.disk, self.root, self.trash = disk, disk.root, disk.root / ".lixeira"
        self.trash.mkdir(exist_ok=True)

    def _read(self, path):
        page = self.disk.read_json(path, None)
        if not isinstance(page, dict) or not page.keys() >= PAGE_KEYS:
            raise SlateError(f"arquivo estragado: {path} (incompleto)")
        return page

    def folder(self, page_id, base=None):
        if not ID_RE.fullmatch(page_id or ""):
            raise NotFound(f"id inválido: {page_id}")
        folder = (base or self.root) / page_id
        if not (folder / "meta.json").is_file():
            raise NotFound(f"não existe página com id {page_id}")
        return folder

    def get(self, page_id):
        return self._read(self.folder(page_id) / "meta.json")

    def write(self, folder, page):
        self.disk.write_json(folder / "meta.json", page)

    def _pages(self, base):
        """Uma página apagada agora mesmo, ou estragada, não esconde as outras."""
        pages = []
        for meta in base.glob("[a-z0-9]*/meta.json"):
            with contextlib.suppress(OSError, SlateError):
                pages.append(self._read(meta))
        return sorted(pages, key=lambda page: (page["updated"], page["id"]), reverse=True)

    def list(self):
        return self._pages(self.root)

    def trashed(self):
        return self._pages(self.trash)

    def version_dir(self, page_id, number=None):
        page = self.get(page_id)
        number = page["live"] if number is None else number
        if number not in [version["n"] for version in page["versions"]]:
            raise NotFound(f"{page_id} não tem a versão {number}")
        return self.root / page_id / f"v{number}"

    def option_dir(self, page_id, key):
        if key not in [item["key"] for item in self.get(page_id).get("options", {}).get("items", [])]:
            raise NotFound(f"{page_id} não tem a opção {key}")
        return self.root / page_id / "opcoes" / key

    def delete(self, page_id):
        with self.disk.lock():
            self.folder(page_id).rename(self.trash / page_id)
            self.disk.touch()

    def recover(self, page_id):
        with self.disk.lock():
            self.folder(page_id, self.trash).rename(self.root / page_id)
            self.disk.touch()

    def export(self, page_id, target, number=None):
        source, target = self.version_dir(page_id, number), Path(target).expanduser()
        if target.exists():
            raise SlateError(f"o destino já existe: {target}")
        shutil.copytree(source, target)
        return target
