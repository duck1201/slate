"""O computador em volta: abrir arquivos, pasta de downloads e menu de aplicativos."""

import contextlib
import os
import subprocess
from pathlib import Path

from .assets import HOME, PROGRAM


def open_with_system(path):
    subprocess.Popen(["xdg-open", str(path)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def downloads_folder():
    try:
        found = subprocess.run(["xdg-user-dir", "DOWNLOAD"], capture_output=True, text=True, timeout=5).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        found = ""
    return Path(found) if found and Path(found).is_dir() else Path.home()


def free_name(path):
    """O próprio caminho ou, se já existir, o primeiro 'nome (1)', 'nome (2)' livre."""
    count, wanted = 1, path
    while path.exists():
        path = wanted.with_name(f"{wanted.stem} ({count}){wanted.suffix}")
        count += 1
    return path


def install():
    """Põe o Slate no menu de aplicativos. Pode rodar de novo à vontade."""
    data = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share")
    entry, theme = data / "applications/slate.desktop", data / "icons/hicolor"
    icon = theme / "scalable/apps/slate.svg"
    icon.parent.mkdir(parents=True, exist_ok=True)
    icon.write_bytes((HOME / "icones/slate.svg").read_bytes())
    os.utime(theme)  # é assim que o GNOME percebe que o ícone mudou
    entry.parent.mkdir(parents=True, exist_ok=True)
    entry.write_text(
        "[Desktop Entry]\nType=Application\nName=Slate\nComment=Páginas feitas pelo Claude\n"
        f'Exec="{PROGRAM}" abrir\nIcon=slate\nTerminal=false\nCategories=Development;\n'
        "StartupWMClass=slate\nStartupNotify=false\n",
        "utf-8",
    )
    with contextlib.suppress(OSError):
        subprocess.run(["update-desktop-database", str(entry.parent)], capture_output=True, timeout=20)
    return entry
