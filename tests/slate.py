"""O programa visto pelos testes: os mesmos nomes de quando ele era em Python, agora falando com o executável.

Nada daqui repete regra do Slate. Publicar, pedir e responder passam pelos comandos e pelo servidor de verdade;
ler é abrir os arquivos do acervo. O executável vem de SLATE_BIN ou de target/debug/slate.
"""

import contextlib
import fcntl
import http.client
import json
import os
import re
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

HOME = Path(__file__).resolve().parent.parent
PROGRAM = Path(os.environ.get("SLATE_BIN") or HOME / "target/debug/slate").resolve()
WEB = HOME / "web"
MAX_MEMORY = 256 * 1024
os.environ.setdefault("SLATE_LANG", "pt")


class SlateError(Exception):
    pass


class NotFound(SlateError):
    pass


class Conflict(SlateError):
    pass


class NotEditable(SlateError):
    pass


BY_STATUS = {404: NotFound, 409: Conflict, 422: NotEditable}
LOST = re.compile(r"não existe|id inválido|não tem a|não encontrei")


def run(root, *args):
    return subprocess.run(
        [PROGRAM, *map(str, args)],
        env={**os.environ, **({"SLATE_DIR": str(root)} if root else {})},
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
    )


def main(args):
    """Como no terminal, escrevendo na saída deste processo para o teste poder ler."""
    done = run(None, *args)
    sys.stdout.write(done.stdout)
    sys.stderr.write(done.stderr)
    return done.returncode


def read(path, default):
    try:
        return json.loads(path.read_text("utf-8"))
    except FileNotFoundError:
        return default
    except ValueError:
        raise SlateError(f"arquivo estragado: {path}") from None


