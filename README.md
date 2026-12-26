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

Download from the [latest release](https://github.com/duck1201/slate/releases/latest):

| System | File |
| --- | --- |
| Debian 12, Ubuntu 22.04 or newer | `slate_VERSION_amd64.deb`, with `sudo apt install ./slate_*.deb` |
| Fedora, openSUSE | `slate-VERSION-1.x86_64.rpm`, with `sudo dnf install ./slate-*.rpm` or `sudo zypper install ./slate-*.rpm` |
| Any other Linux with a desktop | `Slate-x86_64.AppImage`, which brings its own WebKit. Make it executable, and name it `slate` in your `PATH` |
| Windows 10 and 11, **experimental** | `slate-windows-x86_64-experimental-setup.exe`, or the `.zip` |
| macOS 11 or newer, **experimental** | `slate-macos-universal-experimental.pkg`, or the `.tar.gz` |

`SHA256SUMS`, on the same page, has the checksum of each file. Everything for Linux is x86-64.

Slate is made for Linux. On Windows and macOS it opens and shows pages, but nobody has used it there day to day yet, and photos, PDF and
system notifications are missing. Those files are not signed, so the system warns before opening them: on Windows, choose
"More info" and "Run anyway"; on macOS, allow it in System Settings, Privacy & Security.

Or build it with [Rust](https://rustup.rs):

    sudo apt install build-essential libwebkit2gtk-4.1-dev librsvg2-dev
    git clone https://github.com/duck1201/slate && cd slate
    cargo build --release
    install -D target/release/slate ~/.local/bin/slate

Finally:

    slate install

It adds Slate to the application menu and teaches Claude Code to use it, in `~/.claude/skills/slate`. If the command is not
found, add `~/.local/bin` to your `PATH`.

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
To add a language, translate a copy of `textos/en.json` and list it in `src/texts.rs`. See also
[CONTRIBUTING.md](CONTRIBUTING.md) and [CHANGELOG.md](CHANGELOG.md).

## License

[MIT](LICENSE). The DM Sans font, in `fontes/`, uses the SIL Open Font License 1.1.
