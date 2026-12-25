//! Monta a janela e traduz entre o sistema e a interface em HTML.
//!
//! A interface manda recados por HTTP (`/api/janela`, com uma chave que só ela recebe) e a janela responde chamando
//! as funções de `web/js/porta.js`. As páginas publicadas não alcançam nenhum dos dois caminhos.

#[cfg(target_os = "linux")]
mod linux;
#[cfg(target_os = "linux")]
use linux as system;
#[cfg(not(target_os = "linux"))]
mod other;
#[cfg(not(target_os = "linux"))]
use other as system;

mod single;
mod state;

use crate::covers::Covers;
use crate::disk::{remove, token};
use crate::error::{Error, Result};
use crate::server::{Extras, Running, Server, WindowLink};
use crate::store::Store;
use crate::{assets, tr};
use serde_json::{Value, json};
use state::State;
use std::path::Path;
use std::process::{Command, Stdio};
use std::sync::mpsc::{Sender, channel};
use std::time::{Duration, SystemTime};
use tao::dpi::LogicalSize;
use tao::event::{Event, WindowEvent};
use tao::event_loop::{ControlFlow, EventLoop, EventLoopBuilder, EventLoopProxy};
use tao::platform::run_return::EventLoopExtRunReturn;
use tao::window::{Fullscreen, Window, WindowBuilder};
use wry::{WebView, WebViewBuilder};

const MAX_LOG: u64 = 1_000_000;
const KEEP_PHOTOS: Duration = Duration::from_secs(7 * 86400);
const ANSWER: Duration = Duration::from_secs(5);