class Store:
    def __init__(self, root):
        self.root, self._server = Path(root).resolve(), None
        self.root.mkdir(parents=True, exist_ok=True)

    # pelos comandos

    def _run(self, *args):
        done = run(self.root, *args)
        if done.returncode:
            text = done.stderr.strip().removeprefix("erro: ")
            kind = Conflict if done.returncode == 3 else NotFound if LOST.search(text) else SlateError
            raise kind(text)
        return done.stdout

    def _published(self, out):
        lines = out.splitlines()
        warnings = [line.removeprefix("aviso: ") for line in lines if line.startswith("aviso: ")]
        return self.get(lines[0].removeprefix("id: ")), warnings

    @staticmethod
    def _details(title=None, page_id=None, base=None, project=None, done=()):
        args = ["--sem-abrir", "--projeto", project or ""]
        args += ["--titulo", title] if title else []
        args += ["--id", page_id] if page_id else []
        args += ["--base", base] if base is not None else []
        return args + (["--atende", *done] if done else [])

    def publish(self, source, note=None, **details):
        return self._published(self._run("publicar", source, "--nota", note or "", *self._details(**details)))

    def offer(self, sources, notes=(), **details):
        notes = [part for note in notes for part in ("--nota", note)]
        return self._published(self._run("opcoes", *sources, *notes, *self._details(**details)))

    def question(self, page_id, text, answers, styles=(), where=""):
        answers = [part for answer in answers for part in ("--resposta", answer)]
        styles = [part for style in styles for part in ("--css", style)]
        self._run("perguntar", page_id, text, *answers, *styles, "--onde", where, "--sem-abrir")
        return self.get(page_id)

    def finish(self, page_id, numbers):
        self._run("feito", page_id, *numbers)

    def delete(self, page_id):
        self._run("apagar", page_id)

    def recover(self, page_id):
        self._run("recuperar", page_id)

    # pelo servidor

    def _ask(self, method, path, data=None):
        if not self._server:
            self._server = Backend(self.root)
        link = http.client.HTTPConnection("127.0.0.1", self._server.port, timeout=70)
        with contextlib.closing(link):
            link.request(method, path, json.dumps(data), {"X-Slate": "1"})
            reply = link.getresponse()
            body = json.loads(reply.read())
        if reply.status != 200:
            raise BY_STATUS.get(reply.status, SlateError)(body["erro"])
        return body

    def _act(self, page_id, action, **data):
        return self._ask("POST", f"/api/paginas/{page_id}/{action}", data)

    def trash(self):
        return self._ask("GET", "/api/lixeira")

    def erase(self, page_id):
        self._act(page_id, "eliminar")

    def restore(self, page_id, number):
        return self._act(page_id, "restaurar", versao=number)

    def choose(self, page_id, key):
        return self._act(page_id, "escolher", opcao=key)

    def edit_text(self, page_id, number, before, after):
        return self._act(page_id, "texto", numero=number, antes=before, depois=after)

    def answer(self, page_id, token, choice=None, text=""):
        self._act(page_id, "responder", token=token, escolha=choice, texto=text)

    def ask(self, page_id, number, wishes):
        return self._act(page_id, "pedir", numero=number, pedidos=wishes)["pedidos"]

    def hand(self, source_id, number, wishes, target_id):
        self._act(source_id, "pedir", numero=number, pedidos=wishes, para=target_id)

    def dismiss(self, page_id, number):
        self._act(page_id, "descartar", numero=number)

    def reword(self, page_id, number, text):
        self._act(page_id, "reescrever", numero=number, pedido=text)

    def remember(self, page_id, data):
        self._act(page_id, "memoria", **data)

    def overview(self):
        return self._ask("GET", "/api/paginas")

    def list(self):
        return self.overview()

    # pelos arquivos do acervo

    def get(self, page_id):
        self._run("ver", page_id)  # quem confere o id e o arquivo é o programa
        return read(self.root / page_id / "meta.json", None)

    def version_dir(self, page_id, number=None):
        return self.root / page_id / f"v{number or self.get(page_id)['live']}"

    def option_dir(self, page_id, key):
        return self.root / page_id / "opcoes" / key

    def requests(self, page_id):
        items = read(self.root / page_id / "pedidos.json", [])
        return [item for item in items if item["estado"] != "descartado"]

    def take_requests(self, page_id, only_new=True):
        """O que o comando entrega. Ele sempre mostra todos os abertos; os novos são os que ninguém tinha lido."""
        fresh = {item["n"] for item in self.requests(page_id) if item["estado"] == "novo"}
        out = self._run("pedidos", page_id)
        shown = {int(number) for number in re.findall(r"^PEDIDO (\d+):", out, re.M)}
        items = [
            item for item in self.requests(page_id) if item["n"] in shown or (item.get("tipo") and item["n"] in fresh)
        ]
        return [item for item in items if not only_new or item["n"] in fresh]

    def photo_path(self, page_id, number, place=1):
        return self.root / page_id / "fotos" / (f"{number}.png" if place == 1 else f"{number}-{place}.png")

    def photos(self, page_id, item):
        return [self.photo_path(page_id, item["n"], place) for place in range(1, item["fotos"] + 1)]

    def memory(self, page_id):
        return read(self.root / page_id / "memoria.json", {})

    def drafts(self, page_id):
        return read(self.root / page_id / "rascunhos.json", [])

    def _write_meta(self, folder, page):
        """Muda a data de uma página para o teste: o programa não tem, nem deve ter, como fazer isso."""
        (folder / "meta.json").write_text(json.dumps(page), "utf-8")
        self.touch()

    def touch(self):
        (self.root / ".marca").write_text(os.urandom(8).hex(), "utf-8")

    # uma sessão de mentira esperando, com a mesma trava da de verdade

    def listening(self, page_id):
        try:
            with open(self.root / page_id / ".ouvindo") as handle:
                fcntl.flock(handle, fcntl.LOCK_SH | fcntl.LOCK_NB)
        except BlockingIOError:
            return True
        except OSError:
            pass
        return False

    @contextlib.contextmanager
    def listen(self, page_id):
        with open(self.root / page_id / ".ouvindo", "w") as handle:
            fcntl.flock(handle, fcntl.LOCK_EX)
            self.touch()
            yield


class Backend:
    """Um 'slate servir' que some junto com o teste."""

    def __init__(self, root, *extra):
        self.process = subprocess.Popen(
            [PROGRAM, "servir", *extra],
            env={**os.environ, "SLATE_DIR": str(root)},
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            text=True,
        )
        self.url = self.process.stdout.readline().strip()
        self.port = int(self.url.rstrip("/").rsplit(":", 1)[1])

    def stop(self):
        self.process.kill()
        self.process.wait()
        self.process.stdout.close()

    def __del__(self):
        with contextlib.suppress(Exception):
            self.stop()


