//! Lê e confere HTML e arquivos de origem. Não conhece o acervo.

use crate::disk::Files;
use crate::error::{Error, Result};
use crate::tr;
use html5gum::{State, Token, Tokenizer, naive_next_state};
use regex::Regex;
use std::collections::BTreeSet;
use std::fs;
use std::ops::Range;
use std::path::Path;
use std::sync::LazyLock;
use unicode_normalization::UnicodeNormalization;

const MAX_FILES: usize = 500;
const MAX_BYTES: u64 = 64 * 1024 * 1024;

macro_rules! pattern {
    ($name:ident, $text:expr) => {
        static $name: LazyLock<Regex> = LazyLock::new(|| Regex::new($text).expect("expressão"));
    };
}
pattern!(CSS_URL, r#"url\(\s*['"]?([^'")\s]+)"#);
pattern!(CSS_IMPORT, r#"@import\s+['"]([^'"]+)"#);
pattern!(SCHEME, r"^[A-Za-z][A-Za-z0-9+.-]*:");
pattern!(EMBEDDED, r#"data:(?:font|application/(?:x-)?font)[^)"']+"#);
pattern!(
    STORAGE,
    r"\b(localStorage|sessionStorage|indexedDB)\b|document\.cookie"
);
pattern!(
    HIDDEN,
    r"(?is)<!--.*?-->|<style\b.*?</style\s*>|<title\b.*?</title\s*>|<textarea\b.*?</textarea\s*>"
);
pattern!(SCRIPT, r"(?is)<script\b.*?</script\s*>");

/// O título e os recursos que a página carrega.
#[derive(Default)]
struct Scan {
    title: String,
    resources: Vec<String>,
}

fn loads(tag: &[u8]) -> Option<&'static [u8]> {
    match tag {
        b"script" | b"img" | b"iframe" | b"video" | b"audio" | b"source" | b"embed" => Some(b"src"),
        b"link" => Some(b"href"),
        _ => None,
    }
}

fn scan_page(html: &str) -> Scan {
    let mut tokens = Tokenizer::new(html);
    let (mut scan, mut in_title, mut svg) = (Scan::default(), false, 0u32);
    while let Some(Ok(token)) = tokens.next() {
        match token {
            Token::StartTag(tag) => {
                // dentro de um desenho, <style/> e <title/> já vêm fechados
                if svg == 0 || !tag.self_closing {
                    tokens.set_state(naive_next_state(&tag.name).unwrap_or(State::Data));
                }
                match &tag.name[..] {
                    b"svg" if !tag.self_closing => svg += 1,
                    b"title" if svg == 0 => in_title = true,
                    _ => {}
                }
                let address = loads(&tag.name).and_then(|name| tag.attributes.get(name));
                let address = address.map(|value| String::from_utf8_lossy(value).trim().to_owned());
                scan.resources.extend(address.filter(|url| !url.is_empty()));
            }
            Token::EndTag(tag) => match &tag.name[..] {
                b"svg" => svg = svg.saturating_sub(1),
                b"title" => in_title = false,
                _ => {}
            },
            Token::String(text) if in_title => scan.title.push_str(&String::from_utf8_lossy(&text)),
            _ => {}
        }
    }
    scan
}

/// Só o caminho de um endereço relativo; `None` para o que tem esquema.
fn local_path(url: &str) -> Option<String> {
    if SCHEME.is_match(url) {
        return None;
    }
    let path = url.split(['?', '#']).next().unwrap_or_default();
    (!path.is_empty()).then(|| unquote(path))
}

pub fn unquote(text: &str) -> String {
    let (raw, mut out, mut place) = (text.as_bytes(), Vec::with_capacity(text.len()), 0);
    while place < raw.len() {
        let code = raw
            .get(place + 1..place + 3)
            .filter(|pair| pair.iter().all(u8::is_ascii_hexdigit)) // from_str_radix aceitaria um "+"
            .and_then(|pair| std::str::from_utf8(pair).ok());
        match code
            .filter(|_| raw[place] == b'%')
            .and_then(|pair| u8::from_str_radix(pair, 16).ok())
        {
            Some(byte) => {
                out.push(byte);
                place += 3;
            }
            None => {
                out.push(raw[place]);
                place += 1;
            }
        }
    }
    String::from_utf8_lossy(&out).into_owned()
}

/// Resolve "." e ".."; `None` quando sai da pasta.
fn normal(path: &str) -> Option<String> {
    if path.starts_with('/') {
        return None;
    }
    let mut parts: Vec<&str> = vec![];
    for part in path.split('/') {
        match part {
            "" | "." => {}
            ".." => {
                parts.pop()?;
            }
            name => parts.push(name),
        }
    }
    Some(parts.join("/"))
}

/// Problemas que deixariam a página quebrada dentro do Slate.
fn page_warnings(html: &str, resources: Vec<String>, files: &Files) -> Vec<String> {
    let in_css = [&CSS_URL, &CSS_IMPORT]
        .into_iter()
        .flat_map(|look| look.captures_iter(html));
    let urls = resources
        .into_iter()
        .chain(in_css.map(|found| found[1].to_owned()));
    let (mut seen, mut warnings) = (BTreeSet::new(), vec![]);
    for url in urls {
        if url.contains("${") || !seen.insert(url.clone()) {
            continue; // montado por código: não dá para conferir
        }
        let lower = url.to_lowercase();
        if ["http:", "https:", "//"]
            .iter()
            .any(|start| lower.starts_with(start))
        {
            warnings.push(tr!("warn_external", url = url));
        } else if let Some(path) = local_path(&url) {
            match normal(&path) {
                None => warnings.push(tr!("warn_outside", url = url)),
                Some(name) if !files.contains_key(&name) => {
                    warnings.push(tr!("warn_unpublished", url = url))
                }
                Some(_) => {}
            }
        }
    }
    let embedded: usize = EMBEDDED.find_iter(html).map(|found| found.len()).sum();
    if embedded > 10_000 {
        warnings.push(tr!("warn_font", size = embedded / 1024));
    }
    if html.contains('\u{FFFD}') {
        warnings.push(tr!("warn_encoding"));
    }
    if STORAGE.is_match(html) {
        warnings.push(tr!("warn_storage"));
    }
    warnings
}

fn walk(base: &Path, inner: &str, files: &mut Files, skipped: &mut Vec<String>) -> Result<()> {
    for entry in fs::read_dir(base.join(inner))? {
        let entry = entry?;
        let (name, kind) = (
            entry.file_name().to_string_lossy().into_owned(),
            entry.file_type()?,
        );
        let relative = if inner.is_empty() {
            name.clone()
        } else {
            format!("{inner}/{name}")
        };
        if name.starts_with('.') || !(kind.is_dir() || kind.is_file()) {
            skipped.push(relative);
        } else if kind.is_dir() {
            walk(base, &relative, files, skipped)?;
        } else {
            files.insert(relative, entry.path());
            if files.len() > MAX_FILES {
                return Err(Error::new(tr!("too_many_files", limit = MAX_FILES)));
            }
        }
    }
    Ok(())
}

/// Os arquivos de um HTML ou pasta, e o que ficou de fora.
pub fn collect_files(source: &Path) -> Result<(Files, Vec<String>)> {
    let (mut files, mut skipped) = (Files::new(), vec![]);
    if source.is_file() {
        let kind = source
            .extension()
            .unwrap_or_default()
            .to_string_lossy()
            .to_lowercase();
        if !["html", "htm"].contains(&kind.as_str()) {
            return Err(Error::new(tr!("not_html", path = source.display())));
        }
        files.insert("index.html".to_owned(), source.to_owned());
    } else if source.is_dir() {
        walk(source, "", &mut files, &mut skipped)?;
        if !files.contains_key("index.html") {
            return Err(Error::new(tr!("no_index", path = source.display())));
        }
    } else {
        return Err(Error::missing(tr!("not_found", path = source.display())));
    }
    let size: u64 = files
        .values()
        .filter_map(|path| path.metadata().ok())
        .map(|about| about.len())
        .sum();
    if size > MAX_BYTES {
        return Err(Error::new(tr!("too_big", limit = MAX_BYTES / 1024 / 1024)));
    }
    skipped.sort();
    Ok((files, skipped))
}

pub struct Inspected {
    pub files: Files,
    pub title: String,
    pub warnings: Vec<String>,
}

pub fn inspect(source: &Path) -> Result<Inspected> {
    let (files, skipped) = collect_files(source)?;
    let html = String::from_utf8_lossy(&fs::read(&files["index.html"])?).into_owned();
    let scan = scan_page(&html);
    let mut warnings = page_warnings(&html, scan.resources, &files);
    warnings.extend(
        skipped
            .into_iter()
            .map(|name| tr!("warn_skipped", name = name)),
    );
    Ok(Inspected {
        files,
        title: one_line(&scan.title),
        warnings,
    })
}

pub fn escape_html(text: &str) -> String {
    text.replace('&', "&amp;")
        .replace('<', "&lt;")
        .replace('>', "&gt;")
}

/// Um lugar do código em que o texto visível aparece inteiro.
pub struct Spot {
    pub range: Range<usize>,
    pub in_script: bool,
}

pub fn text_spots(source: &str, text: &str, is_html: bool) -> Vec<Spot> {
    let word = |item: &str| {
        let plain = escape_html(item);
        let quoted = plain.replace('"', "&quot;").replace('\'', "&#x27;");
        format!(
            "(?:{}|{}|{})",
            regex::escape(item),
            regex::escape(&plain),
            regex::escape(&quoted)
        )
    };
    let zones = |look: &Regex| -> Vec<Range<usize>> {
        if is_html {
            look.find_iter(source).map(|found| found.range()).collect()
        } else {
            vec![]
        }
    };
    let (hidden, scripts) = (zones(&HIDDEN), zones(&SCRIPT));
    let words: Vec<String> = text.split_whitespace().map(word).collect();
    let Ok(look) = Regex::new(&words.join(r"(?:\s|&nbsp;)+")) else {
        return vec![];
    };
    let inside = |zones: &[Range<usize>], place| zones.iter().any(|zone| zone.contains(&place));
    let mut spots = vec![];
    for found in look.find_iter(source) {
        if inside(&hidden, found.start()) {
            continue;
        }
        let in_script = !is_html || inside(&scripts, found.start());
        let (left, right) = (&source[..found.start()], &source[found.end()..]);
        let between_tags = left.trim_end().ends_with('>') && right.trim_start().starts_with('<');
        let quote = left
            .chars()
            .next_back()
            .filter(|mark| ['\'', '"', '`'].contains(mark));
        if between_tags || (in_script && quote.is_some() && quote == right.chars().next()) {
            spots.push(Spot {
                range: found.range(),
                in_script,
            });
        }
    }
    spots
}

pub fn one_line(text: &str) -> String {
    text.split_whitespace().collect::<Vec<_>>().join(" ")
}

/// O que vem da página, numa linha só e sem caractere de controle: assim ela não cria linhas no texto da sessão.
pub fn tame(text: &str) -> String {
    let visible: String = text
        .chars()
        .map(|letter| if letter.is_control() { ' ' } else { letter })
        .collect();
    one_line(&visible)
}

/// Corta por letras, não por bytes.
pub fn cut(text: &str, size: usize) -> String {
    text.chars().take(size).collect()
}

pub fn slugify(title: &str) -> String {
    let (mut slug, mut gap) = (String::new(), false);
    for letter in title
        .nfkd()
        .filter(char::is_ascii)
        .map(|letter| letter.to_ascii_lowercase())
    {
        if letter.is_ascii_alphanumeric() {
            if gap && !slug.is_empty() {
                slug.push('-');
            }
            slug.push(letter);
            gap = false;
        } else {
            gap = true;
        }
    }
    slug.truncate(40);
    let slug = slug.trim_matches('-');
    if slug.is_empty() {
        "pagina".to_owned()
    } else {
        slug.to_owned()
    }
}

/// Nome do projeto de onde a página veio: a raiz do git ou a própria pasta.
pub fn project_name(folder: &Path) -> String {
    let folder = fs::canonicalize(folder).unwrap_or_else(|_| folder.to_owned());
    if folder.parent().is_none() || std::env::home_dir().is_some_and(|home| home == folder) {
        return String::new();
    }
    let root = folder
        .ancestors()
        .find(|item| item.join(".git").exists())
        .unwrap_or(&folder);
    root.file_name()
        .unwrap_or_default()
        .to_string_lossy()
        .into_owned()
}
