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

Baixe da [última release](https://github.com/duck1201/slate/releases/latest):

| Sistema | Arquivo |
| --- | --- |
| Debian 12, Ubuntu 22.04 ou mais novos | `slate_VERSÃO_amd64.deb`, com `sudo apt install ./slate_*.deb` |
| Fedora, openSUSE | `slate-VERSÃO-1.x86_64.rpm`, com `sudo dnf install ./slate-*.rpm` ou `sudo zypper install ./slate-*.rpm` |
| Outro Linux com área de trabalho | `Slate-x86_64.AppImage`, que leva o próprio WebKit. Torne executável e ponha no `PATH` com o nome `slate` |
| Windows 10 e 11, **experimental** | `slate-windows-x86_64-experimental-setup.exe`, ou o `.zip` |
| macOS 11 ou mais novo, **experimental** | `slate-macos-universal-experimental.pkg`, ou o `.tar.gz` |

O `SHA256SUMS`, na mesma página, traz a soma de cada arquivo. Tudo para Linux é x86-64.

O Slate é feito para Linux. No Windows e no macOS ele abre e mostra as páginas, mas ninguém usou no dia a dia ainda, e faltam foto, PDF e avisos
do sistema. Esses arquivos não são assinados, e o sistema avisa antes de abrir: no Windows, escolha "Mais informações" e
"Executar assim mesmo"; no macOS, permita em Ajustes do Sistema, Privacidade e Segurança.

Ou compile com o [Rust](https://rustup.rs):

    sudo apt install build-essential libwebkit2gtk-4.1-dev librsvg2-dev
    git clone https://github.com/duck1201/slate && cd slate
    cargo build --release
    install -D target/release/slate ~/.local/bin/slate

Por fim:

    slate instalar

Isso põe o Slate no menu de aplicativos e ensina o Claude Code a usá-lo, em `~/.claude/skills/slate`. Se o comando não for
encontrado, ponha `~/.local/bin` no seu `PATH`.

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
