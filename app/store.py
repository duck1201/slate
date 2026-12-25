"""Fachada do acervo: monta as peças e junta o que servidor, janela e comandos usam."""

import contextlib
import os
from pathlib import Path

from .disk import Disk
from .errors import SlateError
from .notes import Notes
from .presence import Presence
from .publishing import Options, Publisher
from .questions import Questions
from .requests import RequestBox
from .shelf import Shelf


def default_root():
    if os.environ.get("SLATE_DIR"):
        return Path(os.environ["SLATE_DIR"])
    data = os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share"
    return Path(data) / "slate"


class Store:
    def __init__(self, root=None):
        disk = Disk(root or default_root())
        shelf = Shelf(disk)
        requests, notes, presence = RequestBox(shelf), Notes(shelf), Presence(shelf)
        publisher = Publisher(shelf, requests)
        options, questions = Options(publisher), Questions(shelf, requests)

        self.disk, self.root, self.signature = disk, disk.root, disk.signature
        self.get, self.list, self.trashed = shelf.get, shelf.list, shelf.trashed
        self.delete, self.recover, self.export = shelf.delete, shelf.recover, shelf.export
        self.folder = shelf.folder
        self.version_dir, self.option_dir, self._write_meta = shelf.version_dir, shelf.option_dir, shelf.write
        self.requests, self.ask, self.take_requests = requests.list, requests.ask, requests.take
        self.dismiss, self.reclaim, self.reword = requests.dismiss, requests.reclaim, requests.reword
        self.hand = requests.hand
        self.photo_path, self.photos, self.finish = requests.photo_path, requests.photos, requests.finish
        self.memory, self.remember = notes.memory, notes.remember
        self.drafts, self.keep_drafts = notes.drafts, notes.keep_drafts
        self.listening, self.listeners, self.listen = presence.listening, presence.listeners, presence.listen
        self.publish, self.restore, self.edit_text = publisher.publish, publisher.restore, publisher.edit_text
        self.offer, self.choose = options.offer, options.choose
        self.question, self.withdraw, self.answer = questions.ask, questions.withdraw, questions.answer

    def overview(self):
        """Todas as páginas com o que está pendurado nelas, para a janela. Um arquivo ruim não esconde as outras."""
        pages = self.list()
        for page in pages:
            page.update(pedidos=[], rascunhos=[], ouvindo=self.listening(page["id"]))
            for key, read in (("pedidos", self.requests), ("rascunhos", self.drafts)):
                with contextlib.suppress(OSError, SlateError):
                    page[key] = read(page["id"])
        return pages
