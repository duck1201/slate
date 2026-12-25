"""Erros que a pessoa ou a sessão podem resolver. 'exit_code' é do terminal; 'status', do servidor."""


class SlateError(Exception):
    exit_code = 1
    status = 400


class NotFound(SlateError):
    status = 404


class Conflict(SlateError):
    exit_code = 3
    status = 409


class NotEditable(SlateError):
    """O texto não pode ser trocado direto com segurança; a janela transforma em pedido."""

    status = 422
