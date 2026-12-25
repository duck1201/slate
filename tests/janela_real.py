"""Dirige a janela de verdade com mouse e teclado simulados, num GNOME isolado e sem tela.

Não é um teste: test_window.py roda este arquivo dentro de um dbus-run-session e confere a saída.
Uso: janela_real.py PASTA    (dirige e imprime um JSON)
"""

import base64
import json
import os
import re
import socket
import struct
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import slate

TALL = "<!doctype html><title>{}</title><style>body{{margin:0;height:4000px;background:#0d0d0d;color:#eee}}</style><p id=p>Texto</p>"
INNER = (
    "<!doctype html><title>Interna</title><style>body{margin:0;overflow:hidden}#c{height:100vh;overflow:auto}"
    "</style><div id=c>" + "<p>linha</p>" * 300 + "</div>"
)


SCREENS = """<!doctype html><title>Telas</title><style>body{margin:0;background:#0d0d0d;color:#eee}[hidden]{display:none}
  button,h2{position:fixed;left:40px;width:200px;height:40px;margin:0} #um{top:20px} #dois{top:80px;} h2{top:200px;font-size:30px}</style>
  <button id=um aria-current=page>Um</button><button id=dois>Dois</button><h2 id=a>Primeira</h2><h2 id=b hidden>Segunda</h2>
  <script>dois.onclick = () => { a.hidden = true; b.hidden = false; }</script>"""


class Inspector:
    """Roda JavaScript na janela pelo inspetor remoto do WebKit, que ela já oferece a quem desenvolve."""

    ADDRESS = ("127.0.0.1", 9223)

    def __init__(self):
        with urllib.request.urlopen("http://{}:{}/".format(*self.ADDRESS), timeout=2) as page:
            path = re.search(r"/socket/[\w/]+", page.read().decode())[0]
        self.link, self.count, self.target = socket.create_connection(self.ADDRESS, 5), 0, None
        key = base64.b64encode(os.urandom(16)).decode()
        self.link.sendall(
            f"GET {path} HTTP/1.1\r\nHost: 127.0.0.1\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
            f"Sec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n\r\n".encode()
        )
        self.file = self.link.makefile("rb")
        while self.file.readline().strip():
            pass
        while not self.target:
            message = self.receive()
            if message.get("method") == "Target.targetCreated":
                self.target = message["params"]["targetInfo"]["targetId"]

    def send(self, message):
        raw, mask = json.dumps(message).encode(), os.urandom(4)
        size = bytes([0x80 | len(raw)]) if len(raw) < 126 else b"\xfe" + struct.pack(">H", len(raw))
        self.link.sendall(b"\x81" + size + mask + bytes(byte ^ mask[at % 4] for at, byte in enumerate(raw)))

    def receive(self):
        size = self.file.read(2)[1] & 127
        if size > 125:
            size = struct.unpack(*((">H", self.file.read(2)) if size == 126 else (">Q", self.file.read(8))))[0]
        return json.loads(self.file.read(size))

    def evaluate(self, code):
        self.count += 1
        inner = {"id": self.count, "method": "Runtime.evaluate", "params": {"expression": code, "returnByValue": True}}
        params = {"targetId": self.target, "message": json.dumps(inner)}
        self.send({"id": self.count, "method": "Target.sendMessageToTarget", "params": params})
        while True:
            message = self.receive()
            if message.get("method") == "Target.dispatchMessageFromTarget":
                reply = json.loads(message["params"]["message"])
                if reply.get("id") == self.count:
                    return reply["result"]["result"].get("value")


