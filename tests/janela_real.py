"""Dirige a janela de verdade com mouse e teclado simulados, num GNOME isolado e sem tela.

Não é um teste: test_window.py roda este arquivo dentro de um dbus-run-session e confere a saída.
Uso: janela_real.py PASTA [vida]    (dirige e imprime um JSON)
"""

import base64
import json
import os
import re
import shutil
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

TALL = "<!doctype html><title>{}</title><style>body{{margin:0;height:9000px;background:#0d0d0d;color:#eee}}</style><p id=p>Texto</p>"
INNER = (
    "<!doctype html><title>Interna</title><style>body{margin:0;overflow:hidden}#c{height:100vh;overflow:auto}"
    "</style><div id=c>" + "<p>linha</p>" * 300 + "</div>"
)


SCREENS = """<!doctype html><title>Telas</title><style>body{margin:0;background:#0d0d0d;color:#eee}[hidden]{display:none}
  button,h2{position:fixed;left:40px;width:200px;height:40px;margin:0} #um{top:20px} #dois{top:80px;} h2{top:200px;font-size:30px}</style>
  <button id=um aria-current=page>Um</button><button id=dois>Dois</button><h2 id=a>Primeira</h2><h2 id=b hidden>Segunda</h2>
  <script>dois.onclick = () => { a.hidden = true; b.hidden = false; }</script>"""


# o link se clica sozinho ao abrir: sem gesto da pessoa, não pode ir a lugar nenhum
OUTSIDE = """<!doctype html><html data-memoria><title>Saídas</title><style>body{margin:0;background:#0d0d0d}
  a,input,button{position:absolute;left:40px;width:200px;height:40px;margin:0}</style>
  <a id=fora style="top:20px" href="https://exemplo.invalid/fora" target=_blank>Fora</a>
  <button id=baixa style="top:80px">Baixar</button>
  <input id=campo style="top:140px"><button style="top:200px">Sair do campo</button>
  <script>
  const salva = nome => { const a = document.createElement('a'); a.href = URL.createObjectURL(new Blob(['a,b']));
    a.download = nome; a.click(); URL.revokeObjectURL(a.href); };
  fora.click(); salva('sozinho.csv'); baixa.onclick = () => salva('dados.csv')</script>"""


