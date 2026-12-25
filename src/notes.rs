//! O que a janela guarda ao lado da página: a memória dela e os pedidos ainda não enviados.

use crate::disk::{Disk, remove, to_json};
use crate::error::{Error, Result};
use crate::requests::MAX_WISHES;
use crate::shelf::Shelf;
use crate::tr;
use serde_json::{Value, json};

const MAX_MEMORY: usize = 256 * 1024;

#[derive(Clone)]
pub struct Notes {
    shelf: Shelf,
}

impl Notes {
    pub fn new(shelf: Shelf) -> Self {
        Self { shelf }
    }

    /// Não avisa a janela: é ela mesma quem escreve aqui.
    fn save(&self, id: &str, name: &str, data: &Value, empty: bool) -> Result<()> {
        let text = to_json(data);
        if text.len() > MAX_MEMORY {
            return Err(Error::new(tr!("memory_full", limit = MAX_MEMORY / 1024)));
        }
        let _lock = self.shelf.disk.lock()?;
        let path = self.shelf.folder(id)?.join(name);
        if empty {
            remove(&path);
            return Ok(());
        }
        Disk::replace(&path, &text, true)
    }

    fn load(&self, id: &str, name: &str, empty: Value) -> Result<Value> {
        Ok(Disk::read_json(&self.shelf.folder(id)?.join(name))?.unwrap_or(empty))
    }

    pub fn memory(&self, id: &str) -> Result<Value> {
        self.load(id, "memoria.json", json!({}))
    }

    pub fn remember(&self, id: &str, data: &Value) -> Result<()> {
        let fields = data
            .as_object()
            .ok_or_else(|| Error::new(tr!("bad_memory")))?;
        self.save(id, "memoria.json", data, fields.is_empty())
    }

    pub fn drafts(&self, id: &str) -> Result<Value> {
        self.load(id, "rascunhos.json", json!([]))
    }

    pub fn keep_drafts(&self, id: &str, items: &Value) -> Result<()> {
        let list = items.as_array().filter(|list| list.len() <= MAX_WISHES);
        let list = list.ok_or_else(|| Error::new(tr!("bad_drafts")))?;
        self.save(id, "rascunhos.json", items, list.is_empty())
    }
}
