"""Mede a janela de verdade, num GNOME isolado: quanto demora, quantos quadros saem e quanto gasta parada.

Não é um teste, porque os números mudam com a máquina. Serve para comparar antes e depois de uma mudança.
Uso: medir.py [--hz 180] [--paginas 10] [--so troca,fluidez,parado] [--css 'regra de prova']
Mede target/release/slate; SLATE_PROGRAMA aponta outro.
"""

import argparse
import json
import os
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import slate

TICK = os.sysconf("SC_CLK_TCK")
# conta os próprios quadros e os manda para quem mede; a interface ignora o que não é dela
COUNTER = """<script>let n = 0, ultimo = 0, pior = 0;
  const conta = agora => { n++; if (ultimo) pior = Math.max(pior, agora - ultimo); ultimo = agora; requestAnimationFrame(conta); };
  requestAnimationFrame(conta);
  setInterval(() => { parent.postMessage({ medida: [n, pior] }, '*'); n = 0; pior = 0; }, 1000)</script>"""
STYLE = "<style>body{margin:0;background:#0d0d0d;color:#eee;font:15px 'DM Sans'}article{margin:16px;padding:16px;border-radius:12px;background:#1b1b1b;box-shadow:0 8px 24px #0008}</style>"
TEXT = "".join(f"<article><h2>Bloco {n}</h2><p>{'Texto corrido para rolar. ' * 12}</p></article>" for n in range(120))
SPIN = """<style>@keyframes gira{to{transform:rotate(1turn)}}@keyframes cor{to{background:#48f}}
  .g{width:60px;height:60px;margin:20px;background:#e9c383;animation:gira 2s linear infinite}
  .c{width:300px;height:80px;background:#222;filter:blur(2px);animation:cor 1s infinite alternate}</style><div class=g></div><div class=c></div>"""


def page(title, body):
    return f"<!doctype html><title>{title}</title>{STYLE}{body}"


def family(pid):
    """O processo e todos os que nasceram dele, com o nome de cada um."""
    found, line = {}, [pid]
    while line:
        one = line.pop()
        try:
            found[one] = Path(f"/proc/{one}/comm").read_text().strip()
            line += map(int, Path(f"/proc/{one}/task/{one}/children").read_text().split())
        except OSError:
            pass
    return found


def spent(pid):
    try:
        fields = Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()
        return (int(fields[11]) + int(fields[12])) / TICK
    except OSError:
        return 0.0


def memory(pid):
    try:
        lines = Path(f"/proc/{pid}/smaps_rollup").read_text().splitlines()
        return next(int(line.split()[1]) for line in lines if line.startswith("Pss:")) / 1024
    except (OSError, StopIteration):
        return 0.0


class Bench:
    def __init__(self, desk, css):
        self.desk = desk
        desk.js(
            "globalThis.quadros = []; addEventListener('message', e => { if (e.data?.medida) quadros.push(e.data.medida); });"
            f"const s = document.createElement('style'); s.textContent = {json.dumps(css)}; document.head.append(s)"
        )
        desk.eval(
            "global.saiu = 0; global.get_window_actors()[0].connect('damaged', () => { global.saiu++; }); 1"
        )

    def shown(self):
        return self.desk.eval("global.saiu")

    def switch(self, page_id):
        """Do pedido até a página nova entrar, e até a passagem acabar."""
        return self.desk.js(
            f"""const slot = document.getElementById('slot'), begin = performance.now();
            const until = test => new Promise(done => {{
              const look = () => test() && (eye.disconnect(), done(performance.now() - begin));
              const eye = new MutationObserver(look);
              eye.observe(slot, {{ subtree: true, childList: true, attributes: true }});
              look();
            }});
            const live = () => [...slot.querySelectorAll('iframe:not(.gone, .kept)')];
            const there = () => shown('slot')?.dataset.page === '{page_id}';
            location.hash = '{page_id}';
            await new Promise(done => setTimeout(done));
            const entered = await until(there);
            return [entered, await until(() => there() && live().length === 1)]"""
        )

    def idle(self, seconds=8):
        """Parte de um núcleo, em %, e memória, por processo."""
        time.sleep(1.5)
        who = family(self.desk.app.pid)
        before, frames, begin = {pid: spent(pid) for pid in who}, self.shown(), time.monotonic()
        time.sleep(seconds)
        passed = time.monotonic() - begin
        out = {"quadros/s": round((self.shown() - frames) / passed, 1)}
        for pid, name in who.items():
            use = (spent(pid) - before[pid]) / passed * 100
            if use >= 0.05 or "Web" in name:
                key = name if name not in out else f"{name} {pid}"
                out[key] = f"{use:.1f}% {memory(pid):.0f}MB"
        return out

    def frames(self, act, seconds=2.0):
        """Quadros que chegaram à tela enquanto algo acontece, e os que a página contou."""
        self.desk.js("quadros.length = 0")
        before, begin = self.shown(), time.monotonic()
        while time.monotonic() - begin < seconds:
            act()
        passed = time.monotonic() - begin
        shown = (self.shown() - before) / passed
        time.sleep(1.1)
        said = self.desk.js("return quadros") or []
        return {
            "na tela/s": round(shown, 1),
            "da página/s": max((one[0] for one in said), default=None),
            "pior ms": round(max((one[1] for one in said), default=0), 1),
        }


