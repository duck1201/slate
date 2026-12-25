"""Quem está esperando pedidos de uma página. A trava some sozinha se a sessão morrer."""

import contextlib
import fcntl
import time

from .errors import SlateError


class Presence:
    def __init__(self, shelf):
        self.shelf, self.disk = shelf, shelf.disk

    def listening(self, page_id):
        try:
            with open(self.shelf.root / page_id / ".ouvindo") as handle:
                fcntl.flock(handle, fcntl.LOCK_SH | fcntl.LOCK_NB)
        except BlockingIOError:
            return True
        except OSError:
            pass
        return False

    def listeners(self):
        return {
            path.parent.name for path in self.shelf.root.glob("[a-z0-9]*/.ouvindo") if self.listening(path.parent.name)
        }

    @contextlib.contextmanager
    def listen(self, page_id):
        with open(self.shelf.folder(page_id) / ".ouvindo", "w") as handle:
            for attempt in range(20):  # a janela testa a trava por um instante; insiste antes de desistir
                try:
                    fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    break
                except BlockingIOError:
                    if attempt == 19:
                        raise SlateError("outra sessão já está esperando esta página") from None
                    time.sleep(0.05)
            self.disk.touch()
            yield
