"""A ponta da sessão: ficar parada até a pessoa pedir algo."""

import os
import time

from .errors import SlateError


def wait_requests(store, page_id):
    """Fica parado até a pessoa enviar um pedido pela janela; terminar é o que acorda a sessão."""
    parent = os.getppid()
    with store.listen(page_id):
        while os.getppid() == parent:
            items = store.take_requests(page_id)
            if items:
                return items
            time.sleep(0.3)
    raise SlateError("a sessão que esperava foi encerrada")
