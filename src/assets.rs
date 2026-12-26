//! O que acompanha o programa vai dentro do executável. `SLATE_WEB` aponta para a pasta `web` de quem está mexendo nela.

use include_dir::{Dir, include_dir};
use std::borrow::Cow;
use std::path::{Path, PathBuf};
use std::sync::OnceLock;
use std::time::SystemTime;

static WEB: Dir = include_dir!("$CARGO_MANIFEST_DIR/web");
pub static FONT: &[u8] = include_bytes!("../fontes/DMSans.woff2");
pub static ICON: &str = include_str!("../icones/slate.svg");

pub const SKILL: [(&str, &str); 2] = [
    ("SKILL.md", include_str!("../skill/SKILL.md")),
    ("advanced.md", include_str!("../skill/advanced.md")),
];

pub fn web(name: &str) -> Option<Cow<'static, [u8]>> {
    if name
        .split('/')
        .any(|part| part.is_empty() || part.starts_with('.'))
    {
        return None;
    }
    match std::env::var_os("SLATE_WEB") {
        Some(folder) => std::fs::read(PathBuf::from(folder).join(name))
            .ok()
            .map(Cow::Owned),
        None => WEB
            .get_file(name)
            .map(|file| Cow::Borrowed(file.contents())),
    }
}

/// Onde o programa está. Guardado no começo: depois de uma atualização o sistema já não sabe dizer.
pub fn program() -> &'static PathBuf {
    static PROGRAM: OnceLock<PathBuf> = OnceLock::new();
    PROGRAM.get_or_init(|| {
        let own = std::env::current_exe().unwrap_or_else(|_| PathBuf::from("slate"));
        appimage(&own).unwrap_or(own)
    })
}

/// O que o AppImage muda à nossa volta (pacotes/AppRun) é só nosso: o programa que se abre daqui não pode herdar.
pub fn leave_appimage(command: &mut std::process::Command) {
    let own = std::env::current_exe().unwrap_or_default();
    if appimage(&own).is_none() {
        return;
    }
    for name in [
        "APPDIR",
        "APPIMAGE",
        "ARGV0",
        "GIO_MODULE_DIR",
        "GSETTINGS_SCHEMA_DIR",
        "GTK_PATH",
    ] {
        command.env_remove(name);
    }
    command.current_dir("/"); // preso à pasta da imagem, ele não a deixaria fechar
}

/// Num AppImage o programa roda de uma pasta que some quando ele termina: quem fica é o arquivo da imagem. As variáveis
/// passam de pai para filho, e só valem se a pasta delas for a nossa.
fn appimage(own: &Path) -> Option<PathBuf> {
    let folder = PathBuf::from(std::env::var_os("APPDIR")?)
        .canonicalize()
        .ok()?;
    let image = std::env::var_os("APPIMAGE").filter(|path| !path.is_empty())?;
    own.starts_with(folder).then(|| image.into())
}

/// Muda quando o programa é atualizado com a janela aberta. Vazio enquanto o arquivo está sendo trocado.
pub fn stamp() -> Option<(SystemTime, u64)> {
    let about = std::fs::metadata(program()).ok()?;
    Some((about.modified().ok()?, about.len()))
}
