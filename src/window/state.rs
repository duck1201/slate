//! Tamanho e lista da última vez.

use crate::disk::Disk;
use crate::store::Store;
use serde::{Deserialize, Serialize};
use serde_json::Value;

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct State {
    pub largura: u32,
    pub altura: u32,
    pub maximizada: bool,
    pub lista: bool,
}

impl Default for State {
    fn default() -> Self {
        Self {
            largura: 1280,
            altura: 820,
            maximizada: false,
            lista: true,
        }
    }
}

impl State {
    /// Arquivo ausente ou estragado volta ao padrão, campo por campo.
    pub fn load(store: &Store) -> Self {
        let saved: Value = Disk::read_json(&store.root.join(".janela.json"))
            .ok()
            .flatten()
            .unwrap_or_default();
        let usual = Self::default();
        let size = |name: &str, usual| {
            saved[name]
                .as_u64()
                .and_then(|size| u32::try_from(size).ok())
                .unwrap_or(usual)
        };
        let flag = |name: &str, usual| saved[name].as_bool().unwrap_or(usual);
        Self {
            largura: size("largura", usual.largura).max(480),
            altura: size("altura", usual.altura).max(360),
            maximizada: flag("maximizada", usual.maximizada),
            lista: flag("lista", usual.lista),
        }
    }

    pub fn save(&self, store: &Store) {
        let text = serde_json::to_string(self).expect("json");
        let _ = Disk::replace(&store.root.join(".janela.json"), &text, false);
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn state_survives_and_a_broken_file_falls_back() {
        let folder = tempfile::tempdir().unwrap();
        let store = Store::at(folder.path()).unwrap();
        assert_eq!(State::load(&store), State::default());
        let state = State {
            largura: 1000,
            altura: 700,
            maximizada: true,
            lista: false,
        };
        state.save(&store);
        assert_eq!(State::load(&store), state);
        for (text, wanted) in [
            ("{{{", State::default()),
            ("[1]", State::default()),
            (
                r#"{"largura": "x", "altura": 10, "lista": 1}"#,
                State {
                    altura: 360,
                    ..State::default()
                },
            ),
        ] {
            std::fs::write(store.root.join(".janela.json"), text).unwrap();
            assert_eq!(State::load(&store), wanted, "{text}");
        }
    }
}
