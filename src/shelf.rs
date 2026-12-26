//! Páginas e versões no disco: uma pasta por página, com meta.json e uma subpasta imutável por versão.

use crate::disk::{Disk, remove};
use crate::error::{Error, Result};
use crate::tr;
use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};
use std::fs;
use std::path::{Path, PathBuf};

pub const OPTION_KEYS: [&str; 4] = ["a", "b", "c", "d"];

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct Version {
    pub n: u32,
    pub created: String,
    #[serde(default)]
    pub note: String,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct Choice {
    pub key: String,
    #[serde(default)]
    pub note: String,
}

/// Opções na mesa, até a pessoa escolher uma.
#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct Offer {
    pub token: String,
    #[serde(default)]
    pub done: Vec<u32>,
    pub items: Vec<Choice>,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct Answer {
    pub text: String,
    #[serde(default)]
    pub css: String,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct Question {
    pub token: String,
    pub text: String,
    #[serde(default, rename = "where")]
    pub place: String,
    pub answers: Vec<Answer>,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct Page {
    pub id: String,
    pub title: String,
    #[serde(default)]
    pub project: String,
    #[serde(default)]
    pub created: String,
    pub updated: String,
    pub live: u32,
    pub versions: Vec<Version>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub options: Option<Offer>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub question: Option<Question>,
    /// Quando foi para a lixeira.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub deleted: Option<String>,
    /// Campos de versões futuras do programa passam sem se perder.
    #[serde(flatten)]
    pub rest: Map<String, Value>,
}

pub fn now() -> String {
    let now = time::OffsetDateTime::now_utc();
    let (day, hour) = (now.date(), now.time());
    let (month, second) = (u8::from(day.month()), hour.second());
    format!(
        "{:04}-{month:02}-{:02}T{:02}:{:02}:{second:02}+00:00",
        day.year(),
        day.day(),
        hour.hour(),
        hour.minute()
    )
}

fn valid_id(id: &str) -> bool {
    let plain = |byte: u8| byte.is_ascii_lowercase() || byte.is_ascii_digit();
    (1..=64).contains(&id.len())
        && plain(id.as_bytes()[0])
        && id.bytes().all(|byte| plain(byte) || byte == b'-')
}

#[derive(Clone)]
pub struct Shelf {
    pub disk: Disk,
    pub root: PathBuf,
    trash: PathBuf,
}

impl Shelf {
    pub fn new(disk: Disk) -> Result<Self> {
        let (root, trash) = (disk.root.clone(), disk.root.join(".lixeira"));
        fs::create_dir_all(&trash)?;
        Ok(Self { disk, root, trash })
    }

    fn read(path: &Path) -> Result<Page> {
        let lost = || Error::missing(tr!("no_page", id = path.display()));
        Disk::read_json(path)?.ok_or_else(lost)
    }

    fn folder_in(&self, base: &Path, id: &str) -> Result<PathBuf> {
        if !valid_id(id) {
            return Err(Error::missing(tr!("bad_id", id = id)));
        }
        let folder = base.join(id);
        if !folder.join("meta.json").is_file() {
            return Err(Error::missing(tr!("no_page", id = id)));
        }
        Ok(folder)
    }

    pub fn folder(&self, id: &str) -> Result<PathBuf> {
        self.folder_in(&self.root, id)
    }

    pub fn get(&self, id: &str) -> Result<Page> {
        Self::read(&self.folder(id)?.join("meta.json"))
    }

    pub fn write(&self, page: &Page) -> Result<()> {
        self.disk
            .write_json(&self.root.join(&page.id).join("meta.json"), page)
    }

    /// Uma página apagada agora mesmo, ou estragada, não esconde as outras.
    fn pages(base: &Path) -> Vec<Page> {
        let mut pages: Vec<Page> = fs::read_dir(base)
            .into_iter()
            .flatten()
            .flatten()
            .filter(|entry| entry.file_name().to_str().is_some_and(valid_id))
            .filter_map(|entry| Self::read(&entry.path().join("meta.json")).ok())
            .collect();
        pages.sort_by(|one, other| (&other.updated, &other.id).cmp(&(&one.updated, &one.id)));
        pages
    }

    pub fn list(&self) -> Vec<Page> {
        Self::pages(&self.root)
    }

    /// A apagada por último vem primeiro.
    pub fn trashed(&self) -> Vec<Page> {
        let mut pages = Self::pages(&self.trash);
        pages.sort_by_cached_key(|page| {
            std::cmp::Reverse(page.deleted.as_ref().unwrap_or(&page.updated).clone())
        });
        pages
    }

    pub fn trashed_folder(&self, id: &str) -> Result<PathBuf> {
        self.folder_in(&self.trash, id)
    }

    pub fn version_dir(&self, id: &str, number: Option<u32>) -> Result<PathBuf> {
        let page = self.get(id)?;
        let number = number.unwrap_or(page.live);
        if !page.versions.iter().any(|version| version.n == number) {
            return Err(Error::missing(tr!("no_version", id = id, number = number)));
        }
        Ok(self.root.join(id).join(format!("v{number}")))
    }

    pub fn option_dir(&self, id: &str, key: &str) -> Result<PathBuf> {
        let page = self.get(id)?;
        if !page
            .options
            .iter()
            .flat_map(|offer| &offer.items)
            .any(|item| item.key == key)
        {
            return Err(Error::missing(tr!("no_option", id = id, key = key)));
        }
        Ok(self.root.join(id).join("opcoes").join(key))
    }

    pub fn delete(&self, id: &str) -> Result<()> {
        let _lock = self.disk.lock()?;
        let folder = self.folder(id)?;
        // uma página estragada também pode ir embora, só que sem a data
        if let Ok(mut page) = self.get(id) {
            page.deleted = Some(now());
            self.write(&page)?;
        }
        fs::rename(folder, self.trash.join(id))?;
        self.disk.touch()
    }

    pub fn recover(&self, id: &str) -> Result<()> {
        let _lock = self.disk.lock()?;
        fs::rename(self.trashed_folder(id)?, self.root.join(id))?;
        if let Ok(mut page) = self.get(id) {
            page.deleted = None;
            self.write(&page)?;
        }
        self.disk.touch()
    }

    /// Sem volta: some do disco a pasta e as imagens que o programa fez dela. Só vale para o que já está na lixeira.
    pub fn erase(&self, id: &str) -> Result<()> {
        let _lock = self.disk.lock()?;
        fs::remove_dir_all(self.trashed_folder(id)?)?;
        for path in self.pictures() {
            if owner(&path) == Some(id) {
                remove(&path);
            }
        }
        self.disk.touch()
    }

    /// Onde `covers` guarda as imagens das páginas: `id-versão.png`.
    pub fn pictures_folder(&self) -> PathBuf {
        self.root.join(".capas")
    }

    pub fn pictures(&self) -> Vec<PathBuf> {
        let entries = fs::read_dir(self.pictures_folder())
            .into_iter()
            .flatten()
            .flatten();
        entries
            .map(|entry| entry.path())
            .filter(|path| path.extension().is_some_and(|kind| kind == "png"))
            .collect()
    }

    pub fn export(&self, id: &str, target: &Path, number: Option<u32>) -> Result<PathBuf> {
        let source = self.version_dir(id, number)?;
        if target.exists() {
            return Err(Error::new(tr!("target_exists", path = target.display())));
        }
        copy_tree(&source, target)?;
        Ok(target.to_owned())
    }
}

/// O id da página no nome da imagem.
pub fn owner(path: &Path) -> Option<&str> {
    Some(path.file_stem()?.to_str()?.rsplit_once('-')?.0)
}

fn copy_tree(source: &Path, target: &Path) -> Result<()> {
    fs::create_dir_all(target)?;
    for entry in fs::read_dir(source)? {
        let entry = entry?;
        let (from, to) = (entry.path(), target.join(entry.file_name()));
        if from.is_dir() {
            copy_tree(&from, &to)?
        } else {
            fs::copy(&from, &to).map(|_| ())?
        }
    }
    Ok(())
}
