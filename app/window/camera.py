"""Fotografa o que a pessoa está vendo, para ir junto com o pedido."""

import secrets
import sys
import time

KEEP_SECONDS = 7 * 86400
MAX_WIDTH = 1100  # maior que isso só encarece a leitura da foto, sem mostrar mais


class Camera:
    def __init__(self, kit, view, folder):
        self.kit, self.view, self.folder = kit, view, folder
        folder.mkdir(exist_ok=True)

    def forget_old(self):
        """Foto de rascunho esquecido há dias."""
        for photo in self.folder.glob("*.png"):
            if time.time() - photo.stat().st_mtime > KEEP_SECONDS:
                photo.unlink(missing_ok=True)

    def shoot(self, area, done):
        """Grava só a área pedida e devolve o nome da foto, ou vazio se não deu."""
        import cairo

        def ready(view, result):
            try:
                whole = view.get_snapshot_finish(result)
                density = whole.get_width() / max(1, view.get_allocated_width())
                left, top, width, height = (value * density for value in area)
                shrink = min(1, MAX_WIDTH / max(1, width))
                photo = cairo.ImageSurface(
                    cairo.FORMAT_RGB24, max(1, round(width * shrink)), max(1, round(height * shrink))
                )
                brush = cairo.Context(photo)
                brush.scale(shrink, shrink)
                brush.set_source_surface(whole, -left, -top)
                brush.get_source().set_filter(cairo.FILTER_BEST)
                brush.paint()
                name = secrets.token_hex(8)
                photo.write_to_png(str(self.folder / f"{name}.png"))
            except (self.kit.GLib.Error, OSError, cairo.Error) as error:
                print(f"sem foto: {error}", file=sys.stderr)
                name = ""
            done(name)

        WebKit2 = self.kit.WebKit2
        self.view.get_snapshot(WebKit2.SnapshotRegion.VISIBLE, WebKit2.SnapshotOptions.NONE, None, ready)
