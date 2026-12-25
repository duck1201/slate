"""Onde ficam os arquivos que acompanham o programa."""

from pathlib import Path

HOME = Path(__file__).resolve().parent.parent
PROGRAM = HOME / "slate.py"
WEB = HOME / "web"
FONT = HOME / "fontes/DMSans.woff2"


def code_stamp():
    """Muda quando o programa é atualizado com a janela aberta."""
    files = [PROGRAM, *(HOME / "app").rglob("*.py"), *WEB.rglob("*.*")]
    return sorted((str(path), path.stat().st_mtime_ns) for path in files)
