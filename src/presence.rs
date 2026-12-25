//! Quem está esperando pedidos de uma página. A trava some sozinha se a sessão morrer.

use crate::error::{Error, Result};
use crate::shelf::Shelf;
use crate::tr;
use std::collections::BTreeSet;
use std::fs::{self, File, TryLockError};
use std::thread::sleep;
use std::time::Duration;

#[derive(Clone)]
pub struct Presence {
    shelf: Shelf,
}

impl Presence {
    pub fn new(shelf: Shelf) -> Self {
        Self { shelf }
    }

    pub fn listening(&self, id: &str) -> bool {
        let handle = File::open(self.shelf.root.join(id).join(".ouvindo"));
        handle.is_ok_and(|handle| matches!(handle.try_lock_shared(), Err(TryLockError::WouldBlock)))
    }

    pub fn listeners(&self) -> BTreeSet<String> {
        let folders = fs::read_dir(&self.shelf.root)
            .into_iter()
            .flatten()
            .flatten();
        let names = folders.filter_map(|entry| entry.file_name().into_string().ok());
        names
            .filter(|name| !name.starts_with('.') && self.listening(name))
            .collect()
    }

    /// Vale enquanto o valor devolvido existir.
    pub fn listen(&self, id: &str) -> Result<File> {
        let handle = File::create(self.shelf.folder(id)?.join(".ouvindo"))?;
        // a janela testa a trava por um instante; insiste antes de desistir
        for _ in 0..20 {
            match handle.try_lock() {
                Ok(()) => {
                    self.shelf.disk.touch()?;
                    return Ok(handle);
                }
                Err(TryLockError::WouldBlock) => sleep(Duration::from_millis(50)),
                Err(TryLockError::Error(error)) => return Err(error.into()),
            }
        }
        Err(Error::new(tr!("someone_waits")))
    }
}