class Desk:
    """GNOME sem tela, com um mouse e um teclado virtuais."""

    def __init__(self, folder):
        from gi.repository import Gio, GLib

        self.GLib, self.folder = GLib, folder
        self.shell = subprocess.Popen(
            [
                "gnome-shell",
                "--headless",
                "--wayland",
                "--no-x11",
                "--unsafe-mode",
                "--virtual-monitor",
                "1600x1000",
                "--wayland-display",
                "slate-teste",
            ],
            stdout=open(folder / "gnome.log", "w"),
            stderr=subprocess.STDOUT,
        )
        self.bus = Gio.bus_get_sync(Gio.BusType.SESSION)
        self.wait(lambda: self.eval("1") == 1, 40)
        # enquanto o GNOME ainda abre, ele ignora o pedido, e as atividades ficariam por cima engolindo o mouse
        self.wait(lambda: self.eval("Main.layoutManager._startingUp") is False, 40)
        self.eval("Main.overview.hide()")
        self.wait(lambda: self.eval("Main.overview.visible") is False)
        desk = "org.gnome.Mutter.RemoteDesktop"
        self.session = self.call(desk, "/org/gnome/Mutter/RemoteDesktop", desk, "CreateSession")[0]
        self.input("Start")
        self.app = None

    def wait(self, ready, seconds=15):
        limit = time.monotonic() + seconds
        while time.monotonic() < limit:
            try:
                if ready():
                    return
            except self.GLib.Error:
                pass
            time.sleep(0.1)
        raise TimeoutError("o GNOME de teste não respondeu")

    def call(self, name, path, interface, method, args=None):
        return self.bus.call_sync(name, path, interface, method, args, None, 0, 8000, None).unpack()

    def eval(self, code):
        done, text = self.call(
            "org.gnome.Shell", "/org/gnome/Shell", "org.gnome.Shell", "Eval", self.GLib.Variant("(s)", (code,))
        )
        return json.loads(text) if done and text else None

    def input(self, method, kinds=None, *values):
        desk = "org.gnome.Mutter.RemoteDesktop"
        self.call(desk, self.session, desk + ".Session", method, self.GLib.Variant(kinds, values) if kinds else None)

    def open(self, root, page_id):
        env = {**os.environ, "WAYLAND_DISPLAY": "slate-teste", "GDK_BACKEND": "wayland", "SLATE_DIR": str(root)}
        env["WEBKIT_INSPECTOR_HTTP_SERVER"] = "{}:{}".format(*Inspector.ADDRESS)
        env.pop("DISPLAY", None)
        self.env, self.inspector = env, None
        self.app = subprocess.Popen(
            [slate.PROGRAM, "janela", page_id],
            env=env,
            stdout=open(self.folder / "janela.log", "w"),
            stderr=subprocess.STDOUT,
        )
        self.wait(lambda: self.js("return typeof shown === 'function' && Boolean(shown('slot'))") is True, 30)
        self.left, self.top = self.eval(
            "(()=>{const r=global.get_window_actors()[0].meta_window.get_frame_rect();return [r.x,r.y]})()"
        )
        time.sleep(0.5)

    def js(self, code, seconds=8):
        """O corpo de uma função assíncrona. None quando não deu tempo ou a janela ainda não está de pé."""
        limit = time.monotonic() + seconds
        try:
            self.inspector = self.inspector or Inspector()
            self.inspector.evaluate(
                "globalThis.resposta = undefined; (async () => { " + code + " })()"
                ".then(v => { resposta = [v ?? null]; }, e => { resposta = ['ERRO ' + e]; }); 1"
            )
            while time.monotonic() < limit:
                answer = self.inspector.evaluate("JSON.stringify(globalThis.resposta ?? null)")
                if answer and answer != "null":
                    return json.loads(answer)[0]
                time.sleep(0.01)
        except (OSError, TypeError, KeyError, ValueError):
            self.inspector = None
        return None

    def point(self, x, y):
        for _ in range(5):
            now_x, now_y, _ = self.eval("global.get_pointer()")
            self.input("NotifyPointerMotionRelative", "(dd)", float(self.left + x - now_x), float(self.top + y - now_y))
            time.sleep(0.04)

    def click(self):
        for down in (True, False):
            self.input("NotifyPointerButton", "(ib)", 0x110, down)
            time.sleep(0.05)

    def wheel(self, steps=5):
        for _ in range(steps):
            self.input("NotifyPointerAxisDiscrete", "(ui)", 0, 1)
            time.sleep(0.05)
        time.sleep(0.6)

    def close(self):
        for process in (self.app, self.shell):
            if process:
                process.terminate()
                try:
                    process.wait(5)
                except subprocess.TimeoutExpired:
                    process.kill()


