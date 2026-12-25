//! O computador em volta: abrir arquivos, pasta de downloads e menu de aplicativos.

use crate::assets;
use crate::error::Result;
use crate::store::data_folder;
use std::fs;
use std::path::{Path, PathBuf};
use std::process::{Command, Stdio};

/// Abre com o programa padrão um arquivo, uma pasta ou um endereço.
pub fn open_with_system(what: &str) {
    let mut opener = match std::env::consts::OS {
        "windows" => Command::new("explorer"),
        "macos" => Command::new("open"),
        _ => Command::new("xdg-open"),
    };
    let started = opener
        .arg(what)
        .stdin(Stdio::null())
        .stdout(Stdio::null())
        .stderr(Stdio::null())
        .spawn();
    if let Ok(mut child) = started {
        std::thread::spawn(move || child.wait());
    }
}

pub fn downloads_folder() -> PathBuf {
    let home = std::env::home_dir().unwrap_or_default();
    let asked = Command::new("xdg-user-dir").arg("DOWNLOAD").output().ok();
    let named = asked.map(|out| PathBuf::from(String::from_utf8_lossy(&out.stdout).trim()));
    // sem pasta configurada, ele responde a pasta pessoal
    let named = named.filter(|path| *path != home).unwrap_or_default();
    [named, home.join("Downloads")]
        .into_iter()
        .find(|path| path.is_dir())
        .unwrap_or(home)
}

/// O próprio caminho ou, se já existir, o primeiro 'nome (1)', 'nome (2)' livre.
pub fn free_name(wanted: PathBuf) -> PathBuf {
    let stem = wanted
        .file_stem()
        .unwrap_or_default()
        .to_string_lossy()
        .into_owned();
    let kind = wanted
        .extension()
        .map(|kind| format!(".{}", kind.to_string_lossy()))
        .unwrap_or_default();
    let others = (1..).map(|count| wanted.with_file_name(format!("{stem} ({count}){kind}")));
    std::iter::once(wanted.clone())
        .chain(others)
        .find(|path| !path.exists())
        .unwrap_or(wanted.clone())
}

/// Ensina o Claude Code a usar o Slate. Uma skill que é atalho para outra pasta fica como está.
pub fn install_skill() -> Result<PathBuf> {
    let folder = std::env::home_dir()
        .unwrap_or_default()
        .join(".claude/skills/slate");
    if !folder.is_symlink() {
        fs::create_dir_all(&folder)?;
        for (name, text) in assets::SKILL {
            fs::write(folder.join(name), text)?;
        }
    }
    Ok(folder)
}

/// Põe o Slate no menu de aplicativos. Pode rodar de novo à vontade.
pub fn install() -> Result<PathBuf> {
    let (entry, theme) = (
        data_folder().join("applications/slate.desktop"),
        data_folder().join("icons/hicolor"),
    );
    let icon = theme.join("scalable/apps/slate.svg");
    fs::create_dir_all(icon.parent().unwrap_or(Path::new("/")))?;
    fs::write(&icon, assets::ICON)?;
    // é pela data da pasta que o GNOME percebe que o ícone mudou
    let _ =
        fs::File::open(&theme).and_then(|folder| folder.set_modified(std::time::SystemTime::now()));
    fs::create_dir_all(entry.parent().unwrap_or(Path::new("/")))?;
    let program = assets::program().display();
    fs::write(
        &entry,
        format!(
            "[Desktop Entry]\nType=Application\nName=Slate\nComment=Pages made by Claude\n\
             Comment[pt]=Páginas feitas pelo Claude\nExec=\"{program}\" abrir\nIcon=slate\nTerminal=false\n\
             Categories=Development;\nStartupWMClass=slate\nStartupNotify=false\n"
        ),
    )?;
    let _ = Command::new("update-desktop-database")
        .arg(entry.parent().unwrap_or(&entry))
        .output();
    Ok(entry)
}
