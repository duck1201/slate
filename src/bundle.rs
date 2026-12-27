//! A página inteira num arquivo só, para mandar a quem não tem o Slate: o que ela carrega da própria pasta vai dentro
//! dela. Não alcança um endereço que o script monta aos pedaços.

use crate::assets;
use crate::disk::Files;
use crate::error::Result;
use crate::markup::into_head;
use std::fs;

const UTF8: &str = "\u{feff}"; // sem servidor para dizer a codificação, quem diz é o arquivo
const TEXTS: [&str; 6] = ["html", "htm", "css", "js", "mjs", "svg"];

pub fn bundle(files: &Files) -> Result<String> {
    let mut whole = opened("index.html", files, &mut vec![])?;
    if whole.contains("DM Sans") {
        let style = format!(
            "<style>@font-face{{font-family:\"DM Sans\";src:url({}) format(\"woff2\");font-weight:100 1000}}</style>",
            data_url("font/woff2", assets::FONT)
        );
        let mut raw = whole.into_bytes();
        into_head(&mut raw, &style);
        whole = String::from_utf8_lossy(&raw).into_owned();
    }
    Ok(format!("{UTF8}{}", whole.trim_start_matches(UTF8)))
}

/// O texto de um arquivo, com o que ele cita já embutido. `inside` são os que estão sendo abertos: dois módulos podem se
/// citar, e o segundo fica como está.
fn opened(name: &str, files: &Files, inside: &mut Vec<String>) -> Result<String> {
    let mut text = String::from_utf8_lossy(&fs::read(&files[name])?).into_owned();
    inside.push(name.to_owned());
    for (other, path) in files {
        let page = other.ends_with(".html") || other.ends_with(".htm"); // nenhum navegador segue um link para data:
        if page || inside.contains(other) {
            continue;
        }
        let near = relative(name, other);
        let spaced = near.replace(' ', "%20");
        let mut names = vec![format!("./{near}"), format!("./{spaced}"), near, spaced];
        names.dedup();
        if !names.iter().any(|name| cites(&text, name).next().is_some()) {
            continue;
        }
        let kind = mime_guess::from_path(other)
            .first_raw()
            .unwrap_or("application/octet-stream");
        let ending = other.rsplit('.').next().unwrap_or_default().to_lowercase();
        let url = if TEXTS.contains(&ending.as_str()) {
            data_url(
                &format!("{kind};charset=utf-8"),
                opened(other, files, inside)?.as_bytes(),
            )
        } else {
            data_url(kind, &fs::read(path)?)
        };
        for name in &names {
            text = swap(&text, name, &url);
        }
    }
    inside.pop();
    Ok(text)
}

/// Onde o texto cita o arquivo como endereço: entre aspas, em `url(…)` ou num atributo sem aspas.
fn cites<'a>(text: &'a str, name: &'a str) -> impl Iterator<Item = usize> + 'a {
    text.match_indices(name)
        .map(|(at, _)| at)
        .filter(move |at| {
            let before = text[..*at].chars().next_back();
            let after = text[at + name.len()..].chars().next();
            let closes = |open| match open {
                '"' | '\'' | '`' => after.is_some_and(|end| end == open || "#?".contains(end)),
                '(' => after.is_some_and(|end| ")#?".contains(end)),
                '=' => after.is_some_and(|end| end == '>' || end.is_whitespace()),
                _ => false,
            };
            before.is_some_and(closes)
        })
}

fn swap(text: &str, name: &str, url: &str) -> String {
    let (mut out, mut last) = (String::with_capacity(text.len()), 0);
    for at in cites(text, name) {
        out.push_str(&text[last..at]);
        out.push_str(url);
        last = at + name.len();
    }
    out.push_str(&text[last..]);
    out
}

/// O caminho até `to` para quem está em `from`.
fn relative(from: &str, to: &str) -> String {
    let (from, to): (Vec<&str>, Vec<&str>) = (from.split('/').collect(), to.split('/').collect());
    let folders = from.len() - 1;
    let same = from[..folders]
        .iter()
        .zip(&to[..to.len() - 1])
        .take_while(|(one, other)| one == other)
        .count();
    "../".repeat(folders - same) + &to[same..].join("/")
}

fn data_url(kind: &str, data: &[u8]) -> String {
    const LETTERS: &[u8; 64] = b"ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/";
    let mut out = format!("data:{kind};base64,");
    for three in data.chunks(3) {
        let bits = three.iter().enumerate().fold(0u32, |bits, (place, byte)| {
            bits | u32::from(*byte) << (16 - 8 * place)
        });
        for place in 0..4 {
            let letter = LETTERS[(bits >> (18 - 6 * place) & 63) as usize];
            out.push(if place <= three.len() {
                letter as char
            } else {
                '='
            });
        }
    }
    out
}