class Covers:
    """As imagens pequenas, desenhadas na hora em que o teste quer e guardadas onde o programa procura."""

    def __init__(self, store):
        self.store, self.folder = store, store.root / ".capas"
        self.folder.mkdir(exist_ok=True)

    def path(self, page_id, number):
        return self.folder / f"{page_id}-{number}.png"

    def option_path(self, page_id, token, key):
        return self.folder / f"{page_id}-{token}{key}.png"

    def _draw(self, page_id, what, target, look):
        draft = target.with_name(f".{target.name}")
        self.store._run("desenhar", page_id, what, draft, "--feitio", look)
        draft.replace(target)
        self.store.touch()

    def make(self, page_id, number):
        self._draw(page_id, number, self.path(page_id, number), "capa")

    def make_option(self, page_id, token, key):
        self._draw(page_id, key, self.option_path(page_id, token, key), "miniatura")


class Handler:
    """Trocar _page num teste atrasa a entrega de uma página, sem tocar no programa."""

    @staticmethod
    def _page(relay, folder, address, names):
        relay.forward()


class Actions:
    """Trocar responder num teste atrasa a resposta do servidor depois de a ação já ter valido."""

    @staticmethod
    def responder(relay, page_id, data):
        relay.forward()


ORIGINAL = (Handler._page, Actions.responder)


class Relay(BaseHTTPRequestHandler):
    """Fica entre a interface e o programa. Só entra em cena quando um teste quer atrasar algo."""

    protocol_version = "HTTP/1.1"
    disable_nagle_algorithm = True

    def log_message(self, *_):
        pass

    def do_GET(self):
        self.body = None
        parts = self.path.split("/")
        if parts[1] == "a":
            Handler._page(self, None, "/".join(parts[:4]) + "/", [part for part in parts[4:] if part])
        else:
            self.forward()

    def do_POST(self):
        self.body = self.rfile.read(int(self.headers["Content-Length"] or 0))
        parts = self.path.split("/")
        if parts[-1] == "responder":
            Actions.responder(self, parts[-2], json.loads(self.body))
        else:
            self.forward()

    def forward(self):
        mine, other = self.server.server_port, self.server.backend.port
        headers = {**self.headers, "Host": f"127.0.0.1:{other}"}
        link = http.client.HTTPConnection("127.0.0.1", other, timeout=70)
        with contextlib.closing(link), contextlib.suppress(ConnectionError):
            link.request(self.command, self.path, self.body, headers)
            reply = link.getresponse()
            if self.path == "/api/eventos":
                return self.stream(reply)
            body = reply.read()
            self.send_response(reply.status)
            for name, value in reply.getheaders():
                self.send_header(name, value.replace(f":{other}", f":{mine}"))
            self.end_headers()
            # quem trocou 'responder' quer dormir antes de a resposta sair: o corpo espera o fim da ação
            self.late = body
            if self.command == "GET":
                self.finish_late()

    def finish_late(self):
        body, self.late = getattr(self, "late", None), None
        if body is not None:
            self.wfile.write(body)

    def handle_one_request(self):
        super().handle_one_request()
        with contextlib.suppress(ConnectionError, ValueError):
            self.finish_late()

    def stream(self, reply):
        self.close_connection = True
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.end_headers()
        while line := reply.readline():
            self.wfile.write(line)
            self.wfile.flush()


class Server:
    def __init__(self, store):
        self.store, self.backend, self.relay, self._covers = store, None, None, None

    def start(self):
        self.backend = Backend(self.store.root)
        return self

    @property
    def server_port(self):
        if (Handler._page, Actions.responder) == ORIGINAL:
            return self.backend.port
        if not self.relay:
            self.relay = ThreadingHTTPServer(("127.0.0.1", 0), Relay)
            self.relay.daemon_threads, self.relay.backend = True, self.backend
            threading.Thread(target=self.relay.serve_forever, daemon=True).start()
        return self.relay.server_port

    @property
    def url(self):
        return f"http://127.0.0.1:{self.server_port}/"

    @property
    def covers(self):
        return self._covers

    @covers.setter
    def covers(self, covers):
        self._covers = covers
        self.backend.stop()
        self.backend = Backend(self.store.root, "--capas")

    @property
    def code(self):
        return PROGRAM.stat().st_mtime_ns

    @code.setter
    def code(self, _):
        """O arquivo do programa muda com a janela aberta."""
        time.sleep(0.3)  # a janela precisa ter visto o de antes
        os.utime(PROGRAM)

    def stop(self):
        if self.relay:
            self.relay.shutdown()
            self.relay.server_close()
        self.backend.stop()
