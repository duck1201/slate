"""Comandos do terminal. Cada um é uma função marcada com @command; o resto se monta sozinho."""

import argparse
import contextlib
import json
import sys
from pathlib import Path

from .desktop import install
from .errors import SlateError
from .exporting import LOOKS, draw_page, export_file
from .pages import project_name
from .report import describe_requests
from .server import Server
from .session import wait_requests
from .store import Store
from .window import open_window, run_window

COMMANDS = {}


def option(*names, **settings):
    return names, settings


def command(name, *arguments, help=None):
    def register(function):
        COMMANDS[name] = (function, arguments, help)
        return function

    return register


PAGE = option("id")
VERSION = option("--versao", type=int)
PUBLISHING = (
    option("--titulo"),
    option("--id", help="página existente, para republicar"),
    option("--base", type=int, help="versão que esta publicação substitui"),
    option("--atende", type=int, nargs="+", default=[], metavar="N", help="pedidos que esta versão resolve"),
    option("--projeto", help="de onde a página veio (padrão: a pasta atual)"),
    option("--sem-abrir", action="store_true"),
)


def publishing_values(args):
    return {
        "title": args.titulo,
        "page_id": args.id,
        "base": args.base,
        "done": args.atende,
        "project": project_name() if args.projeto is None else args.projeto,
    }


def still_open(store, page_id):
    """Pedido que a sessão leu e não disse que resolveu fica na tela da pessoa como se estivesse na fila."""
    numbers = [str(item["n"]) for item in store.requests(page_id) if item["estado"] == "entregue"]
    if numbers:
        yield f"ainda abertos: {' '.join(numbers)} (se já resolveu: slate feito {page_id} {' '.join(numbers)})"


def announce(store, args, page, warnings, *lines):
    lines = [*lines, *still_open(store, page["id"])]
    print("\n".join([f"id: {page['id']}", f"versao: {page['live']}", *lines, *(f"aviso: {text}" for text in warnings)]))
    if not args.sem_abrir:
        open_window(store, page["id"], quiet=True)


def print_pages(pages):
    for page in pages:
        print(f"{page['id']}\tv{page['live']}\t{page['updated']}\t{page['title']}")


@command(
    "publicar",
    option("origem"),
    option("--nota", help="o que mudou nesta versão"),
    *PUBLISHING,
    help="publica um HTML ou uma pasta com index.html",
)
def publish(store, args):
    page, warnings = store.publish(args.origem, note=args.nota, **publishing_values(args))
    announce(store, args, page, warnings, f"titulo: {page['title']}")


@command(
    "opcoes",
    option("origens", nargs="+"),
    option("--nota", action="append", default=[], help="uma por opção, na mesma ordem"),
    *PUBLISHING,
    help="oferece de 2 a 4 saídas lado a lado para a pessoa escolher",
)
def offer(store, args):
    page, warnings = store.offer(args.origens, args.nota, **publishing_values(args))
    announce(store, args, page, warnings, f"opcoes: {len(args.origens)}")


@command(
    "perguntar",
    PAGE,
    option("pergunta", nargs="?", default=""),
    option("--resposta", action="append", default=[], help="de 2 a 4"),
    option("--css", action="append", default=[], help="o que mostra cada resposta na página, na mesma ordem"),
    option("--onde", default="", help="seletor do elemento de que se fala"),
    option("--retirar", action="store_true", help="tira a pergunta que está na tela"),
    option("--sem-abrir", action="store_true"),
    help="faz uma pergunta visual sobre a página aberta",
)
def ask_question(store, args):
    if args.retirar:
        store.withdraw(args.id)
        print("pergunta retirada")
        return
    store.question(args.id, args.pergunta, args.resposta, args.css, args.onde)
    print(f"pergunta na tela. A resposta chega por: slate esperar {args.id}")
    if not args.sem_abrir:
        open_window(store, args.id, quiet=True)


@command("listar", help="lista as páginas")
def list_pages(store, _):
    print_pages(store.list())


@command("lixeira", help="lista as páginas apagadas")
def list_trash(store, _):
    print_pages(store.trashed())