/// O que chega à janela de outras threads.
pub enum Message {
    /// Um recado da interface ou de outro processo, e onde deixar a resposta.
    Told(Value, Sender<Value>),
    /// Atalho apertado com o foco em qualquer lugar da janela.
    #[cfg(target_os = "linux")]
    Shortcut(&'static str),
    /// A pessoa clicou no aviso do sistema sobre esta página. Vem com a senha que deixa a janela ir para a frente.
    Clicked(String, String),
    /// O sistema pôs ou tirou a janela da tela cheia.
    #[cfg(target_os = "linux")]
    Full(bool),
    #[cfg(target_os = "linux")]
    ToggleFull,
    #[cfg(target_os = "linux")]
    Close,
}

pub type Messenger = EventLoopProxy<Message>;

/// Desenha uma página em arquivo. Só existe onde o sistema sabe fazer isso fora da tela.
pub use system::draw;

struct Slate {
    store: Store,
    state: State,
    window: Window,
    view: WebView,
    notifier: system::Notifier,
    full: bool,
    /// Página em que a janela deve voltar, já com o programa novo.
    reopen: Option<String>,
}

pub fn run_window(store: &Store, id: &str, quiet: bool) -> Result<()> {
    let Some(owner) = single::claim(store)? else {
        // Com quiet, a janela aberta fica como está: quem publica avisa, quem está lendo decide.
        return if quiet {
            Ok(())
        } else {
            single::call(
                store,
                &json!({ "tipo": "trazer", "id": id, "senha": activation_token() }),
            )
        };
    };
    system::prepare();
    let mut events: EventLoop<Message> = EventLoopBuilder::with_user_event().build();
    let messenger = events.create_proxy();
    let state = State::load(store);
    let key = token(16);
    let server = serve(store, &state, &key, messenger.clone())?;
    owner.open_door(server.port, &key)?;
    forget_photos(&store.root.join(".fotos"));
    let url = format!(
        "{}?janela={key}{}",
        server.url,
        if id.is_empty() {
            String::new()
        } else {
            format!("#{id}")
        }
    );
    let mut slate = Slate::open(store.clone(), state, &events, &messenger, &server, &url)?;
    events.run_return(|event, _, flow| {
        *flow = ControlFlow::Wait;
        let stay = match event {
            Event::UserEvent(message) => slate.hear(message),
            Event::WindowEvent { event, .. } => slate.notice(&event),
            _ => true,
        };
        if !stay {
            *flow = ControlFlow::Exit;
        }
    });
    slate.state.save(store);
    let reopen = slate.reopen.take();
    drop((slate, server, owner));
    match reopen {
        Some(id) => Err(crate::session::start_again(["janela".into(), id.into()])),
        None => Ok(()),
    }
}

/// O que o menu de aplicativos entrega a quem ele abre: sem isto o Wayland não deixa a janela vir para a frente.
fn activation_token() -> String {
    std::env::var("XDG_ACTIVATION_TOKEN").unwrap_or_default()
}

fn serve(store: &Store, state: &State, key: &str, messenger: Messenger) -> Result<Running> {
    let send = move |data| {
        let (reply, answer) = channel();
        let gone = |_| Error::new(tr!("window_silent"));
        messenger
            .send_event(Message::Told(data, reply))
            .map_err(|_| Error::new(tr!("window_silent")))?;
        answer.recv_timeout(ANSWER).map_err(gone)
    };
    let about = json!({ "controles": system::controls(), "barra": !system::SYSTEM_BAR, "lista": state.lista, "foto": system::PHOTOGRAPHS });
    let extras = Extras {
        covers: if system::PHOTOGRAPHS {
            Some(Covers::drawn(store)?.start())
        } else {
            None
        },
        window: Some(WindowLink {
            key: key.to_owned(),
            about,
            send: Box::new(send),
        }),
    };
    Ok(Server::new(store.clone(), 0, extras)?.start())
}

/// Foto de rascunho esquecido há dias.
fn forget_photos(folder: &Path) {
    let _ = std::fs::create_dir_all(folder);
    let old = |path: &Path| {
        let changed = path
            .metadata()
            .and_then(|about| about.modified())
            .unwrap_or_else(|_| SystemTime::now());
        changed.elapsed().is_ok_and(|age| age > KEEP_PHOTOS)
    };
    let photos = std::fs::read_dir(folder)
        .into_iter()
        .flatten()
        .flatten()
        .map(|entry| entry.path());
    photos
        .filter(|path| old(path))
        .for_each(|path| remove(&path));
}

impl Slate {
    fn open(
        store: Store,
        state: State,
        events: &EventLoop<Message>,
        messenger: &Messenger,
        server: &Running,
        url: &str,
    ) -> Result<Self> {
        let failed = |error: &dyn std::fmt::Display| Error::new(tr!("no_window", reason = error));
        let window = WindowBuilder::new()
            .with_title("Slate")
            .with_inner_size(LogicalSize::new(state.largura, state.altura))
            .with_min_inner_size(LogicalSize::new(480, 360))
            .with_maximized(state.maximizada)
            .with_decorations(system::SYSTEM_BAR)
            .with_visible(false)
            .build(events)
            .map_err(|error| failed(&error))?;
        let builder = WebViewBuilder::new()
            .with_url(url)
            .with_incognito(true)
            .with_background_color((13, 13, 13, 255))
            .with_devtools(true);
        let view = system::attach(builder, &window, messenger, &server.url)
            .map_err(|error| failed(&error))?;
        window.set_visible(true);
        let _ = view.focus();
        let notifier = system::Notifier::new(messenger.clone());
        Ok(Self {
            store,
            state,
            window,
            view,
            notifier,
            full: false,
            reopen: None,
        })
    }

    /// Chama uma função que a interface oferece à janela (web/js/porta.js).
    fn call(&self, function: &str, values: &[Value]) {
        let values = values
            .iter()
            .map(Value::to_string)
            .collect::<Vec<_>>()
            .join(", ");
        let _ = self.view.evaluate_script(&format!("{function}({values})"));
    }

    fn hear(&mut self, message: Message) -> bool {
        match message {
            Message::Told(data, reply) => return self.told(&data, reply),
            #[cfg(target_os = "linux")]
            Message::Shortcut(name) => self.call("shortcut", &[json!(name)]),
            Message::Clicked(id, token) => self.bring(&id, &token),
            #[cfg(target_os = "linux")]
            Message::Full(full) => self.set_full(full),
            #[cfg(target_os = "linux")]
            Message::ToggleFull => self.toggle_full(),
            #[cfg(target_os = "linux")]
            Message::Close => return false,
        }
        true
    }

