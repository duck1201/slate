"""Lê e confere HTML e arquivos de origem. Não conhece o acervo."""

import os
import re
import unicodedata
from html import escape as escape_html
from html.parser import HTMLParser
from pathlib import Path
from typing import ClassVar
from urllib.parse import unquote, urlsplit

from .errors import NotFound, SlateError

MAX_FILES = 500
MAX_BYTES = 64 * 1024 * 1024


class PageScan(HTMLParser):
    """Lê o título e os recursos que a página carrega."""

    LOADS: ClassVar = {
        "script": "src",
        "img": "src",
        "iframe": "src",
        "video": "src",
        "audio": "src",
        "source": "src",
        "embed": "src",
        "link": "href",
    }

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.title = ""
        self.resources = []
        self._in_title = False
        self._svg = 0

    def handle_starttag(self, tag, attrs):
        if tag == "svg":
            self._svg += 1
        if tag == "title" and not self._svg:
            self._in_title = True
        url = dict(attrs).get(self.LOADS.get(tag, ""))
        if url:
            self.resources.append(url.strip())

    def handle_endtag(self, tag):
        if tag == "svg":
            self._svg = max(0, self._svg - 1)
        if tag == "title":
            self._in_title = False

    def handle_data(self, data):
        if self._in_title:
            self.title += data


def scan_page(html):
    scan = PageScan()
    scan.feed(html)
    scan.close()
    return scan


def page_warnings(html, names):
    """Problemas que deixariam a página quebrada dentro do Slate."""
    urls = scan_page(html).resources
    urls += re.findall(r"url\(\s*['\"]?([^'\")\s]+)", html)
    urls += re.findall(r"@import\s+['\"]([^'\"]+)", html)
    warnings = []
    for url in dict.fromkeys(urls):
        if "${" in url:  # montado por código: não dá para conferir
            continue
        parts = urlsplit(url)
        if parts.scheme in ("http", "https") or url.startswith("//"):
            warnings.append(f"recurso externo será bloqueado: {url}")
        elif not parts.scheme and parts.path:
            path = os.path.normpath(unquote(parts.path))
            if path.startswith(("/", "..")):
                warnings.append(f"caminho fora da página: {url}")
            elif path not in names:
                warnings.append(f"arquivo referenciado não foi publicado: {url}")
    embedded = sum(map(len, re.findall(r"data:(?:font|application/(?:x-)?font)[^)\"']+", html)))
    if embedded > 10_000:
        warnings.append(
            f"fonte embutida: {embedded // 1024} KB que toda leitura da página paga. "
            'O Slate já entrega a "DM Sans"; tire a embutida se for ela'
        )
    if "\N{REPLACEMENT CHARACTER}" in html:
        warnings.append("a página não está em UTF-8: acentos vão sair errados")
    if re.search(r"\b(localStorage|sessionStorage|indexedDB)\b|document\.cookie", html):
        warnings.append("a página usa armazenamento do navegador, que não existe aqui")
    return warnings


def collect_files(source):
    """Devolve ({nome publicado: arquivo}, [ignorados])."""
    source = Path(source).expanduser()
    if source.is_file():
        if source.suffix.lower() not in (".html", ".htm"):
            raise SlateError(f"não é um arquivo HTML: {source}")
        files, skipped = {"index.html": source}, []
    elif source.is_dir():
        files, skipped = {}, []
        for folder, dirs, names in os.walk(source):
            base = Path(folder)
            for name in list(dirs):
                if name.startswith(".") or (base / name).is_symlink():
                    dirs.remove(name)
                    skipped.append((base / name).relative_to(source).as_posix())
            for name in names:
                path = base / name
                relative = path.relative_to(source).as_posix()
                if name.startswith(".") or path.is_symlink() or not path.is_file():
                    skipped.append(relative)
                    continue
                files[relative] = path
                if len(files) > MAX_FILES:
                    raise SlateError(f"a pasta tem mais de {MAX_FILES} arquivos")
        if "index.html" not in files:
            raise SlateError(f"a pasta precisa ter um index.html: {source}")
    else:
        raise NotFound(f"não encontrei: {source}")
    if sum(path.stat().st_size for path in files.values()) > MAX_BYTES:
        raise SlateError(f"passa do limite de {MAX_BYTES // 1024 // 1024} MB")
    return files, sorted(skipped)


def inspect(source):
    """(arquivos, título da página, avisos) de um HTML ou pasta."""
    files, skipped = collect_files(source)
    html = files["index.html"].read_text("utf-8", errors="replace")
    warnings = page_warnings(html, set(files)) + [f"ignorado (oculto ou link): {name}" for name in skipped]
    return files, " ".join(scan_page(html).title.split()), warnings


def text_spots(source, text, is_html):
    """Onde um texto visível aparece inteiro no código: [(começo, fim, montado por script)]."""

    def word(item):
        forms = dict.fromkeys((item, escape_html(item, quote=False), escape_html(item)))
        return "(?:" + "|".join(map(re.escape, forms)) + ")"

    def zones(pattern):
        return [match.span() for match in re.finditer(pattern, source, re.S | re.I)] if is_html else []

    hidden = zones(r"<!--.*?-->|<(style|title|textarea)\b.*?</\1\s*>")
    scripts = zones(r"<script\b.*?</script\s*>")
    spots = []
    for match in re.finditer(r"(?:\s|&nbsp;)+".join(map(word, text.split())), source):
        start, end = match.span()
        if any(low <= start < high for low, high in hidden):
            continue
        code = not is_html or any(low <= start < high for low, high in scripts)
        left, right = source[max(0, start - 200) : start], source[end : end + 200]
        between_tags = left.rstrip()[-1:] == ">" and right.lstrip()[:1] == "<"
        whole_string = code and left[-1:] in ("'", '"', "`") and left[-1:] == right[:1]
        if between_tags or whole_string:
            spots.append((start, end, code))
    return spots


def one_line(text):
    return " ".join((text or "").split())


def slugify(title):
    ascii_title = unicodedata.normalize("NFKD", title).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "-", ascii_title.lower()).strip("-")[:40].strip("-") or "pagina"


def project_name(folder=None):
    """Nome do projeto de onde a página veio: a raiz do git ou a própria pasta."""
    folder = Path(folder or Path.cwd()).resolve()
    if folder in (Path.home(), Path("/")):
        return ""
    root = next((item for item in (folder, *folder.parents) if (item / ".git").exists()), folder)
    return root.name
