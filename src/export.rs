//! Página em arquivo. Roda num processo à parte: o desenho precisa de um laço gráfico só dele.

use crate::desktop::{downloads_folder, free_name};
use crate::error::{Error, Result};
use crate::pages::slugify;
use crate::store::Store;
use crate::{assets, texts, tr};
use std::path::{Path, PathBuf};
use std::process::{Command, Stdio};
use std::time::{Duration, Instant};

const KINDS: [&str; 2] = ["pdf", "png"];
const LIMIT: Duration = Duration::from_secs(60);

/// O que fazer com a página desenhada.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Look {
    Pdf,
    /// A página inteira.
    Whole,
    /// O alto da página, bem pequeno, para a lista.
    Cover,
    /// A primeira tela inteira, para comparar as opções.
    Miniature,
}

impl Look {
    pub const NAMES: [&str; 4] = ["pdf", "png", "capa", "miniatura"];

    pub fn name(self) -> &'static str {
        match self {
            Look::Pdf => "pdf",
            Look::Whole => "png",
            Look::Cover => "capa",
            Look::Miniature => "miniatura",
        }
    }
    pub fn from_name(name: &str) -> Option<Self> {
        [Look::Pdf, Look::Whole, Look::Cover, Look::Miniature]
            .into_iter()
            .find(|look| look.name() == name)
    }
}

/// Desenha em outro processo e devolve o caminho do arquivo pronto.
pub fn export_file(
    store: &Store,
    id: &str,
    number: u32,
    kind: &str,
    target: Option<&Path>,
) -> Result<PathBuf> {
    let look = Look::from_name(kind).filter(|look| KINDS.contains(&look.name()));
    let look = look.ok_or_else(|| Error::new(tr!("file_kinds", kinds = KINDS.join(", "))))?;
    let page = store.get(id)?;
    store.version_dir(id, Some(number))?;
    let target = match target {
        Some(path) => std::path::absolute(path)?,
        None => {
            free_name(downloads_folder().join(format!("{}-v{number}.{kind}", slugify(&page.title))))
        }
    };
    if target.exists() {
        return Err(Error::new(tr!("target_exists", path = target.display())));
    }
    draw_apart(store, id, &number.to_string(), &target, look)?;
    Ok(target)
}

pub fn draw_apart(store: &Store, id: &str, what: &str, target: &Path, look: Look) -> Result<()> {
    let mut command = match look {
        // a capa não tem pressa; a miniatura a pessoa está esperando na tela
        Look::Cover if cfg!(unix) => {
            let mut slow = Command::new("nice");
            slow.args(["-n", "15"]).arg(assets::program());
            slow
        }
        _ => Command::new(assets::program()),
    };
    command
        .args(["desenhar", id, what])
        .arg(target)
        .args(["--feitio", look.name()])
        .env("SLATE_DIR", &store.root)
        .env("SLATE_LANG", texts::language())
        .env("LC_ALL", "C.UTF-8") // a impressora "arquivo" do GTK só atende pelo nome em inglês
        .env("LANGUAGE", "C")
        .env("WEBKIT_DISABLE_COMPOSITING_MODE", "1")
        .stdin(Stdio::null())
        .stdout(Stdio::null())
        .stderr(Stdio::piped());
    let (mut child, begin) = (command.spawn()?, Instant::now());
    let mut errors = child.stderr.take().expect("stderr");
    let reader = std::thread::spawn(move || {
        let mut text = String::new();
        let _ = std::io::Read::read_to_string(&mut errors, &mut text);
        text
    });
    let status = loop {
        if let Some(status) = child.try_wait()? {
            break status;
        }
        if begin.elapsed() > LIMIT {
            let _ = child.kill();
            let _ = child.wait();
            crate::disk::remove(target);
            return Err(Error::new(tr!("too_slow")));
        }
        std::thread::sleep(Duration::from_millis(20));
    };
    if status.success() && target.is_file() {
        return Ok(());
    }
    crate::disk::remove(target); // o que saiu pela metade não serve
    let said = reader.join().unwrap_or_default();
    let reason = said
        .lines()
        .rev()
        .find(|line| !line.trim().is_empty())
        .unwrap_or("?")
        .trim()
        .to_owned();
    Err(Error::new(tr!("not_drawn", reason = reason)))
}
