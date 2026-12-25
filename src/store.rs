//! Fachada do acervo: monta as peças e junta o que servidor, janela e comandos usam.

use crate::disk::Disk;
use crate::error::Result;
use crate::notes::Notes;
use crate::presence::Presence;
use crate::publishing::Publisher;
use crate::questions::Questions;
use crate::requests::RequestBox;
use crate::shelf::Shelf;
use serde_json::{Value, json};
use std::ops::Deref;
use std::path::{Path, PathBuf};

#[derive(Clone)]
pub struct Store {
    pub shelf: Shelf,
    pub requests: RequestBox,
    pub notes: Notes,
    pub presence: Presence,
    pub publisher: Publisher,
    pub questions: Questions,
}

/// Páginas e versões são o miolo do acervo: `store.get(id)` em vez de `store.shelf.get(id)`.
impl Deref for Store {
    type Target = Shelf;
    fn deref(&self) -> &Shelf {
        &self.shelf
    }
}

pub fn data_folder() -> PathBuf {
    let home = std::env::home_dir().unwrap_or_default();
    let asked = std::env::var_os("XDG_DATA_HOME")
        .filter(|path| !path.is_empty())
        .map(PathBuf::from);
    asked.unwrap_or_else(|| match std::env::consts::OS {
        "windows" => std::env::var_os("LOCALAPPDATA").map_or(home, PathBuf::from),
        "macos" => home.join("Library/Application Support"),
        _ => home.join(".local/share"),
    })
}

const LANGUAGE: &str = ".idioma";

fn usual_root() -> PathBuf {
    let asked = std::env::var_os("SLATE_DIR").filter(|path| !path.is_empty());
    asked.map_or_else(|| data_folder().join("slate"), PathBuf::from)
}

/// O idioma que a pessoa escolheu na janela.
pub fn chosen_language() -> Option<String> {
    let name = std::fs::read_to_string(usual_root().join(LANGUAGE)).ok()?;
    Some(name.trim().to_owned())
}

impl Store {
    pub fn open() -> Result<Self> {
        Self::at(&usual_root())
    }

    pub fn keep_language(&self, name: &str) -> Result<()> {
        Disk::replace(&self.root.join(LANGUAGE), name, false)
    }

    pub fn at(root: &Path) -> Result<Self> {
        let shelf = Shelf::new(Disk::new(root)?)?;
        let requests = RequestBox::new(shelf.clone());
        Ok(Self {
            notes: Notes::new(shelf.clone()),
            presence: Presence::new(shelf.clone()),
            publisher: Publisher::new(shelf.clone(), requests.clone()),
            questions: Questions::new(shelf.clone(), requests.clone()),
            requests,
            shelf,
        })
    }

    /// Todas as páginas com o que está pendurado nelas, para a janela. Um arquivo ruim não esconde as outras.
    pub fn overview(&self) -> Vec<Value> {
        let look = |page: crate::shelf::Page| {
            let mut whole = json!(page);
            whole["pedidos"] = json!(self.requests.list(&page.id).unwrap_or_default());
            whole["rascunhos"] = self.notes.drafts(&page.id).unwrap_or_else(|_| json!([]));
            whole["ouvindo"] = json!(self.presence.listening(&page.id));
            whole
        };
        self.list().into_iter().map(look).collect()
    }
}
