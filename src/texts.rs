//! Os textos, um arquivo por idioma em `textos/`.
//!
//! Em "programa" ficam os do terminal e do servidor, com um nome cada. Em "interface", os da tela: o português está
//! escrito no próprio código de `web/`, dentro de `t('…')` ou `{{…}}`, e serve de chave para os outros idiomas.

use serde_json::{Map, Value};
use std::sync::{OnceLock, RwLock};

/// Para um idioma novo, basta traduzir uma cópia de en.json e pôr aqui.
const FILES: [(&str, &str); 2] = [
    ("pt", include_str!("../textos/pt.json")),
    ("en", include_str!("../textos/en.json")),
];
static CURRENT: RwLock<usize> = RwLock::new(1);

fn place(name: &str) -> Option<usize> {
    FILES.iter().position(|(known, _)| *known == name)
}

/// O idioma pedido por `SLATE_LANG`; sem ele, o que a pessoa escolheu na janela; sem escolha, o do sistema.
/// Um idioma que não temos vira inglês.
pub fn settle(chosen: Option<String>) {
    let asked = std::env::var("SLATE_LANG")
        .ok()
        .filter(|name| !name.is_empty());
    let name = asked
        .or(chosen)
        .or_else(sys_locale::get_locale)
        .unwrap_or_default()
        .to_lowercase();
    choose(name.get(..2).unwrap_or_default());
}

/// Devolve se o idioma existe.
pub fn choose(name: &str) -> bool {
    if let Some(place) = place(name) {
        *CURRENT.write().expect("idioma") = place;
    }
    place(name).is_some()
}

pub fn language() -> &'static str {
    FILES[*CURRENT.read().expect("idioma")].0
}

/// `part` é "programa" ou "interface".
fn table(part: &str) -> &'static Map<String, Value> {
    static WHOLE: [OnceLock<Value>; FILES.len()] = [const { OnceLock::new() }; FILES.len()];
    static NOTHING: OnceLock<Map<String, Value>> = OnceLock::new();
    let place = *CURRENT.read().expect("idioma");
    let whole =
        WHOLE[place].get_or_init(|| serde_json::from_str(FILES[place].1).expect("textos/*.json"));
    whole[part]
        .as_object()
        .unwrap_or_else(|| NOTHING.get_or_init(Map::new))
}

/// Os textos da tela, com o português como chave. Vazio em português.
pub fn interface() -> &'static Map<String, Value> {
    table("interface")
}

pub fn text(key: &str, values: &[(&str, String)]) -> String {
    let form = table("programa")
        .get(key)
        .and_then(Value::as_str)
        .unwrap_or(key);
    // uma passada só: o que a pessoa escreveu entre chaves não é lacuna
    let mut parts = form.split('{');
    let mut out = parts.next().unwrap_or_default().to_owned();
    for part in parts {
        let found = part.split_once('}').and_then(|(name, rest)| {
            let (_, value) = values.iter().find(|(known, _)| *known == name)?;
            Some((value, rest))
        });
        match found {
            Some((value, rest)) => {
                out.push_str(value);
                out.push_str(rest);
            }
            None => {
                out.push('{');
                out.push_str(part);
            }
        }
    }
    out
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
    use std::collections::BTreeSet;
    use std::fs::{read_dir, read_to_string};

    type Names = BTreeSet<String>;

    fn part(language: &str, name: &str) -> Map<String, Value> {
        let whole: Value = serde_json::from_str(FILES[place(language).unwrap()].1).unwrap();
        whole[name].as_object().cloned().unwrap_or_default()
    }
    fn gaps(text: &str) -> Names {
        let gap = Regex::new(r"\{\w+\}").unwrap();
        gap.find_iter(text)
            .map(|found| found.as_str().to_owned())
            .collect()
    }
    /// Tudo que a expressão acha nos arquivos de uma pasta do projeto.
    fn used(folder: &str, pattern: &str) -> Names {
        let (look, mut names) = (Regex::new(pattern).unwrap(), Names::new());
        let mut folders = vec![format!("{}/{folder}", env!("CARGO_MANIFEST_DIR")).into()];
        while let Some(folder) = folders.pop() {
            for path in read_dir::<std::path::PathBuf>(folder)
                .unwrap()
                .map(|entry| entry.unwrap().path())
            {
                if path.is_dir() {
                    folders.push(path);
                } else if let Ok(source) = read_to_string(path) {
                    names.extend(look.captures_iter(&source).map(|found| found[1].to_owned()));
                }
            }
        }
        names
    }

    #[test]
    fn every_language_has_the_texts_of_the_program_with_the_same_gaps() {
        let asked = used("src", r#"tr!\(\s*"([a-z0-9_]+)""#);
        for (language, _) in FILES {
            assert_eq!(
                asked,
                part(language, "programa").keys().cloned().collect(),
                "{language}"
            );
        }
        let (pt, en) = (part("pt", "programa"), part("en", "programa"));
        for (key, text) in &pt {
            assert_eq!(
                gaps(text.as_str().unwrap()),
                gaps(en[key].as_str().unwrap()),
                "{key}"
            );
        }
    }

    #[test]
    fn every_text_on_the_screen_is_translated_with_the_same_gaps() {
        let mut asked = used("web", r"\bt\(\s*'((?:[^'\\]|\\.)*)'");
        asked.extend(used("web", r"\{\{([^{}]+)\}\}"));
        asked.remove("lang");
        let english = part("en", "interface");
        assert_eq!(asked, english.keys().cloned().collect());
        for (key, text) in &english {
            assert_eq!(gaps(key), gaps(text.as_str().unwrap()), "{key}");
        }
    }
}
