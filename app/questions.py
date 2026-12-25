"""Pergunta da sessão sobre a página aberta: uma por vez, para escolher olhando. O resto se pergunta no terminal."""

import secrets

from .errors import NotFound, SlateError
from .pages import one_line

MAX_ANSWERS = 4
MAX_TEXT = 300
MAX_CSS = 4000


class Questions:
    def __init__(self, shelf, requests):
        self.shelf, self.disk, self.requests = shelf, shelf.disk, requests

    def _write(self, page):
        self.shelf.write(self.shelf.folder(page["id"]), page)

    def ask(self, page_id, text, answers, styles=(), where=""):
        """styles: o CSS que mostra cada resposta na página, na mesma ordem. Serve só para ver, não publica nada."""
        text, answers = one_line(text), [one_line(answer) for answer in answers]
        if not text or len(text) > MAX_TEXT:
            raise SlateError(f"escreva a pergunta em até {MAX_TEXT} letras")
        if not 2 <= len(answers) <= MAX_ANSWERS or not all(answers) or len(set(answers)) < len(answers):
            raise SlateError(f"dê de 2 a {MAX_ANSWERS} respostas diferentes")
        if styles and len(styles) != len(answers):
            raise SlateError("dê um --css para cada --resposta, ou nenhum (use '' na que não muda nada)")
        if any(len(style) > MAX_CSS for style in styles):
            raise SlateError(f"cada --css vai até {MAX_CSS} letras")
        styles = [*styles] or [""] * len(answers)
        with self.disk.lock():
            page = self.shelf.get(page_id)
            page["question"] = {
                "token": secrets.token_hex(4),
                "text": text,
                "where": where or "",
                "answers": [{"text": answer, "css": css} for answer, css in zip(answers, styles, strict=True)],
            }
            self._write(page)
        return page

    def withdraw(self, page_id):
        with self.disk.lock():
            page = self.shelf.get(page_id)
            if page.pop("question", None):
                self._write(page)

    def answer(self, page_id, token, choice=None, text=""):
        """Uma das respostas, um texto da pessoa, ou nada: aí quem decide é a sessão."""
        with self.disk.lock():
            page = self.shelf.get(page_id)
            question = page.get("question") or {}
            if question.get("token") != token:
                raise NotFound("essa pergunta já foi respondida ou retirada")
            answers, css = question["answers"], ""
            if choice is not None:
                if choice not in range(len(answers)):
                    raise SlateError("resposta desconhecida")
                text, css = answers[choice]["text"], answers[choice]["css"]
            del page["question"]
            self._write(page)
            text = str(text or "").strip()[:MAX_CSS]
            self.requests.tell(page_id, page["live"], "resposta", text, pergunta=question["text"], css=css)
