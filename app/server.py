"""O endereço local que a janela abre: a interface, as páginas publicadas e as ações."""

import json
import mimetypes
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import unquote, urlsplit

from .assets import FONT, WEB, code_stamp
from .desktop import open_with_system
from .errors import NotFound, SlateError

MAX_BODY = 500_000
BRIDGE = "~ponte"  # os módulos que ligam a página à janela, em web/ponte
CLEAN = "~limpa"  # a página com a fonte e sem a ponte, para virar PDF ou imagem
FONT_NAME = "~slate.woff2"  # endereço da fonte dentro da pasta da página, que é só o que ela pode carregar
FONT_STYLE = (
    f'<style>@font-face{{font-family:"DM Sans";src:url("{FONT_NAME}") format("woff2");'
    "font-weight:100 1000;font-display:block}</style>"
)
MOST_COVERS = 40  # as que cabem na lista sem rolar muito; as outras esperam a vez
SHELL_POLICY = "default-src 'self' 'unsafe-inline'; img-src 'self' data:; base-uri 'none'; frame-ancestors 'none'"
# A página roda isolada: sem internet, sem API do Slate, sem ver outras páginas.
PAGE_POLICY = (
    "sandbox allow-scripts allow-forms allow-modals allow-downloads allow-popups "
    "allow-popups-to-escape-sandbox; "
    "default-src {origin}{address} 'unsafe-inline' 'unsafe-eval' data: blob:; "
    "form-action 'none'; base-uri 'none'; frame-ancestors {origin}"
)


def content_type(path):
    kind = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
    text = kind.startswith("text/") or kind in ("application/json", "image/svg+xml")
    return kind + "; charset=utf-8" if text else kind


