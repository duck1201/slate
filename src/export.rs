//! Página em arquivo. Roda num processo à parte: o desenho precisa de um laço gráfico só dele.

use crate::bundle::bundle;
use crate::error::{Error, Result};
use crate::pages::collect_files;
use crate::screens::LIST;
use crate::store::Store;
use crate::{assets, texts, tr};
use std::ffi::OsStr;
use std::path::{Path, PathBuf};
use std::process::{Command, Stdio};
use std::time::{Duration, Instant};

pub const KINDS: [&str; 3] = ["pdf", "png", "html"];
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
    /// A página inteira no dobro do tamanho, com uma miniatura ao lado.
    Screen,
    /// O mesmo para cada tela a que os menus da página levam. O destino é uma pasta.
    Screens,
}

impl Look {
    pub const NAMES: [&str; 6] = ["pdf", "png", "capa", "miniatura", "tela", "telas"];

    pub fn name(self) -> &'static str {
        match self {
            Look::Pdf => "pdf",
            Look::Whole => "png",
            Look::Cover => "capa",
            Look::Miniature => "miniatura",
            Look::Screen => "tela",
            Look::Screens => "telas",
        }
    }
    pub fn from_name(name: &str) -> Option<Self> {
        [
            Look::Pdf,
            Look::Whole,
            Look::Cover,
            Look::Miniature,
            Look::Screen,
            Look::Screens,
        ]
        .into_iter()
        .find(|look| look.name() == name)
    }
}

/// A página inteira, funcionando, num arquivo só.
pub fn write_html(store: &Store, id: &str, number: u32, target: &Path) -> Result<()> {
    let (files, _) = collect_files(&store.version_dir(id, Some(number))?)?;
    Ok(std::fs::write(target, bundle(&files)?)?)
}

/// O que muda em relação à página como ela abre.
#[derive(Debug, Default, Clone)]
pub struct Scene<'a> {
    /// Largura e altura da tela, em px da página.
    pub size: Option<(u32, u32)>,
    /// O HTML de um instante, no lugar do publicado.
    pub portrait: Option<&'a Path>,
    /// Sem dobrar o tamanho: para uma sessão ler, nitidez a mais só custa tokens.
    pub plain: bool,
}

/// Desenha em outro processo e devolve o caminho do arquivo pronto.
pub fn export_file(
    store: &Store,
    id: &str,
    number: u32,
    kind: &str,
    target: &Path,
) -> Result<PathBuf> {
    if !KINDS.contains(&kind) {
        return Err(Error::new(tr!("file_kinds", kinds = KINDS.join(", "))));
    }
    store.version_dir(id, Some(number))?;
    let target = std::path::absolute(target)?;
    if target.exists() {
        return Err(Error::new(tr!("target_exists", path = target.display())));
    }
    match Look::from_name(kind) {
        Some(look) => draw_apart(store, id, &number.to_string(), &target, look)?,
        None => write_html(store, id, number, &target)?,
    }
    Ok(target)
}

pub fn draw_apart(store: &Store, id: &str, what: &str, target: &Path, look: Look) -> Result<()> {
    draw_scene(store, id, what, target, look, &Scene::default())
}

pub fn draw_scene(
    store: &Store,
    id: &str,
    what: &str,
    target: &Path,
    look: Look,
    scene: &Scene,
) -> Result<()> {
    let done = match look {
        Look::Screens => target.join(LIST),
        _ => target.to_owned(),
    };
    let mut command = match look {
        // a capa não tem pressa, e a volta pelas telas não pode engasgar a janela. A miniatura a pessoa está esperando
        Look::Cover | Look::Screens if cfg!(unix) => {
            let mut slow = Command::new("nice");
            slow.args(["-n", if look == Look::Cover { "15" } else { "10" }])
                .arg(assets::program());
            slow
        }
        _ => Command::new(assets::program()),
    };
    command
        .args(["desenhar", id, what])
        .arg(target)
        .args(["--feitio", look.name()])
        .args(
            scene
                .portrait
                .iter()
                .flat_map(|path| [OsStr::new("--retrato"), path.as_os_str()]),
        )
        .args(scene.size.iter().flat_map(|(wide, tall)| {
            [
                "--largura".into(),
                wide.to_string(),
                "--altura".into(),
                tall.to_string(),
            ]
        }))
        .args(scene.plain.then_some("--simples"))
        .env("SLATE_DIR", &store.root)
        .env("SLATE_LANG", texts::language())
        .env("LC_ALL", "C.UTF-8") // a impressora "arquivo" do GTK só atende pelo nome em inglês
        .env("LANGUAGE", "C")
        .env("WEBKIT_DISABLE_COMPOSITING_MODE", "1")
        .stdin(Stdio::null())
        .stdout(Stdio::null())
        .stderr(Stdio::piped());
    // o que saiu pela metade não serve. A pasta das telas é de quem pediu, e é nela que fica dito o que houve
    let give_up = || {
        if look != Look::Screens {
            crate::disk::remove(target);
        }
    };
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
            give_up();
            return Err(Error::new(tr!("too_slow")));
        }
        std::thread::sleep(Duration::from_millis(20));
    };
    if status.success() && done.is_file() {
        return Ok(());
    }
    give_up();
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