def typed(store, page_id):
    fields = store.memory(page_id).get("campos", [])
    return next((field["valor"] for field in fields if field["onde"] == "#campo"), None)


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

    def __init__(self, folder, x11=False, monitor="1600x1000"):
        from gi.repository import Gio, GLib

        self.GLib, self.folder = GLib, folder
        # um xdg-open que só anota, e o Slate no menu: o GNOME só deixa vir para a frente quem ele conhece
        home, self.home, self.opened = folder / "casa", folder / "casa", folder / "abertos"
        (home / "bin").mkdir(parents=True)
        (home / "Downloads").mkdir()
        (home / "bin/xdg-open").write_text(f'#!/bin/sh\necho "$1" >> "{self.opened}"\n', "utf-8")
        (home / "bin/xdg-open").chmod(0o755)
        subprocess.run(
            [slate.PROGRAM, "instalar"], env={**os.environ, "HOME": str(home)}, check=True, capture_output=True
        )
        self.shell = subprocess.Popen(
            [
                "gnome-shell",
                "--headless",
                "--wayland",
                *([] if x11 else ["--no-x11"]),
                "--unsafe-mode",
                "--virtual-monitor",
                monitor,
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
        self.eval(  # teclado com acentos
            "new imports.gi.Gio.Settings({schema_id: 'org.gnome.desktop.input-sources'})"
            ".set_value('sources', new imports.gi.GLib.Variant('a(ss)', [['xkb', 'us+intl']])); 1"
        )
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
        self.program = shutil.copy(slate.PROGRAM, self.folder / "slate")
        env.update(HOME=str(self.home), PATH=f"{self.home}/bin:{os.environ['PATH']}")
        self.env, self.inspector = env, None
        self.app = subprocess.Popen(
            [self.program, "janela", page_id],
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
        except (OSError, TypeError, KeyError, ValueError, IndexError):  # a janela pode fechar no meio da resposta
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

    def double_click(self):
        """O mouse virtual não promete o ritmo: com a máquina cheia, dois cliques saem longe demais para o sistema juntar.
        Quem diz o intervalo é a janela, que os recebeu. Fora do prazo não houve clique duplo, e o gesto é refeito."""
        limit = 400  # ms: o padrão do GNOME
        self.js(
            "globalThis.apertos = []; globalThis.ouvindo ??= (addEventListener('pointerdown', "
            "event => apertos.push(event.timeStamp), true), true)"
        )
        for _ in range(10):
            self.js("apertos.length = 0")
            self.click()
            self.click()
            time.sleep(1)
            times = self.js("return apertos")
            if times and len(times) == 2 and times[1] - times[0] < limit:
                return
        raise TimeoutError(f"nenhum clique duplo saiu em menos de {limit} ms")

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
        # um passo da roda anda o mesmo que nos navegadores, com a janela baixa ou alta
        steps, resize = [], "global.get_window_actors()[0].meta_window.%smaximize(3)"
        for kind in ("", "un"):
            before = desk.js(main)
            desk.wheel(1)
            steps.append(desk.js(main) - before)
            desk.eval(resize % kind)
            time.sleep(1)
        results["um passo da roda anda 120 px"] = [0, 100 if all(115 <= step <= 125 for step in steps) else steps[0] - 100]
        update(page_id)
        rolls("depois de atualizar ao vivo")
        reset()
        rolls("de volta a uma página guardada")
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
        # mandar a página inteira para outra sessão leva a foto da tela que a pessoa estava vendo
        seen, target = (
            desk.js("return currentId()"),
            next(p["id"] for p in store.list() if p["id"] != desk.js("return currentId()")),
        )
        desk.js("document.getElementById('more').click()")
        press_item = "[...document.querySelectorAll('#menu button')].find(b => b.textContent.startsWith('%s')).click()"
        desk.js(press_item % "Mandar para outra")
        title = next(p["title"] for p in store.list() if p["id"] == target)
        desk.js(press_item % title[:30])
        desk.js(
            "document.querySelector('#menu textarea').value = 'usa essa tela'; document.querySelector('#menu > button').click()"
        )
        time.sleep(1.5)
        handed = [item for item in store.requests(target) if item.get("origem", {}).get("id") == seen]
        results["mandar a página leva a foto da tela"] = [0, 100 if [item["fotos"] for item in handed] == [1] else 0]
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
        desk.double_click()
        good("dois cliques maximizam", desk.eval(big))
        desk.left, desk.top = desk.eval(frame_now)[:2]
        desk.point(700, 20)
        desk.double_click()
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
        # o que sai da janela: link para fora, arquivo baixado, aviso do sistema
        outside = publish("Saídas", OUTSIDE)["id"]
        desk.js(f"await visit('{outside}')")
        time.sleep(1.2)
        desk.left, desk.top = desk.eval(frame_now)[:2]
        left, top = desk.js("const r = document.getElementById('stage').getBoundingClientRect(); return [r.x, r.y]")
        good("a página não abre link sozinha", not desk.opened.exists())
        press(100, 40)
        time.sleep(1)
        opened = desk.opened.read_text("utf-8").split() if desk.opened.exists() else []
        good("link clicado vai para o navegador", opened == ["https://exemplo.invalid/fora"])
        good("e a janela continua na página", desk.js("return currentId()") == outside)
        press(100, 100)
        time.sleep(1.5)
        saved = desk.home / "Downloads/dados.csv"
        good("download cai na pasta certa", saved.exists() and saved.read_text("utf-8") == "a,b")
        good(
            "e a pessoa fica sabendo",
            desk.js("return document.getElementById('toast-text').textContent") == "dados.csv salvo em Downloads",
        )
        good("a página não baixa nada sozinha", not (desk.home / "Downloads/sozinho.csv").exists())
        press(100, 160)
        for name in (0xFE51, ord("a")):  # acento morto e a letra
            key(name)
        press(100, 220)
        good("acento funciona", desk.js("return document.title") == "Saídas" and typed(store, outside) == "á")
        notices = "Main.messageTray.getSources().flatMap(source => source.notifications)"
        desk.eval(f"{window}.minimize()")
        time.sleep(1)
        update(page_id)
        time.sleep(1)
        good("aviso do sistema com a janela escondida", desk.eval(f"{notices}.some(one => one.title === 'Alta')"))
        banner = "(()=>{const b=Main.messageTray._banner; if(!b) return null; const [x,y]=b.get_transformed_position(); return [x+b.width/2,y+b.height/2]})()"
        desk.wait(lambda: desk.eval(banner), 10)
        time.sleep(0.5)
        desk.left = desk.top = 0
        desk.point(*desk.eval(banner))
        desk.click()
        time.sleep(1.5)
        good(
            "clicar no aviso traz a página",
            desk.js("return currentId()") == page_id and not desk.eval(f"{window}.minimized"),
        )
        # o programa muda com a janela aberta: ela avisa e volta já no novo, na mesma página
        os.utime(desk.program)
        button = "document.getElementById('toast-act')"
        desk.wait(
            lambda: desk.js(f"return !document.getElementById('toast').hidden && {button}.textContent") == "Reabrir", 10
        )
        before = desk.js("return performance.timeOrigin")
        desk.js(f"{button}.click()")
        time.sleep(1)
        desk.inspector = None
        desk.wait(lambda: desk.js("return Boolean(shown('slot'))") is True, 20)
        again = desk.js("return performance.timeOrigin") != before
        good("reabre na mesma página", again and desk.js("return currentId()") == page_id and desk.app.poll() is None)
        time.sleep(1)
        wide = desk.eval(frame_now)[2]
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


ALONE = """<!doctype html><title>Sozinha</title><style>body{margin:0;background:#0d0d0d}
  button{position:absolute;left:40px;top:80px;width:200px;height:40px}</style><button id=b>Baixar</button><script>
  const faz = (nome, clica) => { const a = document.createElement('a'); a.download = nome;
    a.href = URL.createObjectURL(new Blob(['x'])); clica(a); };
  setTimeout(() => faz('sozinho.csv', a => a.click()), 700);
  b.onclick = () => faz('evento.csv', a => a.dispatchEvent(new MouseEvent('click')))</script>"""


def live(folder):
    """Nascer, morrer e voltar: o que acontece nas beiradas da vida da janela."""
    store, source, results = slate.Store(folder / "acervo"), folder / "p.html", {}

    def publish(title, html):
        source.write_text(html, "utf-8")
        return store.publish(source, title=title)[0]["id"]

    def good(name, fine):
        results[name] = [0, 100 if fine else 0]

    first, second, alone = publish("Um", TALL.format("Um")), publish("Dois", TALL.format("Dois")), publish("Só", ALONE)
    desk = Desk(folder, x11=True)
    window = "global.get_window_actors()[0]?.meta_window"
    where = f"(()=>{{const w={window}; if (!w) return null; const r=w.get_frame_rect(); return [r.x,r.y,r.width,r.height]}})()"

    def state(key):
        saved = store.root / ".janela.json"
        return json.loads(saved.read_text("utf-8"))[key] if saved.exists() else None

    def spawn(*args):
        return subprocess.Popen([desk.program, "janela", *args], env=desk.env, stderr=subprocess.DEVNULL)

    def ready():
        desk.inspector = None
        desk.wait(lambda: desk.js("return Boolean(shown('slot'))") is True, 20)
        time.sleep(0.4)
        desk.left, desk.top = desk.eval(where)[:2]

    def leave():
        desk.app.terminate()
        return desk.app.wait(8)

    twice = "document.getElementById('bar').dispatchEvent(new MouseEvent('dblclick', {bubbles: true}))"
    try:
        desk.open(store.root, first)
        # esconder a lista e o sistema encerrar a janela: ela volta como estava
        desk.js("shortcut('lista')")
        time.sleep(0.4)
        good("encerrada pelo sistema, sai em ordem", leave() == 0 and not (store.root / ".janela.porta").exists())
        good("e guarda a lista escondida", state("lista") is False)
        # chamada enquanto a janela ainda nasce
        for wait in (0.08, 0.15, 0.25):
            desk.app = spawn(first)
            time.sleep(wait)
            spawn(second).wait(20)
            time.sleep(1)
            ready()
            good(f"chamada {wait} s depois de nascer não se perde", desk.js("return currentId()") == second)
            # e enquanto ela ainda morre: a nova assume o lugar
            desk.app.terminate()
            after = spawn(first, "--avisar")
            desk.app.wait(8)
            desk.app = after
            time.sleep(0.5)
            ready()
            good(f"chamada {wait} s depois de nascer, ao fechar, abre outra", desk.js("return currentId()") == first)
            leave()
        # trocar o idioma refaz a tela, e nada do que a pessoa arrumou se desfaz
        desk.app = spawn(alone)
        ready()
        good("lista segue escondida", desk.js("return document.body.classList.contains('closed')"))
        desk.js("shortcut('cheia')")
        time.sleep(1)
        desk.js("document.querySelector('#language [value=en]').click()")
        time.sleep(1.5)
        ready()
        kept = desk.js("return ['closed', 'only'].every(name => document.body.classList.contains(name))")
        good(
            "idioma novo não reabre a lista nem a barra",
            kept and desk.js("return document.documentElement.lang") == "en",
        )
        desk.js("shortcut('cheia'); document.querySelector('#language [value=pt]').click()")
        time.sleep(1.5)
        ready()
        # a marca de foco é de quem usa o teclado: com o mouse, parece um defeito
        ring = "return [document.activeElement.id, getComputedStyle(document.activeElement).outlineStyle !== 'none']"

        def tap(key):
            for down in (True, False):
                desk.input("NotifyKeyboardKeysym", "(ub)", key, down)
                time.sleep(0.1)
            time.sleep(0.4)

        if desk.js("return document.body.classList.contains('closed')"):
            desk.js("shortcut('lista')")
            time.sleep(0.6)
        desk.point(
            *desk.js("const r = document.getElementById('trash').getBoundingClientRect(); return [r.x + 40, r.y + 18]")
        )
        desk.click()
        time.sleep(0.8)
        good("aberta com o mouse, a lixeira não marca o X", desk.js(ring) == ["trash-close", False])
        tap(0xFFE1)  # a primeira tecla do teclado virtual se perde
        tap(0xFF1B)
        good("fechada com Esc, não marca o botão dela", desk.js(ring) == ["trash", False])
        desk.click()
        time.sleep(0.8)
        good("nem marca o X ao abrir de novo", desk.js(ring) == ["trash-close", False])
        tap(0xFF1B)
        tap(0xFF09)
        good("com Tab, a marca aparece", desk.js(ring)[1] is True)
        # as telas desenhadas ficam guardadas enquanto o programa está aberto, e só enquanto ele está
        desk.js(
            f"await fetch('/api/paginas/{first}/telas', "
            "{method: 'POST', headers: {'X-Slate': '1'}, body: JSON.stringify({numero: 1})})"
        )
        desk.wait(lambda: any((store.root / ".telas").rglob("fim.json")), 20)
        desk.js("shortcut('lista')")
        time.sleep(0.6)
        # a tela cheia muda enquanto a interface recarrega: ela não pode ficar com o estado de antes
        same = []
        for wait in (0, 20, 40, 70, 110, 160):
            desk.js(f"shortcut('cheia'); setTimeout(() => location.reload(), {wait})")
            time.sleep(1.2)
            ready()
            same.append(
                desk.js("return document.body.classList.contains('only')") == desk.eval(f"{window}.is_fullscreen()")
            )
        good("a interface sabe se está em tela cheia depois de recarregar", all(same))
        # clicar na lista não autoriza a página a salvar nada; a pessoa decide
        desk.js(f"location.hash = '{first}'; shortcut('lista')")
        time.sleep(1.2)
        desk.js("location.reload()")  # a página guardada voltaria como estava, sem tentar salvar de novo
        time.sleep(0.8)
        ready()
        spot = f"const r = document.querySelector('#list a[href=\"#{alone}\"]').getBoundingClientRect(); return [r.x + 90, r.y + 20]"
        desk.point(*desk.js(spot))
        desk.click()
        time.sleep(2)

        def saved(name):
            return (desk.home / "Downloads" / name).exists()

        asked = desk.js("return document.getElementById('toast-text').textContent")
        good("página não salva sozinha depois de um clique na lista", not saved("sozinho.csv"))
        good("e a pessoa pode deixar", asked == "A página quer salvar “sozinho.csv”")
        desk.point(
            *desk.js(
                "const r = document.getElementById('toast-act').getBoundingClientRect(); return [r.x + 10, r.y + 10]"
            )
        )
        desk.click()
        time.sleep(1)
        good("deixou, salvou", saved("sozinho.csv"))
        time.sleep(5)
        left, top = desk.js("const r = document.getElementById('stage').getBoundingClientRect(); return [r.x, r.y]")
        desk.point(left + 100, top + 100)
        desk.click()
        time.sleep(1)
        good("clique na página salva direto, também por evento", saved("evento.csv"))
        # abrir maximizada e restaurar: volta ao tamanho de antes. O lugar é do GNOME, igual para toda janela
        normal = desk.eval(where)[2:]
        desk.js(twice)
        time.sleep(1)
        leave()
        good("fechar o programa joga fora as telas guardadas", not (store.root / ".telas").exists())
        good("guarda que estava maximizada", state("maximizada") is True)
        desk.app = spawn(first)
        ready()
        good("abre maximizada", desk.eval(where)[2] == 1600)
        desk.js(twice)
        time.sleep(1.2)
        good("restaurada volta ao tamanho de antes", desk.eval(where)[2:] == normal)
        leave()
        # fora do Wayland, a barra do sistema não aparece por cima da nossa
        log = (folder / "gnome.log").read_text("utf-8")
        screen = {"GDK_BACKEND": "x11", "DISPLAY": re.search(r"X11 display (:\d+)", log)[1]}
        screen["XAUTHORITY"] = str(next((folder / "run").glob(".mutter-Xwaylandauth*")))
        wayland, desk.env = desk.env, {**desk.env, **screen}
        desk.app = spawn(first)
        ready()
        good("uma barra só no X11", desk.eval(f"{window}.decorated") is False)
        leave()
        desk.env = wayland
        # uma página derruba o processo que desenha tudo: a janela volta sozinha
        desk.app = spawn(first)
        ready()
        before = desk.js("return performance.timeOrigin")
        found = subprocess.run(["pgrep", "-P", str(desk.app.pid), "WebKitWebProces"], capture_output=True, text=True)
        subprocess.run(["kill", "-9", *found.stdout.split()])
        time.sleep(2)
        try:
            ready()
            back = desk.js("return performance.timeOrigin") != before
        except (TimeoutError, OSError):
            back = False
        good("volta depois de uma queda da página", back)
        leave()
    finally:
        desk.close()
    print("RESULTADO " + json.dumps(results, ensure_ascii=False))


if __name__ == "__main__":
    {"vida": live}.get(sys.argv[2] if len(sys.argv) > 2 else "", drive)(Path(sys.argv[1]))
