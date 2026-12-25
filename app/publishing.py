"""Tudo que cria versão: publicar, restaurar, trocar um texto e escolher uma opção."""

import re
import secrets
import shutil
import tempfile
from html import escape as escape_html
from pathlib import Path

from .errors import Conflict, NotEditable, SlateError
from .pages import collect_files, inspect, slugify, text_spots
from .shelf import now

OPTION_KEYS = "abcd"
CODE_FILES = (".html", ".htm", ".js")


def one_line(text):
    return " ".join((text or "").split())


class Publisher:
    def __init__(self, shelf, requests):
        self.shelf, self.disk, self.requests = shelf, shelf.disk, requests

    def add_version(self, page, files, note):
        """Grava a versão inteira e só então troca o meta.json: ninguém vê meia publicação."""
        folder = self.shelf.root / page["id"]
        number = page["live"] + 1
        staging = self.disk.stage(folder, files)
        final = folder / f"v{number}"
        if final.exists():  # sobra de uma publicação interrompida antes do meta.json
            shutil.rmtree(final)
        staging.rename(final)
        stamp = now()
        page["versions"].append({"n": number, "created": stamp, "note": note or ""})
        page.update(live=number, updated=stamp)
        page.pop("options", None)  # opções eram sobre a versão anterior
        self.shelf.write(folder, page)
        shutil.rmtree(folder / "opcoes", ignore_errors=True)
        return page

    def open_page(self, page_id, base, project, done):
        """Página existente, conferida: quem republica precisa ter lido a versão atual."""
        page = self.shelf.get(page_id)
        if base is None:
            raise SlateError(f"para republicar informe --base (atual: {page['live']})")
        if base != page["live"]:
            raise Conflict(f"a versão atual é {page['live']}, não {base}: leia a atual antes de republicar")
        self.requests.check(page_id, done)
        page["project"] = page.get("project") or project or ""
        return page

    @staticmethod
    def new_page(title, project, done):
        if not title:
            raise SlateError("a página precisa de <title> ou de --titulo")
        if done:
            raise SlateError("--atende só vale com --id")
        return {
            "id": f"{slugify(title)}-{secrets.token_hex(3)}",
            "title": title,
            "project": project or "",
            "created": now(),
            "updated": "",
            "live": 0,
            "versions": [],
        }

    def publish(self, source, title=None, note=None, page_id=None, base=None, project=None, done=()):
        files, found, warnings = inspect(source)
        title = one_line(title)
        with self.disk.lock():
            page = (
                self.open_page(page_id, base, project, done)
                if page_id
                else self.new_page(title or found, project, done)
            )
            page["title"] = title or page["title"]
            page = self.add_version(page, files, note)
            self.requests.solve(page["id"], page["live"], done)
        return page, warnings

    def restore(self, page_id, number):
        """Restaurar cria uma versão nova com o conteúdo antigo; o histórico não se perde."""
        with self.disk.lock():
            files, _ = collect_files(self.shelf.version_dir(page_id, number))
            return self.add_version(self.shelf.get(page_id), files, f"Restaurada da v{number}")

    def edit_text(self, page_id, number, before, after):
        """Troca um texto da página sem passar pela sessão. Só quando há um lugar certo e seguro para mexer."""
        before, after = one_line(before), one_line(after)
        if not before or not after or before == after:
            raise SlateError("escreva o texto novo")
        with self.disk.lock():
            page = self.shelf.get(page_id)
            if number != page["live"]:
                raise Conflict(f"a página já está na v{page['live']}")
            files, _ = collect_files(self.shelf.version_dir(page_id))
            name, changed = self._replace_text(files, before, after)
            with tempfile.TemporaryDirectory() as folder:
                path = Path(folder) / "novo"
                path.write_bytes(changed.encode())
                return self.add_version(page, {**files, name: path}, f"Texto: “{before[:60]}” virou “{after[:60]}”")

    @staticmethod
    def _replace_text(files, before, after):
        places = []
        for name, path in files.items():
            if path.suffix.lower() not in CODE_FILES:
                continue
            try:
                source = path.read_bytes().decode("utf-8")
            except UnicodeDecodeError:
                continue
            places += [(name, source, *spot) for spot in text_spots(source, before, path.suffix.lower() != ".js")]
        if len(places) != 1:
            raise NotEditable("esse texto aparece em mais de um lugar" if places else "esse texto é montado por código")
        name, source, start, end, code = places[0]
        if code and re.search(r"[\\'\"`$<>&{}]", after):
            raise NotEditable("esse texto fica dentro de um script")
        return name, source[:start] + (after if code else escape_html(after, quote=False)) + source[end:]


class Options:
    """Duas a quatro saídas para o mesmo pedido, lado a lado, até a pessoa escolher uma."""

    def __init__(self, publisher):
        self.publisher, self.shelf, self.disk = publisher, publisher.shelf, publisher.disk
        self.requests = publisher.requests

    def offer(self, sources, notes=(), title=None, page_id=None, base=None, project=None, done=()):
        if not 2 <= len(sources) <= len(OPTION_KEYS):
            raise SlateError(f"ofereça de 2 a {len(OPTION_KEYS)} opções")
        looked = [inspect(source) for source in sources]
        notes = [one_line(note) for note in notes] + [""] * len(sources)
        title = one_line(title)
        with self.disk.lock():
            if page_id:
                page = self.publisher.open_page(page_id, base, project, done)
            else:  # página nova já nasce com a primeira opção, para nunca ficar vazia
                files, found, _ = looked[0]
                page = self.publisher.add_version(self.publisher.new_page(title or found, project, done), files, "")
            page["title"] = title or page["title"]
            folder = self.shelf.root / page["id"]
            shutil.rmtree(folder / "opcoes", ignore_errors=True)
            (folder / "opcoes").mkdir()
            items = []
            for key, note, (files, _, _) in zip(OPTION_KEYS, notes, looked, strict=False):
                self.disk.stage(folder, files).rename(folder / "opcoes" / key)
                items.append({"key": key, "note": note})
            page["options"] = {"token": secrets.token_hex(4), "done": sorted(done), "items": items}
            page["updated"] = now()
            self.shelf.write(folder, page)
        return page, [
            f"opção {key.upper()}: {warning}"
            for key, (_, _, found) in zip(OPTION_KEYS, looked, strict=False)
            for warning in found
        ]

    def choose(self, page_id, key):
        """A opção escolhida vira a versão atual, e a sessão que esperava fica sabendo."""
        with self.disk.lock():
            files, _ = collect_files(self.shelf.option_dir(page_id, key))
            page = self.shelf.get(page_id)
            options = page["options"]
            note = next(item["note"] for item in options["items"] if item["key"] == key)
            label = f"Opção {key.upper()}" + (f": {note}" if note else "")
            page = self.publisher.add_version(page, files, label)
            self.requests.solve(page_id, page["live"], options["done"])
            self.requests.tell_choice(page_id, page["live"], label)
            return page
