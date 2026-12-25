//! Slate: publica páginas HTML locais, com versões, e mostra numa janela própria.
//!
//! Cada módulo só conhece os de cima desta lista:
//!
//! | Módulos | O que fazem |
//! | --- | --- |
//! | `error`, `texts`, `assets` | O que todos usam |
//! | `pages` | Lê e confere HTML, sem tocar no acervo |
//! | `disk`, `shelf` | Gravação segura; páginas e versões |
//! | `requests`, `notes`, `presence`, `questions` | O que fica pendurado numa página |
//! | `publishing` | Publicar, restaurar, opções, trocar texto |
//! | `store` | Fachada: é o que servidor, janela e comandos enxergam |
//! | `report`, `export`, `covers`, `desktop`, `session` | Tarefas pontuais sobre a fachada |
//! | `server`, `window`, `cli` | As três portas de entrada |

mod assets;
mod cli;
mod covers;
mod desktop;
mod disk;
mod error;
mod export;
mod notes;
mod pages;
mod presence;
mod publishing;
mod questions;
mod report;
mod requests;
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