@command("ver", PAGE, help="mostra versões e a pasta de uma página")
def show(store, args):
    page = store.get(args.id)
    print(f"id: {page['id']}\ntitulo: {page['title']}\nversao: {page['live']}\npasta: {store.version_dir(page['id'])}")
    for version in reversed(page["versions"]):
        print(f"  v{version['n']}  {version['created']}  {version['note']}".rstrip())


@command("abrir", option("id", nargs="?", default=""), help="abre a janela")
def open_page(store, args):
    if args.id:
        store.get(args.id)
    open_window(store, args.id)


@command("restaurar", PAGE, option("versao", type=int), help="traz uma versão antiga de volta")
def restore(store, args):
    print(f"versao: {store.restore(args.id, args.versao)['live']}")


@command("exportar", PAGE, option("destino"), VERSION, help="copia os arquivos para uma pasta nova")
def export(store, args):
    print(f"pasta: {store.export(args.id, args.destino, args.versao)}")


@command(
    "salvar",
    PAGE,
    option("destino", help="arquivo terminado em .pdf ou .png"),
    VERSION,
    help="gera um .pdf ou .png da página",
)
def save(store, args):
    number, kind = args.versao or store.get(args.id)["live"], Path(args.destino).suffix.lower().lstrip(".")
    print(f"arquivo: {export_file(store, args.id, number, kind, args.destino)}")


@command("apagar", PAGE, help="manda para a lixeira")
def delete(store, args):
    store.delete(args.id)
    print(f"na lixeira: {args.id}")


@command("recuperar", PAGE, help="tira da lixeira")
def recover(store, args):
    store.recover(args.id)
    print(f"recuperada: {args.id}")


@command("esperar", PAGE, help="espera a pessoa pedir algo pela janela")
def wait(store, args):
    items = wait_requests(store, args.id)
    print(describe_requests(store, store.get(args.id), items))


@command("pedidos", PAGE, help="mostra os pedidos abertos")
def show_requests(store, args):
    items = store.take_requests(args.id, only_new=False)
    print(describe_requests(store, store.get(args.id), items) if items else "nenhum pedido aberto")


@command("feito", PAGE, option("numeros", nargs="+", type=int), help="marca pedidos como feitos sem publicar")
def finish(store, args):
    store.finish(args.id, args.numeros)
    print(f"feitos: {' '.join(map(str, args.numeros))}")


@command("memoria", PAGE, help="mostra o que a pessoa marcou ou digitou numa página com memória")
def show_memory(store, args):
    print(json.dumps(store.memory(args.id), ensure_ascii=False, indent=1))


@command("instalar", help="põe o Slate no menu de aplicativos")
def install_entry(_, __):
    print(f"instalado: {install()}")


@command("servir", option("--porta", type=int, default=0), help="só o servidor, sem janela")
def serve(store, args):
    server = Server(store, args.porta, export=export_file)
    print(server.url, flush=True)
    with contextlib.suppress(KeyboardInterrupt):
        server.serve_forever()


@command(
    "janela",
    option("id", nargs="?", default=""),
    option("--avisar", action="store_true", help="não troca a página de uma janela já aberta"),
    help="roda a janela em primeiro plano",
)
def window(store, args):
    return run_window(store, args.id, args.avisar)


# uso interno: 'salvar', as capas da lista e as miniaturas das opções
@command("desenhar", PAGE, option("versao"), option("destino"), option("--feitio", choices=LOOKS))
def draw(store, args):
    draw_page(store, args.id, args.versao, Path(args.destino), args.feitio)


def build_parser():
    parser = argparse.ArgumentParser(
        prog="slate", description="Publica páginas HTML locais e mostra numa janela própria."
    )
    commands = parser.add_subparsers(dest="command", required=True)
    for name, (_, arguments, text) in COMMANDS.items():
        sub = commands.add_parser(name, **({"help": text} if text else {}))
        for names, settings in arguments:
            sub.add_argument(*names, **settings)
    return parser


def main(argv=None):
    args = build_parser().parse_args(argv)
    try:
        return COMMANDS[args.command][0](Store(), args) or 0
    except (SlateError, OSError) as error:
        print(f"erro: {error}", file=sys.stderr)
        return getattr(error, "exit_code", 1)
