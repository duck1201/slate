//! Janela única por acervo: a segunda chamada fala com a que já está aberta.

use crate::disk::{Disk, remove};
use crate::error::{Error, Result};
use crate::store::Store;
use crate::tr;
use serde::{Deserialize, Serialize};
use serde_json::{Value, json};
use std::fs::{File, TryLockError};
use std::io::{Read, Write};
use std::net::TcpStream;
use std::path::PathBuf;
use std::thread::sleep;
use std::time::Duration;

/// Onde a janela aberta atende, e a chave de quem pode falar com ela.
#[derive(Serialize, Deserialize)]
struct Door {
    porta: u16,
    chave: String,
}

/// Enquanto existir, esta é a janela do acervo.
pub struct Owner {
    _lock: File,
    door: PathBuf,
}

impl Drop for Owner {
    fn drop(&mut self) {
        remove(&self.door);
    }
}

/// `None` quando já há uma janela aberta.
pub fn claim(store: &Store) -> Result<Option<Owner>> {
    let lock = File::create(store.root.join(".janela.trava"))?;
    match lock.try_lock() {
        Ok(()) => Ok(Some(Owner {
            _lock: lock,
            door: store.root.join(".janela.porta"),
        })),
        Err(TryLockError::WouldBlock) => Ok(None),
        Err(TryLockError::Error(error)) => Err(error.into()),
    }
}

impl Owner {
    pub fn open_door(&self, port: u16, key: &str) -> Result<()> {
        let door = Door {
            porta: port,
            chave: key.to_owned(),
        };
        Disk::replace(&self.door, &json!(door).to_string(), false)
    }
}

/// Manda um recado à janela aberta. Ela pode ainda estar nascendo: insiste um pouco.
pub fn call(store: &Store, message: &Value) -> Result<()> {
    for _ in 0..50 {
        let door = Disk::read_json::<Door>(&store.root.join(".janela.porta"))
            .ok()
            .flatten();
        if door.is_some_and(|door| post(&door, message).unwrap_or(false)) {
            return Ok(());
        }
        sleep(Duration::from_millis(100));
    }
    Err(Error::new(tr!("window_silent")))
}

fn post(door: &Door, message: &Value) -> std::io::Result<bool> {
    let (port, key, body) = (door.porta, &door.chave, message.to_string());
    let mut stream = TcpStream::connect(("127.0.0.1", port))?;
    stream.set_read_timeout(Some(Duration::from_secs(5)))?;
    write!(
        stream,
        "POST /api/janela HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\nX-Slate: 1\r\nX-Janela: {key}\r\nContent-Length: {}\r\n\r\n{body}",
        body.len()
    )?;
    let mut start = [0u8; 12];
    stream.read_exact(&mut start)?;
    Ok(&start == b"HTTP/1.1 200")
}
