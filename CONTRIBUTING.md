# Contributing

Bug reports and ideas are welcome in the [issues](https://github.com/duck1201/slate/issues). For anything bigger than a fix,
open an issue first. Security problems go through [SECURITY.md](SECURITY.md) instead.

## Setup

On Debian or Ubuntu, with [Rust](https://rustup.rs) installed:

    sudo apt install build-essential libwebkit2gtk-4.1-dev librsvg2-dev python3-gi python3-gi-cairo \
      gir1.2-gtk-3.0 gir1.2-webkit2-4.1 poppler-utils gnome-shell
    cargo build

`SLATE_DIR=/tmp/slate SLATE_WEB=web target/debug/slate open` uses a separate collection of pages, and reads the interface from
the folder, so your own pages stay out of it.

[docs/ARQUITETURA.md](docs/ARQUITETURA.md), in Portuguese, explains how the pieces fit. Read "Decisões que custaram caro" there
before simplifying something that looks odd: it is probably on that list.

## Before a pull request

    cargo fmt --check
    cargo clippy --all-targets -- -D warnings
    cargo test
    cargo build && python3 -m unittest discover -s tests
    npx prettier@3 --check web

The Python tests take about eight minutes and need a graphical session. Nothing runs on its own on GitHub, so say in the pull
request what you ran and what you left out.

- **Every fix and every feature comes with a test, in the same commit.** For a fix, the test must fail without it.
- Never skip or loosen a test to make it pass.
- What no test can reach goes under "Conferir à mão" in `docs/ARQUITETURA.md`.
- Comments are in Portuguese, commit messages in English.
- A new text on the screen needs its translation in `textos/en.json`. A test points out what is missing.
