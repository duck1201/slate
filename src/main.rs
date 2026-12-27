//! Slate: publica páginas HTML locais, com versões, e mostra numa janela própria.
//!
//! Cada módulo só conhece os de cima desta lista:
//!
//! | Módulos | O que fazem |
//! | --- | --- |
//! | `error`, `texts`, `assets` | O que todos usam |
//! | `pages`, `book`, `bundle` | Lê e confere HTML; monta o PDF e o HTML de um arquivo só. Sem tocar no acervo |
//! | `disk`, `shelf` | Gravação segura; páginas e versões |
//! | `requests`, `notes`, `presence`, `questions` | O que fica pendurado numa página |
//! | `publishing` | Publicar, restaurar, opções, trocar texto |
//! | `store` | Fachada: é o que servidor, janela e comandos enxergam |
//! | `report`, `export`, `screens`, `covers`, `desktop`, `session` | Tarefas pontuais sobre a fachada |
//! | `server`, `window`, `cli` | As três portas de entrada |

mod assets;
mod book;
mod bundle;
mod cli;
mod covers;
mod desktop;
mod disk;
mod error;
mod export;
mod markup;
mod notes;
mod pages;
mod presence;
mod publishing;
mod questions;
mod report;
mod requests;
mod screens;
mod server;
mod session;
mod shelf;
mod store;
mod texts;
mod window;

fn main() {
    assets::program(); // guarda onde o programa está antes que uma atualização mude isso
    if let Err(error) = cli::run(std::env::args_os()) {
        eprintln!("{}", tr!("error", text = error));
        std::process::exit(error.exit_code());
    }
}