def drive(folder):
    store, source, results = slate.Store(folder / "acervo"), folder / "p.html", {}

    def publish(title, html, **extra):
        source.write_text(html, "utf-8")
        return store.publish(source, title=title, **extra)[0]

    def update(page_id):
        publish("Alta", TALL.format("Alta"), page_id=page_id, base=store.get(page_id)["live"])
        time.sleep(1.4)

    for number in range(28):
        publish(f"Página {number}", "<p>x</p>")
    inner = publish("Interna", INNER)["id"]
    page_id = publish("Alta", TALL.format("Alta"))["id"]
    for _ in range(18):
        publish("Alta", TALL.format("Alta"), page_id=page_id, base=store.get(page_id)["live"])
    desk = Desk(folder)
    try:
        desk.open(store.root, page_id)

        def frame(pick):
            return (
                f"const e = await askFrame({pick}, {{tipo: 'estado?'}}, 'estado');"
                "return e ? Math.max(e.y, ...e.rolados.map(r => r.y)) : -1"
            )

        main = frame("shown('slot')")

        def rolls(name, read=main, x=900, y=500):
            desk.point(x, y)
            before = desk.js(read)
            desk.wheel()
            results[name] = [before, desk.js(read)]

        def reset():
            desk.js(f"location.hash = '{inner}'")
            time.sleep(0.7)
            desk.js(f"location.hash = '{page_id}'")
            time.sleep(0.9)

        rolls("página")
        update(page_id)
        rolls("depois de atualizar ao vivo")
        reset()
        desk.js("shortcut('recarregar')")
        time.sleep(1)
        rolls("depois de recarregar")
        reset()
        desk.js("shortcut('pedir')")
        rolls("apontando")
        desk.click()
        time.sleep(0.5)
        rolls("com a caixa aberta", x=1200, y=700)
        desk.js("startDrawing()")
        desk.point(700, 300)
        desk.click()
        rolls("desenhando")
        results["traço acompanha a página"] = [
            0,
            desk.js("return Math.round(300 - 44 - document.querySelector('#ink path').getBoundingClientRect().top)"),
        ]
        # riscar com o mouse e, sem clicar em nada, escrever com o teclado na mesma caixa
        desk.point(700, 420)
        desk.input("NotifyPointerButton", "(ib)", 0x110, True)
        desk.point(820, 470)
        desk.input("NotifyPointerButton", "(ib)", 0x110, False)
        shift = 0xFFE1  # o GNOME só cria o teclado virtual na primeira tecla, e ela se perde
        for key in (shift, ord("o"), ord("i")):
            for down in (True, False):
                desk.input("NotifyKeyboardKeysym", "(ub)", key, down)
                time.sleep(0.05)
        time.sleep(0.4)
        both = desk.js(
            "return document.getElementById('wish').value === 'oi' && !document.getElementById('composer').hidden"
            " && document.querySelectorAll('#ink path').length === 2"
        )
        results["desenhar e escrever no mesmo pedido"] = [0, 100 if both else 0]
        desk.js("stopDrawing(); stopAsking()")
        reset()
        rolls("lista", "return document.getElementById('list').scrollTop", 130, 500)
        desk.js("document.getElementById('version').click()")
        rolls("menu de versões", "return document.getElementById('menu').scrollTop", 460, 200)
        desk.js("closeMenu(); compare(2)")
        time.sleep(0.9)
        rolls("comparação", frame("shown('old-slot')"), 500, 500)
        desk.js("compare(current().live)")
        desk.js(f"location.hash = '{inner}'")
        time.sleep(0.9)
        rolls("rolagem de dentro da página")
        desk.js(f"location.hash = '{page_id}'")
        time.sleep(0.9)
        source.write_text(TALL.format("Alta"), "utf-8")
        store.offer([source] * 3, page_id=page_id, base=store.get(page_id)["live"])
        time.sleep(1.5)
        rolls("opções", frame("document.querySelector('.option iframe')"), 420, 500)
        # cada opção rola na primeira vez que é vista, e a de antes continua rolando na volta
        for turn, letter in (("", "b"), ("", "c"), (", de volta", "a"), (", de volta", "b")):
            spot = f"const r = document.querySelector('.thumb[data-key={letter}] .mini').getBoundingClientRect();"
            desk.point(*desk.js(spot + "return [r.x + r.width / 2, r.y + r.height / 2]"))
            desk.click()
            time.sleep(0.9)
            rolls(f"opção {letter}{turn}", frame("document.querySelector('.option.near iframe')"), 420, 500)
        # marcar em duas telas com Ctrl e enviar um pedido só, com uma foto de cada
        screens = publish("Telas", SCREENS)["id"]
        time.sleep(0.6)
        desk.js(f"await visit('{screens}')")
        time.sleep(1)
        left, top = desk.js("const r = document.getElementById('stage').getBoundingClientRect(); return [r.x, r.y]")

        def press(x, y, ctrl=False):
            desk.point(left + x, top + y)
            if ctrl:
                desk.input("NotifyKeyboardKeysym", "(ub)", 0xFFE3, True)
                time.sleep(0.1)
            desk.click()
            if ctrl:
                desk.input("NotifyKeyboardKeysym", "(ub)", 0xFFE3, False)
            time.sleep(0.5)

        desk.js("shortcut('pedir')")
        time.sleep(0.3)
        press(100, 220, ctrl=True)
        press(100, 100)
        press(100, 220, ctrl=True)
        desk.js("document.getElementById('hint-done').click()")
        time.sleep(0.4)
        desk.js("document.getElementById('wish').value = 'juntas'; document.getElementById('composer').requestSubmit()")
        time.sleep(1.5)
        sent = store.requests(screens)
        photos = {path.read_bytes() for path in store.photos(screens, sent[0])} if sent else set()
        results["uma foto por tela"] = [0, 100 if len(photos) == 2 and len(sent[0]["mais"]) == 1 else len(photos)]
        window = "global.get_window_actors()[0].meta_window"
        frame_now = f"(()=>{{const r={window}.get_frame_rect();return [r.x,r.y,r.width,r.height]}})()"
        big = f"{window}.is_maximized ? {window}.is_maximized() : {window}.get_maximized() === 3"

        def good(name, fine):
            return results.update({name: [0, 100 if fine else 0]})

        def key(*names):
            for down in (True, False):
                for name in names if down else reversed(names):
                    desk.input("NotifyKeyboardKeysym", "(ub)", name, down)
                    time.sleep(0.05)
            time.sleep(0.8)

        # a barra do HTML é a da janela: arrastar move, dois cliques maximizam, um clique não faz nada
        x, y, wide, _ = desk.eval(frame_now)
        desk.point(700, 20)
        desk.click()
        good("um clique na barra não move", desk.eval(frame_now)[:2] == [x, y])
        time.sleep(0.6)
        desk.input("NotifyPointerButton", "(ib)", 0x110, True)
        for _ in range(12):
            desk.input("NotifyPointerMotionRelative", "(dd)", 8.0, 5.0)
            time.sleep(0.04)
        desk.input("NotifyPointerButton", "(ib)", 0x110, False)
        time.sleep(0.5)
        moved = desk.eval(frame_now)
        good("arrastar a barra move a janela", moved[0] > x + 40 and moved[1] > y + 25)
        desk.left, desk.top = moved[:2]
        desk.point(700, 20)
        desk.click()
        desk.click()
        time.sleep(1)
        good("dois cliques maximizam", desk.eval(big))
        desk.left, desk.top = desk.eval(frame_now)[:2]
        desk.point(700, 20)
        desk.click()
        desk.click()
        time.sleep(1)
        good("dois cliques de novo restauram", not desk.eval(big) and desk.eval(frame_now)[2] == wide)
        # tela cheia pelo teclado, com o foco dentro da página
        only = "return document.body.classList.contains('only')"
        key(0xFFC8)
        good("F11 enche a tela", desk.eval(f"{window}.fullscreen") and desk.js(only))
        key(0xFF1B)
        good("Esc sai da tela cheia", not desk.eval(f"{window}.fullscreen") and not desk.js(only))

        # a segunda chamada fala com a janela que já existe
        def command(*args):
            return subprocess.run([slate.PROGRAM, *args], env=desk.env, timeout=20).returncode

        good("chamada quieta não troca a página", command("janela", page_id, "--avisar") == 0)
        time.sleep(0.5)
        good("quem lê continua onde estava", desk.js("return currentId()") == screens)
        good("abrir troca a página", command("janela", page_id) == 0)
        time.sleep(1)
        good(
            "e é a mesma janela",
            desk.js("return currentId()") == page_id and desk.eval("global.get_window_actors().length") == 1,
        )
        # fechar guarda o estado, e o programa termina
        desk.js("shortcut('lista')")
        time.sleep(0.5)
        key(0xFFE3, ord("w"))
        good("Ctrl W fecha", desk.app.wait(8) == 0)
        state = json.loads((store.root / ".janela.json").read_text("utf-8"))
        good(
            "lembra a lista e o tamanho",
            (state["lista"], state["largura"], state["maximizada"]) == (False, wide, False),
        )
        good("não deixa a porta aberta", not (store.root / ".janela.porta").exists())
    finally:
        desk.close()
    print("RESULTADO " + json.dumps(results, ensure_ascii=False))


if __name__ == "__main__":
    drive(Path(sys.argv[1]))
