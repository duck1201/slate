![Slate](icones/banner-pt.png)

[English](README.md)

O Slate mostra numa janela própria as páginas HTML que o Claude Code faz para você, com histórico de versões. Você aponta o
que quer mudar na própria página, e o pedido chega na sessão com foto, linha do código e contexto.

![A janela do Slate, com um pedido sendo escrito sobre uma página](docs/imagens/janela-pt.png)

Tudo fica na sua máquina: o servidor vive dentro da janela e só escuta em 127.0.0.1. As páginas rodam isoladas, sem acesso à
internet, aos seus arquivos ou umas às outras.

## O que ele faz

- **Apontar e pedir.** Clique em qualquer coisa da página, arraste em volta, desenhe em cima ou troque um texto ali mesmo.
- **Versões.** Toda mudança é uma versão nova. Compare duas lado a lado ou traga uma antiga de volta.
- **Opções.** Peça três alternativas, veja cada uma em tamanho real e fique com uma.
- **Perguntas.** O Claude pode perguntar algo na página, e você vê cada resposta aplicada antes de escolher.
- **Arquivos.** Salve qualquer página como PDF ou imagem.

A interface e os comandos existem em português e inglês. O Slate segue o idioma do sistema, e dá para trocar na Ajuda.

## Instalar

O Slate é feito para Linux, em x86-64: Ubuntu 22.04, Debian 12 ou mais novos. No Debian e no Ubuntu, instale o que a janela
precisa:

    sudo apt install libwebkit2gtk-4.1-0

Depois baixe o executável da [última release](https://github.com/duck1201/slate/releases/latest) e confira:

    curl -LO https://github.com/duck1201/slate/releases/latest/download/slate-linux-x86_64.tar.gz
    curl -LO https://github.com/duck1201/slate/releases/latest/download/SHA256SUMS
    sha256sum -c SHA256SUMS
    tar -xzf slate-linux-x86_64.tar.gz
    install -D slate-linux-x86_64/slate ~/.local/bin/slate

Ou compile com o [Rust](https://rustup.rs):

    sudo apt install build-essential libwebkit2gtk-4.1-dev librsvg2-dev
    git clone https://github.com/duck1201/slate && cd slate
    cargo build --release
    install -D target/release/slate ~/.local/bin/slate

Por fim:

    slate instalar

Isso põe o Slate no menu de aplicativos e ensina o Claude Code a usá-lo, em `~/.claude/skills/slate`. Se o comando não for
encontrado, ponha `~/.local/bin` no seu `PATH`.

Há também código para Windows e macOS, mas é **experimental**: não há executável pronto, ninguém conferiu numa máquina de verdade
ainda, e nele faltam foto, PDF e avisos do sistema.

## Usar

Peça ao Claude Code: "me mostra isso em HTML". Na janela, F1 abre a ajuda.

    slate publicar pagina.html                         # Nova página
    slate publicar pagina.html --id ID --base 1        # Nova versão
    slate opcoes a.html b.html c.html --id ID --base 1     # Alternativas para escolher
    slate esperar ID                                   # Termina quando alguém pede algo
    slate salvar ID relatorio.pdf                      # PDF ou PNG
    slate --help                                       # O resto

As páginas ficam em `~/.local/share/slate`; mude com `SLATE_DIR`.

## Desenvolver

    cargo test                                     # Miolo
    cargo build && python3 -m unittest discover -s tests    # Comandos, interface e a janela de verdade
    cargo fmt && cargo clippy --all-targets
    npx prettier@3 --write web

Os testes em Python precisam de `python3-gi`, `gir1.2-gtk-3.0`, `gir1.2-webkit2-4.1`, uma sessão gráfica e, para a janela de
verdade, `gnome-shell`. Com `SLATE_WEB=web`, o programa lê a interface da pasta em vez da cópia dele.

[docs/ARQUITETURA.md](docs/ARQUITETURA.md) explica como as peças se encaixam e por quê. Para um idioma novo, traduza uma cópia
de `textos/en.json` e ponha na lista de `src/texts.rs`. Veja também [CONTRIBUTING.md](CONTRIBUTING.md) e
[CHANGELOG.md](CHANGELOG.md), em inglês.

## Licença

[MIT](LICENSE). A fonte DM Sans, em `fontes/`, usa a SIL Open Font License 1.1.