    /// Devolve se a janela continua aberta.
    fn told(&mut self, data: &Value, reply: Sender<Value>) -> bool {
        let text = |name: &str| data[name].as_str().unwrap_or_default().to_owned();
        let mut stay = true;
        match data["tipo"].as_str().unwrap_or_default() {
            "foto" => {
                let area: Vec<f64> = data["area"]
                    .as_array()
                    .into_iter()
                    .flatten()
                    .filter_map(Value::as_f64)
                    .collect();
                let folder = self.store.root.join(".fotos");
                if let Ok(area) = area.try_into() {
                    system::photograph(&self.view, area, &folder, move |name| {
                        drop(reply.send(json!({ "foto": name })))
                    });
                    return true;
                }
            }
            // com a janela na frente, a interface já avisa
            "aviso" if !self.window.is_focused() => {
                self.notifier
                    .show(&text("id"), &text("titulo"), &text("texto"))
            }
            "reabrir" => {
                self.reopen = Some(text("id"));
                stay = false;
            }
            "trazer" => self.bring(&text("id"), &text("senha")),
            "lista" => self.state.lista = data["aberta"] == true,
            "arrastar" => drop(self.window.drag_window()),
            "minimizar" => self.window.set_minimized(true),
            "maximizar" => self.window.set_maximized(!self.window.is_maximized()),
            "cheia" => self.toggle_full(),
            "fechar" => stay = false,
            _ => {}
        }
        let _ = reply.send(json!({ "ok": true }));
        stay
    }

    /// Recarregar apagaria pedidos ainda não enviados: a página só é trocada.
    fn bring(&self, id: &str, token: &str) {
        if !id.is_empty() {
            self.call("visit", &[json!(id)]);
        }
        self.window.set_minimized(false);
        system::present(&self.window, token);
    }

    fn toggle_full(&mut self) {
        self.window
            .set_fullscreen((!self.full).then_some(Fullscreen::Borderless(None)));
        if !system::TELLS_FULL {
            self.set_full(!self.full);
        }
    }

    fn set_full(&mut self, full: bool) {
        if full != self.full {
            self.full = full;
            system::escape_leaves_full(full);
            self.call("setOnly", &[json!(full)]);
        }
    }

    fn notice(&mut self, event: &WindowEvent) -> bool {
        match event {
            WindowEvent::CloseRequested | WindowEvent::Destroyed => return false,
            WindowEvent::Resized(_) if !self.full => {
                self.state.maximizada = self.window.is_maximized();
                if !self.state.maximizada {
                    (self.state.largura, self.state.altura) = system::size(&self.window);
                }
            }
            _ => {}
        }
        true
    }
}

/// Abre a janela em outro processo, que continua depois que o comando termina.
pub fn open_window(store: &Store, id: &str, quiet: bool) -> Result<()> {
    let set = |name| std::env::var_os(name).is_some_and(|value| !value.is_empty());
    if cfg!(target_os = "linux") && !set("DISPLAY") && !set("WAYLAND_DISPLAY") {
        eprintln!("{}", tr!("no_screen"));
        return Ok(());
    }
    let path = store.root.join(".janela.log");
    if path.metadata().is_ok_and(|about| about.len() > MAX_LOG) {
        remove(&path);
    }
    let log = std::fs::OpenOptions::new()
        .create(true)
        .append(true)
        .open(path)?;
    let mut child = Command::new(assets::program());
    child
        .args(["janela", id])
        .args(quiet.then_some("--avisar"))
        .env("SLATE_DIR", &store.root);
    child
        .stdin(Stdio::null())
        .stdout(log.try_clone()?)
        .stderr(log);
    #[cfg(unix)]
    std::os::unix::process::CommandExt::process_group(&mut child, 0);
    #[cfg(windows)]
    std::os::windows::process::CommandExt::creation_flags(&mut child, 0x0800_0000); // sem janela de terminal
    child.spawn()?;
    Ok(())
}
