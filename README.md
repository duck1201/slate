# Slate

Páginas HTML feitas pelo Claude Code, vistas numa janela própria, com histórico de versões. Você aponta o
que quer mudar na própria página, e o pedido chega na sessão com foto, linha do código e contexto.

Tudo fica na sua máquina: o servidor vive dentro da janela e só escuta em 127.0.0.1.

## Instalar

Precisa de Linux com Python 3.11+, PyGObject, GTK 3 e WebKit2GTK 4.1. No Debian e no Ubuntu:

    sudo apt install python3-gi python3-gi-cairo gir1.2-gtk-3.0 gir1.2-webkit2-4.1

Na pasta do projeto:

    ln -s "$PWD/slate.py" ~/.local/bin/slate
    ln -s "$PWD/skill" ~/.claude/skills/slate
    slate instalar

A última linha põe o ícone no menu de aplicativos.

## Usar

Peça ao Claude Code: "me mostra isso em HTML". Na janela, F1 abre a ajuda.

    slate publicar pagina.html                               # Nova página
    slate publicar pagina.html --id ID --base 1              # Nova versão
    slate opcoes a.html b.html c.html --id ID --base 1       # Opções lado a lado
    slate esperar ID                                         # Termina quando alguém pede algo
    slate salvar ID relatorio.pdf                            # PDF ou PNG
    slate --help                                             # O resto

As páginas ficam em `~/.local/share/slate`; mude com `SLATE_DIR`.

## Desenvolver

    python3 -m unittest discover -s tests     # Precisa de sessão gráfica e de gnome-shell
    uvx ruff check . && uvx ruff format .
    npx prettier@3 --write "web/**/*.{js,css}"

- [docs/ARQUITETURA.md](docs/ARQUITETURA.md): como as peças se encaixam e por quê.
- [docs/IDEIAS.md](docs/IDEIAS.md): o que ficou para depois.

Licença [MIT](LICENSE). A fonte DM Sans, em `fontes/`, usa a SIL Open Font License 1.1.
