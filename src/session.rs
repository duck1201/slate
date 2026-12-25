//! A ponta da sessão: ficar parada até a pessoa pedir algo.

use crate::assets;
use crate::error::{Error, Result};
use crate::requests::Request;
use crate::store::Store;
use crate::tr;
use std::process::Command;
use std::thread::sleep;
use std::time::{Duration, Instant};

const LOOK: Duration = Duration::from_secs(2); // entre uma olhada e outra no programa

/// A espera dura horas. Se o programa for atualizado no meio, ela recomeça já com o novo.
struct Renewal {
    stamp: Option<(std::time::SystemTime, u64)>,
    last: Option<(std::time::SystemTime, u64)>,
    looked: Instant,
}

impl Renewal {
    fn new() -> Self {
        let stamp = assets::stamp();
        Self {
            stamp,
            last: stamp,
            looked: Instant::now(),
        }
    }

    fn ready(&mut self) -> bool {
        if self.looked.elapsed() < LOOK {
            return false;
        }
        self.looked = Instant::now();
        let now = assets::stamp();
        // duas olhadas iguais: a instalação já terminou
        let ready = now.is_some() && now != self.stamp && now == self.last;
        self.last = now;
        ready
    }
}

/// Troca este processo pelo programa novo, com os mesmos argumentos.
pub fn start_again<I: IntoIterator<Item = std::ffi::OsString>>(arguments: I) -> Error {
    let mut program = Command::new(assets::program());
    program.args(arguments);
    #[cfg(unix)]
    return std::os::unix::process::CommandExt::exec(&mut program).into();
    #[cfg(not(unix))]
    match program.status() {
        Ok(status) => std::process::exit(status.code().unwrap_or(1)),
        Err(error) => error.into(),
    }
}

fn parent() -> u32 {
    #[cfg(unix)]
    return std::os::unix::process::parent_id();
    #[cfg(not(unix))]
    0
}

/// Fica parado até a pessoa enviar um pedido pela janela; terminar é o que acorda a sessão.
pub fn wait_requests(store: &Store, id: &str) -> Result<Vec<Request>> {
    let (session, mut renewal) = (parent(), Renewal::new());
    let waiting = store.presence.listen(id)?;
    while parent() == session {
        let items = store.requests.take(id, true)?;
        if !items.is_empty() {
            return Ok(items);
        }
        if renewal.ready() {
            drop(waiting);
            return Err(start_again(std::env::args_os().skip(1)));
        }
        sleep(Duration::from_millis(300));
    }
    Err(Error::new(tr!("session_over")))
}