def measure(folder, options):
    import janela_real

    store, source, results = slate.Store(folder / "acervo"), folder / "p.html", {}

    def publish(title, html, **extra):
        source.write_text(html, "utf-8")
        return store.publish(source, title=title, **extra)[0]["id"]

    for number in range(max(0, options.paginas - 4)):
        publish(f"Página {number}", page(f"Página {number}", "<p>x</p>"))
    ids = {
        "simples": publish("Simples", page("Simples", "<p>Oi</p>")),
        "comprida": publish("Comprida", page("Comprida", TEXT + COUNTER)),
        "animada": publish("Animada", page("Animada", SPIN + COUNTER)),
        "outra": publish("Outra", page("Outra", TEXT)),
    }
    desk = janela_real.Desk(folder, monitor=f"1600x1000@{options.hz}")
    parts = options.so.split(",")
    try:
        begin = time.monotonic()
        desk.open(store.root, ids["simples"])
        results["abrir s"] = round(time.monotonic() - begin - 0.5, 2)
        time.sleep(6)  # as capas começam depois de 5 s
        desk.wait(lambda: len(list((store.root / ".capas").glob("[!.]*.png"))) >= min(options.paginas, 40), 240)
        time.sleep(1)
        bench = Bench(desk, options.css)
        if "troca" in parts:
            order = ["comprida", "outra", "animada", "simples"]
            for name, rounds in (("primeira visita", 1), ("volta", 5)):
                times = []
                for _ in range(rounds):
                    for one in order:
                        times.append(bench.switch(ids[one]))
                        time.sleep(0.5)
                entered, done = zip(*times)
                results[f"troca, {name} ms"] = {
                    "entra": round(statistics.median(entered)),
                    "pior": round(max(entered)),
                    "termina": round(statistics.median(done)),
                }
        if "parado" in parts:
            for one in ("comprida", "outra", "animada"):  # com as três guardadas, a simples não pode gastar nada
                bench.switch(ids[one])
                time.sleep(0.8)
            for one in ("simples", "animada"):
                bench.switch(ids[one])
                results[f"parado, {one}"] = bench.idle()
            files = []
            for letter in "abc":
                files.append(folder / f"{letter}.html")
                files[-1].write_text(page(letter, SPIN), "utf-8")
            store.offer(files, page_id=ids["outra"], base=1)
            time.sleep(1)
            desk.js(f"await visit('{ids['outra']}')")
            time.sleep(1.5)
            results["parado, 1 opção vista"] = bench.idle()
            for place in (2, 3):
                desk.js(f"document.querySelector('.thumb:nth-child({place})').click()")
                time.sleep(1.2)
            if desk.js("return document.querySelectorAll('.option.loaded').length") != 3:
                raise RuntimeError("as três opções não abriram: a medida seria de outra coisa")
            results["parado, 3 opções vistas"] = bench.idle()
        if "fluidez" in parts:
            for when in ("antes do clique", "depois do clique"):
                bench.switch(ids["animada"])
                time.sleep(0.8)
                if when.startswith("depois"):
                    desk.point(900, 500)
                    desk.click()
                results[f"animada, {when}"] = bench.frames(lambda: time.sleep(0.1), 3)
            bench.switch(ids["comprida"])
            time.sleep(0.8)
            desk.point(900, 500)
            turn = [0]

            def roll():
                turn[0] += 1
                desk.input("NotifyPointerAxisDiscrete", "(ui)", 0, 1 if turn[0] % 80 < 40 else -1)
                time.sleep(0.025)

            results["rolar"] = bench.frames(roll, 4)
            desk.click()
            results["rolar, depois do clique"] = bench.frames(roll, 4)
            results["abrir e fechar a lista"] = bench.frames(lambda: (desk.js("shortcut('lista')"), time.sleep(0.45)), 4)
    finally:
        desk.close()
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--hz", type=int, default=180)
    parser.add_argument("--paginas", type=int, default=10)
    parser.add_argument("--so", default="troca,parado,fluidez")
    parser.add_argument("--css", default="")
    parser.add_argument("--dentro", help=argparse.SUPPRESS)
    options = parser.parse_args()
    if options.dentro:
        slate.PROGRAM = Path(os.environ.get("SLATE_PROGRAMA", HERE.parent / "target/release/slate"))
        print("RESULTADO " + json.dumps(measure(Path(options.dentro), options), ensure_ascii=False))
        return
    with tempfile.TemporaryDirectory(prefix="slate-medir-") as name:
        env = {**os.environ, "GSETTINGS_BACKEND": "memory", "WAYLAND_DISPLAY": "", "DISPLAY": ""}
        for key, inner in (
            ("XDG_RUNTIME_DIR", "run"),
            ("XDG_CONFIG_HOME", "cfg"),
            ("XDG_DATA_HOME", "dados"),
            ("XDG_CACHE_HOME", "cache"),
        ):
            (Path(name) / inner).mkdir(mode=0o700)
            env[key] = str(Path(name) / inner)
        env.pop("SLATE_DIR", None)
        done = subprocess.run(
            ["dbus-run-session", "--", sys.executable, __file__, *sys.argv[1:], "--dentro", name],
            env=env,
            capture_output=True,
            text=True,
        )
    lines = [line for line in done.stdout.splitlines() if line.startswith("RESULTADO ")]
    if not lines:
        sys.exit(done.stderr[-3000:])
    for what, value in json.loads(lines[0].removeprefix("RESULTADO ")).items():
        print(f"{what}: {json.dumps(value, ensure_ascii=False)}")


if __name__ == "__main__":
    main()