class Actions:
    """O que a janela pode mandar fazer numa página. Cada método público é uma ação: recebe id e dados."""

    def __init__(self, store, export):
        self.store, self.export, self.exported = store, export, set()

    def run(self, name, page_id, data):
        action = (
            None
            if name.startswith("_") or name in ("run", "store", "export", "exported")
            else getattr(self, name, None)
        )
        if not action:
            raise NotFound("ação desconhecida")
        try:
            return action(page_id, data) or {"ok": True}
        except (KeyError, TypeError, ValueError):
            raise SlateError("pedido malformado") from None

    def restaurar(self, page_id, data):
        return self.store.restore(page_id, int(data["versao"]))

    def escolher(self, page_id, data):
        return self.store.choose(page_id, str(data["opcao"]))

    def responder(self, page_id, data):
        self.store.answer(page_id, str(data["token"]), data.get("escolha"), data.get("texto"))
        return {"ouvindo": self.store.listening(page_id)}

    def texto(self, page_id, data):
        return self.store.edit_text(page_id, int(data["numero"]), str(data["antes"]), str(data["depois"]))

    def pedir(self, page_id, data):
        number, wishes, target = int(data["numero"]), data.get("pedidos"), data.get("para") or page_id
        if target == page_id:
            self.store.ask(page_id, number, wishes)
        else:
            self.store.hand(page_id, number, wishes, target)
        return {"pedidos": self.store.requests(page_id), "ouvindo": self.store.listening(target)}

    def descartar(self, page_id, data):
        self.store.dismiss(page_id, int(data["numero"]))
        return {"pedidos": self.store.requests(page_id)}

    def devolver(self, page_id, data):
        self.store.reclaim(page_id, int(data["numero"]))

    def reescrever(self, page_id, data):
        self.store.reword(page_id, int(data["numero"]), data["pedido"])
        return {"pedidos": self.store.requests(page_id)}

    def memoria(self, page_id, data):
        self.store.remember(page_id, data)

    def rascunhos(self, page_id, data):
        self.store.keep_drafts(page_id, data)

    def apagar(self, page_id, _):
        self.store.delete(page_id)

    def recuperar(self, page_id, _):
        self.store.recover(page_id)

    def pasta(self, page_id, _):
        open_with_system(self.store.version_dir(page_id))

    def exportar(self, page_id, data):
        path = str(self.export(self.store, page_id, int(data["numero"]), str(data["formato"])))
        self.exported.add(path)
        return {"arquivo": path}

    def mostrar(self, _, data):
        if data["arquivo"] not in self.exported:  # só abre o que esta janela acabou de salvar
            raise NotFound("arquivo desconhecido")
        open_with_system(data["arquivo"])


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    disable_nagle_algorithm = True  # sem isto cada resposta espera ~40 ms pelo ACK atrasado

    def log_message(self, format, *args):
        pass

    @property
    def store(self):
        return self.server.store

    def _send(self, status, body, kind, headers=()):
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        for name, value in headers:
            self.send_header(name, value)
        self.end_headers()
        self.wfile.write(body)

    def _json(self, status, data):
        self._send(status, json.dumps(data, ensure_ascii=False).encode(), "application/json")

    def _route(self, method):
        # Sem isto, um site qualquer poderia apontar o próprio domínio para 127.0.0.1.
        port = self.server.server_port
        if self.headers.get("Host") not in (f"127.0.0.1:{port}", f"localhost:{port}"):
            self.close_connection = True
            return self._json(403, {"erro": "host recusado"})
        parts = unquote(urlsplit(self.path).path).strip("/").split("/")
        try:
            method(parts)
        except NotFound as error:
            self._json(404, {"erro": str(error)})
        except SlateError as error:
            self._json(getattr(error, "status", 400), {"erro": str(error)})
        except (BrokenPipeError, ConnectionResetError):
            self.close_connection = True
        except (OSError, ValueError) as error:  # disco cheio, sem permissão, caminho impossível
            reason = getattr(error, "strerror", None) or str(error)
            self._json(500, {"erro": f"o computador recusou a operação ({reason})"})

    def do_GET(self):
        self._route(self._get)

    def do_POST(self):
        self._route(self._post)

    def _get(self, parts):
        match parts:
            case [""]:
                self._file(WEB / "index.html", [("Content-Security-Policy", SHELL_POLICY)])
            case ["web", *names]:
                self._file(self._inside(WEB, names))
            case ["fonte.woff2"]:
                self._file(FONT)
            case ["a", page_id, version, *names]:
                folder = (
                    self.store.version_dir(page_id, int(version))
                    if version.isdecimal()
                    else self.store.option_dir(page_id, version)
                )
                self._page(folder, f"/a/{page_id}/{version}/", names)
            case ["api", "paginas"]:
                self._json(200, self._overview())
            case ["capa", page_id, number] if self.server.covers and number.isdecimal():
                self.store.folder(page_id)
                path = self.server.covers.path(page_id, int(number))
                self._file(self._inside(path.parent, [path.name]))
            case ["capa", page_id, token, key] if self.server.covers:
                self.store.folder(page_id)
                path = self.server.covers.option_path(page_id, token, key)
                self._file(self._inside(path.parent, [path.name]))
            case ["api", "paginas", page_id, "memoria"]:
                self._json(200, self.store.memory(page_id))
            case ["api", "lixeira"]:
                self._json(200, self.store.trashed())
            case ["api", "eventos"]:
                self._events()
            case _:
                raise NotFound("nada aqui")

    def _overview(self):
        pages, covers = self.store.overview(), self.server.covers
        for place, page in enumerate(pages):
            page["capa"] = bool(covers) and place < MOST_COVERS and covers.ready(page)
            for item in page.get("options", {}).get("items", []):
                item["capa"] = covers.option_ready(page, item["key"]) if covers else None
        return pages

    @staticmethod
    def _inside(folder, names):
        folder = folder.resolve()
        path = folder.joinpath(*names).resolve()
        if not path.is_relative_to(folder) or not path.is_file():
            raise NotFound(f"arquivo não encontrado: {'/'.join(names)}")
        return path

    def _file(self, path, headers=()):
        self._send(200, path.read_bytes(), content_type(path), headers)

    def _page(self, folder, address, names):
        name = "/".join(names)
        if name == FONT_NAME:
            path = FONT
        elif names[:1] == [BRIDGE]:
            path = self._inside(WEB / "ponte", names[1:])
        else:
            path = self._inside(folder, ["index.html"] if name in ("", CLEAN) else names)
        body = path.read_bytes()
        if name in ("", CLEAN):
            body += b"\n" + FONT_STYLE.encode()
        if not name:
            # Na janela a página ganha a ponte (rolagem, campos, apontar); o arquivo publicado não muda.
            body += f"<script>import('./{BRIDGE}/main.js')</script>".encode()
        self._send(
            200,
            body,
            content_type(path),
            [
                (
                    "Content-Security-Policy",
                    PAGE_POLICY.format(origin=f"http://{self.headers['Host']}", address=address),
                ),
                # O sandbox dá origem "null" à página; sem isto fontes e módulos dela não carregam.
                ("Access-Control-Allow-Origin", "null"),
            ],
        )

    def _events(self):
        self.close_connection = True
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        seen, beat = (self.store.signature(), self.store.listeners()), time.monotonic()
        checked, told = beat, False
        self.wfile.write(b"retry: 1000\n\ndata: pronto\n\n")
        while not self.server.stopping.wait(0.2):
            listeners = seen[1]
            if time.monotonic() - checked > 2:  # quem esperava pode ter morrido sem avisar
                checked, listeners = time.monotonic(), self.store.listeners()
                if not told and code_stamp() != self.server.code:
                    told = True
                    self.wfile.write(b"event: programa\ndata: novo\n\n")
            current = (self.store.signature(), listeners)
            if current != seen:
                seen, beat = (current[0], self.store.listeners()), time.monotonic()
                self.wfile.write(b"data: mudou\n\n")
            elif time.monotonic() - beat > 10:
                beat = time.monotonic()
                self.wfile.write(b": vivo\n\n")

    def _post(self, parts):
        length = self.headers.get("Content-Length") or "0"
        if not length.isdecimal() or int(length) > MAX_BODY:
            self.close_connection = True
            return self._json(
                *(
                    (413, {"erro": "pedido grande demais"})
                    if length.isdecimal()
                    else (400, {"erro": "tamanho inválido"})
                )
            )
        raw = self.rfile.read(int(length))
        # Cabeçalho próprio exige preflight, que outra origem não consegue passar.
        if self.headers.get("X-Slate") != "1":
            return self._json(403, {"erro": "origem recusada"})
        match parts:
            case ["api", "paginas", page_id, action]:
                try:
                    data = json.loads(raw or b"{}")
                except ValueError:
                    raise SlateError("pedido malformado") from None
                self._json(200, self.server.actions.run(action, page_id, data))
            case _:
                raise NotFound("nada aqui")


class Server(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, store, port=0, export=None, covers=None):
        super().__init__(("127.0.0.1", port), Handler)
        self.store = store
        self.actions = Actions(store, export)
        self.covers = covers  # quem faz as capas da lista, ou None
        self.stopping = threading.Event()
        self.code = code_stamp()
        self.url = f"http://127.0.0.1:{self.server_port}/"

    def start(self):
        threading.Thread(target=self.serve_forever, daemon=True).start()
        return self

    def handle_error(self, request, client_address):
        if not isinstance(sys.exception(), ConnectionError):  # a janela fechou no meio: normal
            super().handle_error(request, client_address)

    def stop(self):
        self.stopping.set()
        self.shutdown()
        self.server_close()
