//! Gravação segura: um processo por vez, e nada pela metade nem depois de queda de energia.

use crate::error::{Error, Result};
use crate::tr;
use serde::Serialize;
use serde::de::DeserializeOwned;
use std::collections::BTreeMap;
use std::fs::{self, File};
use std::io::{ErrorKind, Write};
use std::path::{Path, PathBuf};

/// Nome publicado: arquivo de origem.
pub type Files = BTreeMap<String, PathBuf>;

pub fn token(bytes: usize) -> String {
    let mut raw = vec![0u8; bytes];
    getrandom::fill(&mut raw).expect("sem sorteio do sistema");
    raw.iter().map(|byte| format!("{byte:02x}")).collect()
}

pub fn to_json(data: &impl Serialize) -> String {
    let mut out = Vec::new();
    let look = serde_json::ser::PrettyFormatter::with_indent(b" ");
    data.serialize(&mut serde_json::Serializer::with_formatter(&mut out, look))
        .expect("json");
    String::from_utf8(out).expect("json")
}

/// Apaga sem reclamar do que já não existe.
pub fn remove(path: &Path) {
    let _ = if path.is_dir() {
        fs::remove_dir_all(path)
    } else {
        fs::remove_file(path)
    };
}

/// Quantos bytes ocupa, com tudo o que há dentro.
pub fn size(path: &Path) -> u64 {
    let entries = fs::read_dir(path).into_iter().flatten().flatten();
    entries
        .map(|entry| match entry.metadata() {
            Ok(about) if about.is_dir() => size(&entry.path()),
            Ok(about) => about.len(),
            Err(_) => 0,
        })
        .sum()
}

#[derive(Clone)]
pub struct Disk {
    pub root: PathBuf,
}

impl Disk {
    pub fn new(root: &Path) -> Result<Self> {
        fs::create_dir_all(root)?;
        Ok(Self {
            root: std::path::absolute(root)?,
        })
    }

    /// A trava solta quando o valor sai de cena.
    pub fn lock(&self) -> Result<File> {
        let handle = File::create(self.root.join(".lock"))?;
        handle.lock()?;
        Ok(handle)
    }

    /// Muda a cada gravação. É um arquivo só, para a janela poder olhar sempre sem varrer o acervo.
    pub fn signature(&self) -> String {
        fs::read_to_string(self.root.join(".marca")).unwrap_or_default()
    }

    pub fn touch(&self) -> Result<()> {
        Self::replace(&self.root.join(".marca"), &token(8), false)
    }

    /// `durable`: sem isto uma queda de energia pode deixar o arquivo vazio.
    pub fn replace(path: &Path, text: &str, durable: bool) -> Result<()> {
        let draft = path.with_file_name(format!(".novo{}", token(6)));
        let written =
            Self::write(&draft, text, durable).and_then(|()| Ok(fs::rename(&draft, path)?));
        if written.is_err() {
            remove(&draft);
        }
        written
    }

    fn write(path: &Path, text: &str, durable: bool) -> Result<()> {
        let mut options = fs::OpenOptions::new();
        options.write(true).create_new(true);
        #[cfg(unix)]
        std::os::unix::fs::OpenOptionsExt::mode(&mut options, 0o600);
        let mut handle = options.open(path)?;
        handle.write_all(text.as_bytes())?;
        if durable {
            handle.sync_all()?;
        }
        Ok(())
    }

    /// Grava e avisa a janela.
    pub fn write_json(&self, path: &Path, data: &impl Serialize) -> Result<()> {
        Self::replace(path, &to_json(data), true)?;
        self.touch()
    }

    /// `None` quando o arquivo não existe.
    pub fn read_json<T: DeserializeOwned>(path: &Path) -> Result<Option<T>> {
        let text = match fs::read(path) {
            Ok(raw) => raw,
            Err(error) if error.kind() == ErrorKind::NotFound => return Ok(None),
            Err(error) => return Err(error.into()),
        };
        let broken = |error: serde_json::Error| {
            Error::new(tr!("broken_file", path = path.display(), reason = error))
        };
        serde_json::from_slice(&text).map(Some).map_err(broken)
    }

    /// Copia os arquivos para uma pasta provisória, já garantidos no disco.
    pub fn stage(folder: &Path, files: &Files) -> Result<PathBuf> {
        let staging = folder.join(format!(".nova{}", token(6)));
        fs::create_dir_all(&staging)?;
        let copied = Self::copy(&staging, files);
        if copied.is_err() {
            remove(&staging);
        }
        copied.map(|()| staging)
    }

    fn copy(staging: &Path, files: &Files) -> Result<()> {
        for (name, origin) in files {
            let target = staging.join(name);
            fs::create_dir_all(target.parent().expect("pasta"))?;
            let mut copy = File::create(&target)?;
            copy.write_all(&fs::read(origin)?)?;
            copy.sync_all()?;
        }
        Ok(())
    }
}
