"""Dirige a janela de verdade com mouse e teclado simulados, num GNOME isolado e sem tela.

Não é um teste: test_window.py roda este arquivo dentro de um dbus-run-session e confere a saída.
Uso: janela_real.py PASTA    (dirige e imprime um JSON)
     janela_real.py --hospeda ACERVO PAGINA CAIXA    (a janela, com uma porta para avaliar JavaScript)
"""

import json
import os
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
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


def host(root, page_id, box):
    """Roda a janela normal e, ao lado, avalia o JavaScript que chegar na pasta 'box'."""
    import gi

    gi.require_version("Gtk", "3.0")
    gi.require_version("WebKit2", "4.1")
    from gi.repository import GLib, Gtk

    box = Path(box)

    def look():
        windows = [window for window in Gtk.Window.list_toplevels() if window.get_child()]
        if (box / "pergunta").exists() and windows:
            code = (box / "pergunta").read_text("utf-8")
            (box / "pergunta").unlink()

            def answer(view, result):
                try:
                    text = view.call_async_javascript_function_finish(result).to_json(0) or "null"
                except GLib.Error as error:
                    text = json.dumps("ERRO " + error.message)
                (box / "rascunho").write_text(text, "utf-8")
                (box / "rascunho").rename(box / "resposta")

            windows[0].get_child().call_async_javascript_function(code, -1, None, None, None, None, answer)
        return True

    GLib.timeout_add(15, look)
    slate.run_window(slate.Store(root), page_id)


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
        self.box = self.folder / "caixa"
        self.box.mkdir()
        env = {**os.environ, "WAYLAND_DISPLAY": "slate-teste", "GDK_BACKEND": "wayland"}
        env.pop("DISPLAY", None)
        self.app = subprocess.Popen(
            [sys.executable, __file__, "--hospeda", str(root), page_id, str(self.box)],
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
        (self.box / "resposta").unlink(missing_ok=True)
        (self.box / "nova").write_text(code, "utf-8")
        (self.box / "nova").rename(self.box / "pergunta")
        limit = time.monotonic() + seconds
        while time.monotonic() < limit:
            if (self.box / "resposta").exists():
                return json.loads((self.box / "resposta").read_text("utf-8"))
            time.sleep(0.01)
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
    finally:
        desk.close()
    print("RESULTADO " + json.dumps(results, ensure_ascii=False))


if __name__ == "__main__":
    if sys.argv[1] == "--hospeda":
        host(*sys.argv[2:5])
    else:
        drive(Path(sys.argv[1]))
