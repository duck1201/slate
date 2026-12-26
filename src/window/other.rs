//! Windows e Mac, por enquanto só com o essencial: sem foto do que está na tela, sem capas e sem avisos do sistema.

use super::{Message, Messenger};
use crate::desktop::{clean_name, downloads_folder, free_name};
use crate::error::{Error, Result};
use crate::export::{Look, Scene};
use crate::store::Store;
use crate::tr;
use std::path::Path;
use tao::window::{Window, WindowBuilder};
use wry::{NewWindowResponse, WebView, WebViewBuilder};

pub const SYSTEM_BAR: bool = true;
pub const PHOTOGRAPHS: bool = false;
pub const TELLS_FULL: bool = false;

/// O WebView2 guardaria os arquivos dele ao lado do programa: sujaria a pasta da instalação, ou nem poderia gravar.
pub fn prepare() {
    #[cfg(windows)]
    // SAFETY: a janela ainda não começou outra linha de execução.
    unsafe {
        let folder = crate::store::data_folder().join("slate/.webview2");
        std::env::set_var("WEBVIEW2_USER_DATA_FOLDER", folder);
    }
}

/// No Windows, a barra da janela e a de tarefas mostram o ícone que build.rs pôs no executável.
pub fn marked(window: WindowBuilder) -> WindowBuilder {
    #[cfg(windows)]
    {
        use tao::platform::windows::{IconExtWindows, WindowBuilderExtWindows};
        let icon = |side: u32| {
            let size = tao::dpi::PhysicalSize::new(side, side);
            tao::window::Icon::from_resource(1, Some(size)).ok()
        };
        window
            .with_window_icon(icon(32))
            .with_taskbar_icon(icon(256))
    }
    #[cfg(not(windows))]
    window
}

pub fn controls() -> Vec<&'static str> {
    vec![]
}

pub fn attach(
    builder: WebViewBuilder,
    window: &Window,
    messenger: &Messenger,
    home: &str,
) -> wry::Result<WebView> {
    let (home, asked) = (home.to_owned(), messenger.clone());
    builder
        .with_download_started_handler(|address, path| {
            let named = path
                .file_name()
                .map(|name| name.to_string_lossy().into_owned());
            let last = address
                .split(['?', '#'])
                .next()
                .and_then(|url| url.rsplit('/').next())
                .unwrap_or_default();
            let name = named
                .filter(|name| !name.is_empty())
                .unwrap_or_else(|| last.to_owned());
            *path = free_name(downloads_folder().join(clean_name(&name)));
            true
        })
        .with_navigation_handler(move |url| {
            ["about:", "blob:", "data:", &home]
                .iter()
                .any(|start| url.starts_with(start))
        })
        .with_new_window_req_handler(move |url, _| {
            let _ = asked.send_event(Message::Link(url)); // sem saber se houve clique, quem decide é a pessoa
            NewWindowResponse::Deny
        })
        .build(window)
}

pub fn size(window: &Window) -> (u32, u32) {
    window
        .inner_size()
        .to_logical::<u32>(window.scale_factor())
        .into()
}

pub fn present(window: &Window, _: &str) {
    window.set_focus();
}

pub fn escape_leaves_full(_: bool) {}

pub fn photograph(_: &WebView, _: [f64; 4], _: &Path, done: impl FnOnce(String) + 'static) {
    done(String::new());
}

pub struct Notifier;

impl Notifier {
    pub fn new(_: Messenger) -> Self {
        let _: fn(String, String) -> Message = Message::Clicked;
        Self
    }
    pub fn show(&mut self, _: &str, _: &str, _: &str) {}
}

pub fn draw(_: &Store, _: &str, _: &str, _: &Path, _: Look, _: &Scene) -> Result<()> {
    Err(Error::new(tr!("no_drawing")))
}
