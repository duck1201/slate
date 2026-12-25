![Slate](icones/banner-en.png)

[Português](README.pt-BR.md)

Slate shows the HTML pages Claude Code makes for you in their own window, with version history. You point at what you want
to change on the page itself, and the request reaches the session with a photo, the line of code and the context.

![The Slate window, with a request being written over a page](docs/imagens/window-en.png)

Everything stays on your machine: the server lives inside the window and only listens on 127.0.0.1. Pages run isolated,
with no access to the internet, to your files or to each other.

## What it does

- **Point and ask.** Click anything on the page, drag around an area, draw on it, or change a text right there.
- **Versions.** Every change is a new version. Compare two side by side, or bring an old one back.
- **Options.** Ask for three alternatives, look at each in full size and keep one.
- **Questions.** Claude can ask something on the page, and you see each answer applied before choosing.
- **Files.** Save any page as PDF or image.

The interface and the commands come in English and Portuguese. Slate follows your system, and you can change it in Help.

## Install

Slate is made for Linux. Windows and macOS builds exist, but are **experimental**: nobody has checked them on a real machine
yet, and photos, PDF and system notifications are missing there.

On Debian and Ubuntu, install what the window needs:

    sudo apt install libwebkit2gtk-4.1-0

Then get the executable from the releases page, or build it with [Rust](https://rustup.rs):

    sudo apt install libwebkit2gtk-4.1-dev librsvg2-dev
    cargo build --release
    install -D target/release/slate ~/.local/bin/slate

Finally:

    slate install

It adds Slate to the application menu and teaches Claude Code to use it, in `~/.claude/skills/slate`.

## Use

Ask Claude Code: "show me this in HTML". In the window, F1 opens the help.

    slate publish page.html                            # New page
    slate publish page.html --id ID --base 1           # New version
    slate options a.html b.html c.html --id ID --base 1    # Alternatives to choose from
    slate wait ID                                      # Ends when someone asks for something
    slate save ID report.pdf                           # PDF or PNG
    slate --help                                       # The rest

Pages live in `~/.local/share/slate`; change it with `SLATE_DIR`.

## Develop

    cargo test                                     # Core
    cargo build && python3 -m unittest discover -s tests    # Commands, interface and the real window
    cargo fmt && cargo clippy --all-targets
    npx prettier@3 --write web

The Python tests need `python3-gi`, `gir1.2-gtk-3.0`, `gir1.2-webkit2-4.1`, a graphical session and, for the real window,
`gnome-shell`. With `SLATE_WEB=web`, the program reads the interface from the folder instead of its own copy.

Comments and [docs/ARQUITETURA.md](docs/ARQUITETURA.md), which explains how the pieces fit and why, are in Portuguese.
To add a language, translate a copy of `textos/en.json` and list it in `src/texts.rs`.

## License

[MIT](LICENSE). The DM Sans font, in `fontes/`, uses the SIL Open Font License 1.1.
