"""A ponta da sessão: ficar parada até a pessoa pedir algo."""

import os
import sys
import time

from .assets import PROGRAM, code_stamp
from .errors import SlateError

LOOK = 2  # segundos entre uma olhada e outra no código


class Renewal:
    """A espera dura horas. Se o programa for atualizado no meio, ela recomeça já com o código novo."""

    def __init__(self):
        self.stamp = self.last = code_stamp()
        self.looked = time.monotonic()

    def check(self):
        if time.monotonic() - self.looked < LOOK:
            return
        self.looked = time.monotonic()
        try:
            now = code_stamp()
        except OSError:  # arquivo trocado bem agora
            return
        if now != self.stamp and now == self.last:  # duas olhadas iguais: a instalação já terminou
            os.execv(sys.executable, [sys.executable, str(PROGRAM), *sys.argv[1:]])
        self.last = now


def wait_requests(store, page_id):
    """Fica parado até a pessoa enviar um pedido pela janela; terminar é o que acorda a sessão."""
    parent, renewal = os.getppid(), Renewal()
    with store.listen(page_id):
        while os.getppid() == parent:
            items = store.take_requests(page_id)
            if items:
                return items
            renewal.check()
            time.sleep(0.3)
    raise SlateError("a sessão que esperava foi encerrada")
