"""Gravação segura: um processo por vez, e nada pela metade nem depois de queda de energia."""

import contextlib
import fcntl
import json
import os
import secrets
import shutil
import tempfile
from pathlib import Path

from .errors import SlateError


class Disk:
    def __init__(self, root):
        self.root = Path(root).expanduser().resolve()
        self.root.mkdir(parents=True, exist_ok=True)

    @contextlib.contextmanager
    def lock(self):
        with open(self.root / ".lock", "w") as handle:
            fcntl.flock(handle, fcntl.LOCK_EX)
            yield

    def signature(self):
        """Muda a cada gravação. É um arquivo só, para a janela poder olhar sempre sem varrer o acervo."""
        try:
            return (self.root / ".marca").read_text("utf-8")
        except FileNotFoundError:
            return ""

    def touch(self):
        self.replace(self.root / ".marca", secrets.token_hex(8), durable=False)

    @staticmethod
    def replace(path, text, durable=True):
        fd, name = tempfile.mkstemp(dir=path.parent, prefix=".novo")
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(text)
            if durable:  # sem isto uma queda de energia pode deixar o arquivo vazio
                handle.flush()
                os.fsync(handle.fileno())
        os.replace(name, path)

    def write_json(self, path, data):
        """Grava e avisa a janela."""
        self.replace(path, json.dumps(data, ensure_ascii=False, indent=1))
        self.touch()

    @staticmethod
    def read_json(path, default):
        try:
            return json.loads(path.read_text("utf-8"))
        except FileNotFoundError:
            return default
        except ValueError as error:
            raise SlateError(f"arquivo estragado: {path} ({error})") from None

    @staticmethod
    def stage(folder, files):
        """Copia os arquivos para uma pasta provisória, já garantidos no disco."""
        folder.mkdir(exist_ok=True)
        staging = Path(tempfile.mkdtemp(dir=folder, prefix=".nova"))
        try:
            for name, origin in files.items():
                target = staging / name
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(origin, target)
                with open(target, "rb") as handle:
                    os.fsync(handle.fileno())
            staging.chmod(0o755)
        except BaseException:
            shutil.rmtree(staging, ignore_errors=True)
            raise
        return staging
