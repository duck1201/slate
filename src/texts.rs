//! Os textos do programa, um arquivo por idioma em `textos/`. A interface usa os mesmos arquivos.

use serde_json::{Map, Value};
use std::sync::OnceLock;

const FILES: [(&str, &str); 2] = [
    ("pt", include_str!("../textos/pt.json")),
    ("en", include_str!("../textos/en.json")),
];

/// O idioma pedido por `SLATE_LANG` ou, sem ele, o do sistema. Português para quem usa português; inglês para o resto.
pub fn language() -> &'static str {
    static FOUND: OnceLock<&str> = OnceLock::new();
    FOUND.get_or_init(|| {
        let wanted = std::env::var("SLATE_LANG")
            .ok()
            .filter(|name| !name.is_empty());
        let name = wanted
            .or_else(sys_locale::get_locale)
            .unwrap_or_default()
            .to_lowercase();
        if name.starts_with("pt") { "pt" } else { "en" }
    })
}

pub fn file(language: &str) -> &'static str {
    FILES
        .iter()
        .find(|(name, _)| *name == language)
        .unwrap_or(&FILES[1])
        .1
}

fn table() -> &'static Map<String, Value> {
    static TABLE: OnceLock<Map<String, Value>> = OnceLock::new();
    TABLE.get_or_init(|| {
        let whole: Value = serde_json::from_str(file(language())).expect("textos/*.json");
        whole["programa"].as_object().expect("programa").clone()
    })
}

pub fn text(key: &str, values: &[(&str, String)]) -> String {
    let mut text = table()
        .get(key)
        .and_then(Value::as_str)
        .unwrap_or(key)
        .to_owned();
    for (name, value) in values {
        text = text.replace(&format!("{{{name}}}"), value);
    }
    text
}

/// Só o nome do texto, ou o nome e o que entra em cada lacuna.
#[macro_export]
macro_rules! tr {
    ($key:literal $(, $name:ident = $value:expr)* $(,)?) => {
        $crate::texts::text($key, &[$((stringify!($name), $value.to_string())),*])
    };
}

#[cfg(test)]
mod tests {
    use super::*;
    use regex::Regex;
    use std::collections::{BTreeMap, BTreeSet};

    fn flat(value: &Value, path: &str, out: &mut BTreeMap<String, String>) {
        match value {
            Value::Object(map) => map
                .iter()
                .for_each(|(key, inner)| flat(inner, &format!("{path}/{key}"), out)),
            other => {
                out.insert(path.to_owned(), other.as_str().expect(path).to_owned());
            }
        }
    }
    fn texts(language: &str) -> BTreeMap<String, String> {
        let mut out = BTreeMap::new();
        flat(&serde_json::from_str(file(language)).unwrap(), "", &mut out);
        out
    }

    #[test]
    fn both_languages_have_the_same_texts_and_gaps() {
        let gap = Regex::new(r"\{\w+\}").unwrap();
        let gaps = |text: &str| {
            gap.find_iter(text)
                .map(|found| found.as_str().to_owned())
                .collect::<BTreeSet<_>>()
        };
        let (pt, en) = (texts("pt"), texts("en"));
        assert_eq!(pt.keys().collect::<Vec<_>>(), en.keys().collect::<Vec<_>>());
        for (key, text) in &pt {
            assert_eq!(gaps(text), gaps(&en[key]), "{key}");
        }
    }

    #[test]
    fn every_text_the_program_asks_for_exists_and_none_is_left_over() {
        let call = Regex::new(r#"tr!\(\s*"([a-z0-9_]+)""#).unwrap();
        let mut used = BTreeSet::new();
        let mut folders = vec![std::path::PathBuf::from(concat!(
            env!("CARGO_MANIFEST_DIR"),
            "/src"
        ))];
        while let Some(folder) = folders.pop() {
            for entry in std::fs::read_dir(folder).unwrap() {
                let path = entry.unwrap().path();
                if path.is_dir() {
                    folders.push(path);
                } else {
                    let source = std::fs::read_to_string(path).unwrap();
                    used.extend(call.captures_iter(&source).map(|found| found[1].to_owned()));
                }
            }
        }
        let whole: Value = serde_json::from_str(file("pt")).unwrap();
        assert_eq!(
            used,
            whole["programa"]
                .as_object()
                .unwrap()
                .keys()
                .cloned()
                .collect::<BTreeSet<_>>()
        );
    }
}
