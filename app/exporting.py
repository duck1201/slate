"""Página em arquivo. Roda num processo à parte: o WebKit precisa de um laço gráfico só dele."""

import os
import subprocess
import sys
from pathlib import Path

from . import toolkit
from .assets import PROGRAM
from .desktop import downloads_folder, free_name
from .errors import SlateError
from .pages import slugify
from .server import CLEAN, Server

WIDTH = 1280
POINTS = 0.8  # o WebKit imprime cada pixel da página com 0,8 ponto
MAX_POINTS = 14400  # leitores de PDF não passam disso


class PngExporter:
    """A página inteira numa imagem."""

    def __init__(self, kit, view, target, finish):
        self.kit, self.view, self.target, self.finish = kit, view, target, finish

    def start(self):
        area, options = self.kit.WebKit2.SnapshotRegion.FULL_DOCUMENT, self.kit.WebKit2.SnapshotOptions.NONE
        self.view.get_snapshot(area, options, None, self._save)

    def _save(self, view, result):
        try:
            view.get_snapshot_finish(result).write_to_png(str(self.target))
            self.finish()
        except (self.kit.GLib.Error, OSError) as error:
            self.finish(str(error))


class PdfExporter:
    """Folha contínua, para não cortar linha no meio. Página com regra @page foi feita para papel: vai em A4."""

    def __init__(self, kit, view, target, finish):
        self.kit, self.view, self.target, self.finish = kit, view, target, finish

    def start(self):
        code = (
            "[Math.ceil(document.documentElement.getBoundingClientRect().height),"
            "/@page/.test(document.documentElement.outerHTML) ? 1 : 0].join()"
        )
        self.view.evaluate_javascript(code, -1, None, None, None, self._measured)

    def _measured(self, view, result):
        Gtk = self.kit.Gtk
        try:
            tall, paper = map(int, view.evaluate_javascript_finish(result).to_string().split(","))
        except (self.kit.GLib.Error, ValueError) as error:
            return self.finish(str(error))
        self._print(
            Gtk.PaperSize.new("iso_a4")
            if paper
            else Gtk.PaperSize.new_custom(
                "slate", "slate", WIDTH * POINTS, min(MAX_POINTS, (tall + 2) * POINTS), Gtk.Unit.POINTS
            )
        )

    def _print(self, size):
        Gtk = self.kit.Gtk
        settings, setup = Gtk.PrintSettings(), Gtk.PageSetup()
        settings.set(Gtk.PRINT_SETTINGS_PRINTER, "Print to File")
        settings.set(Gtk.PRINT_SETTINGS_OUTPUT_FILE_FORMAT, "pdf")
        settings.set(Gtk.PRINT_SETTINGS_OUTPUT_URI, self.target.as_uri())
        settings.set_paper_size(size)
        setup.set_paper_size(size)
        for side in ("top", "bottom", "left", "right"):  # sem margem: o fundo escuro vai até a borda da folha
            getattr(setup, f"set_{side}_margin")(0, Gtk.Unit.MM)
        self.job = self.kit.WebKit2.PrintOperation(web_view=self.view)
        self.job.set_print_settings(settings)
        self.job.set_page_setup(setup)
        self.job.connect("failed", lambda _, error: self.finish(error.message))
        self.job.connect("finished", lambda _: self.finish())
        self.job.print_()


EXPORTERS = {"pdf": PdfExporter, "png": PngExporter}


def export_file(store, page_id, number, kind, target=None):
    """Chama 'desenhar' em outro processo e devolve o caminho do arquivo pronto."""
    if kind not in EXPORTERS:
        raise SlateError(f"formato: {' ou '.join(EXPORTERS)}")
    page = store.get(page_id)
    store.version_dir(page_id, number)
    target = (
        Path(target).expanduser().absolute()
        if target
        else free_name(downloads_folder() / f"{slugify(page['title'])}-v{number}.{kind}")
    )
    if target.exists():
        raise SlateError(f"o destino já existe: {target}")
    # LC_ALL=C: a impressora "arquivo" do GTK só atende pelo nome em inglês
    env = {
        **os.environ,
        "SLATE_DIR": str(store.root),
        "LC_ALL": "C.UTF-8",
        "LANGUAGE": "C",
        "WEBKIT_DISABLE_COMPOSITING_MODE": "1",
    }
    try:
        done = subprocess.run(
            [sys.executable, str(PROGRAM), "desenhar", page_id, str(number), str(target)],
            env=env,
            capture_output=True,
            text=True,
            timeout=60,
        )
    except subprocess.TimeoutExpired:
        raise SlateError("a página demorou demais para virar arquivo") from None
    if done.returncode or not target.is_file():
        reason = (done.stderr.strip().splitlines() or ["sem detalhe"])[-1]
        raise SlateError(f"não deu para gerar o arquivo: {reason}")
    return target


def draw_page(store, page_id, number, target):
    """Abre a página fora da tela, com o mesmo desenho da janela, e entrega para quem sabe gravar."""
    kit = toolkit.load()
    server, loop, problems = Server(store).start(), kit.GLib.MainLoop(), []
    kit.Gtk.Settings.get_default().set_property("gtk-application-prefer-dark-theme", True)
    window = kit.Gtk.OffscreenWindow()
    window.set_default_size(WIDTH, 900)
    view = kit.WebKit2.WebView(web_context=kit.WebKit2.WebContext.new_ephemeral())
    view.get_settings().set_hardware_acceleration_policy(kit.WebKit2.HardwareAccelerationPolicy.NEVER)
    window.add(view)
    window.show_all()

    def finish(problem=None):
        if problem:
            problems.append(problem)
        loop.quit()

    exporter = EXPORTERS[target.suffix.lstrip(".")](kit, view, target, finish)

    def loaded(_, event):
        if event == kit.WebKit2.LoadEvent.FINISHED:
            kit.GLib.timeout_add(700, exporter.start)  # fontes e animações de entrada assentam

    view.connect("load-changed", loaded)
    view.load_uri(f"{server.url}a/{page_id}/{number}/{CLEAN}")
    kit.GLib.timeout_add_seconds(45, finish, "tempo esgotado")
    loop.run()
    server.stop()
    if problems:
        raise SlateError(problems[0])
