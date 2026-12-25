//! Windows e Mac, por enquanto só com o essencial: sem foto do que está na tela, sem capas e sem avisos do sistema.

use super::{Message, Messenger};
use crate::desktop::{downloads_folder, free_name, open_with_system};
use crate::error::{Error, Result};
use crate::export::Look;
use crate::store::Store;
use crate::tr;
use std::path::Path;
use tao::window::Window;
use wry::{NewWindowResponse, WebView, WebViewBuilder};

pub const SYSTEM_BAR: bool = true;
pub const PHOTOGRAPHS: bool = false;
pub const TELLS_FULL: bool = false;

pub fn prepare() {}

pub fn controls() -> Vec<&'static str> {
    vec![]
}

pub fn attach(
    builder: WebViewBuilder,
    window: &Window,
    _: &Messenger,
    home: &str,
) -> wry::Result<WebView> {
    let home = home.to_owned();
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
            *path = free_name(downloads_folder().join(if name.is_empty() {
                "download"
            } else {
                &name
            }));
            true
        })
        .with_navigation_handler(move |url| {
            ["about:", "blob:", "data:", &home]
                .iter()
                .any(|start| url.starts_with(start))
        })
        .with_new_window_req_handler(|url, _| {
            if ["http:", "https:", "mailto:"]
                .iter()
                .any(|start| url.starts_with(start))
            {
                open_with_system(&url);
            }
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

pub fn draw(_: &Store, _: &str, _: &str, _: &Path, _: Look) -> Result<()> {
    Err(Error::new(tr!("no_drawing")))
}
