//! O texto que a sessão lê: o pedido primeiro, depois o que ajuda a achar e a entender o lugar.

use crate::error::Result;
use crate::pages::cut;
use crate::requests::{Element, Request, State};
use crate::shelf::Page;
use crate::store::Store;
use crate::tr;
use regex::Regex;
use std::collections::BTreeMap;
use std::fs;
use std::path::{Path, PathBuf};
use std::sync::LazyLock;
use time::OffsetDateTime;
use time::format_description::well_known::Rfc3339;

const CODE_SUFFIXES: [&str; 5] = ["html", "htm", "js", "css", "svg"];
const MAX_SOURCE: u64 = 3_000_000;
const RECENT_MINUTES: f64 = 60.0;
const MAX_HITS: usize = 3;
const LARGE: u64 = 20_000; // bytes: uns 6 mil tokens. Daí em diante a sessão é avisada antes de abrir

static OPENING: LazyLock<Regex> = LazyLock::new(|| Regex::new(r"^<[^>]*>").expect("expressão"));
static ATTRIBUTE: LazyLock<Regex> =
    LazyLock::new(|| Regex::new(r#"([\w-]+)="([^"]*)""#).expect("expressão"));
static OPEN_TAB: LazyLock<Regex> =
    LazyLock::new(|| Regex::new(r"(?:aba aberta|open tab): ([^;]*)").expect("expressão"));

type Attributes = BTreeMap<String, String>;
/// Um jeito de procurar: o nome dele e a expressão, com o que não pode vir colado antes nem depois.
struct Clue {
    label: String,
    pattern: String,
}

// Jeitos de achar um elemento no código, do mais certeiro ao mais vago. Para um jeito novo, basta pôr em FINDERS.
const FINDERS: [fn(&Attributes, &str) -> Vec<Clue>; 4] = [by_id, by_label, by_text, by_class];

fn by_id(attributes: &Attributes, _: &str) -> Vec<Clue> {
    let clue = |id: &String| Clue {
        label: format!("id=\"{id}\""),
        pattern: format!(r#"\bid=\\?["']?{}\b"#, regex::escape(id)),
    };
    attributes
        .get("id")
        .filter(|id| !id.is_empty())
        .map(clue)
        .into_iter()
        .collect()
}

fn by_label(attributes: &Attributes, _: &str) -> Vec<Clue> {
    let clue = |label: &String| Clue {
        label: format!("aria-label=\"{label}\""),
        pattern: regex::escape(label),
    };
    attributes
        .get("aria-label")
        .filter(|label| !label.is_empty())
        .map(clue)
        .into_iter()
        .collect()
}

fn by_text(_: &Attributes, text: &str) -> Vec<Clue> {
    if !(3..=80).contains(&text.chars().count()) {
        return vec![];
    }
    vec![Clue {
        label: tr!("clue_text", text = text),
        pattern: regex::escape(text),
    }]
}

fn by_class(attributes: &Attributes, _: &str) -> Vec<Clue> {
    let names = attributes
        .get("class")
        .map(String::as_str)
        .unwrap_or_default()
        .split_whitespace();
    names
        .flat_map(|name| {
            let word = regex::escape(name);
            [
                Clue {
                    label: format!("class=\"{name}\""),
                    pattern: format!(
                        r#"class(?:Name)?=\\?["'{{](?:[^"'>]*[^"'>\w-])?{word}(?:[^\w-]|$)"#
                    ),
                },
                Clue {
                    label: tr!("clue_css", name = name),
                    pattern: format!(r#"\.{word}(?:[^\w;{{}}<>"'-][^;{{}}<>"']*)?\{{"#),
                },
            ]
        })
        .collect()
}

fn opening(html: &str) -> &str {
    OPENING.find(html).map_or("", |found| found.as_str())
}

fn code_lines(folder: &Path, base: &Path, out: &mut Vec<(String, usize, String)>) {
    let mut entries: Vec<PathBuf> = fs::read_dir(folder)
        .into_iter()
        .flatten()
        .flatten()
        .map(|entry| entry.path())
        .collect();
    entries.sort();
    for path in entries {
        if path.is_dir() {
            code_lines(&path, base, out);
            continue;
        }
        let kind = path
            .extension()
            .unwrap_or_default()
            .to_string_lossy()
            .to_lowercase();
        if CODE_SUFFIXES.contains(&kind.as_str())
            && path.metadata().is_ok_and(|about| about.len() < MAX_SOURCE)
        {
            let name = path
                .strip_prefix(base)
                .unwrap_or(&path)
                .to_string_lossy()
                .replace('\\', "/");
            let source = String::from_utf8_lossy(&fs::read(&path).unwrap_or_default()).into_owned();
            out.extend(
                source
                    .lines()
                    .enumerate()
                    .map(|(place, line)| (name.clone(), place + 1, line.to_owned())),
            );
        }
    }
}

/// O achado com um pouco do que vem antes e depois.
fn excerpt(line: &str, start: usize, end: usize) -> String {
    let before: String = line[..start]
        .chars()
        .rev()
        .take(30)
        .collect::<Vec<_>>()
        .into_iter()
        .rev()
        .collect();
    format!("{before}{}{}", &line[start..end], cut(&line[end..], 90))
        .trim()
        .to_owned()
}

/// Linhas prováveis do elemento nos arquivos da versão. Marca que aparece demais não ajuda e fica fora.
fn find_in_code(folder: &Path, element: &Element) -> Vec<String> {
    let tag = opening(&element.html);
    let attributes = ATTRIBUTE
        .captures_iter(tag)
        .map(|found| (found[1].to_owned(), found[2].to_owned()))
        .collect();
    let mut lines = vec![];
    code_lines(folder, folder, &mut lines);
    let mut found: Vec<((&str, usize), String)> = vec![];
    for clue in FINDERS
        .iter()
        .flat_map(|finder| finder(&attributes, &element.trecho))
    {
        let Ok(look) = Regex::new(&clue.pattern) else {
            continue;
        };
        let hits: Vec<_> = lines
            .iter()
            .filter_map(|line| look.find(&line.2).map(|hit| (line, hit)))
            .collect();
        if (1..=4).contains(&hits.len()) {
            for ((path, number, line), hit) in hits {
                if !found
                    .iter()
                    .any(|(place, _)| *place == (path.as_str(), *number))
                {
                    let around = excerpt(line, hit.start(), hit.end());
                    found.push((
                        (path, *number),
                        format!("{path}:{number}  ({})  {around}", clue.label),
                    ));
                }
            }
        }
    }
    found
        .into_iter()
        .take(MAX_HITS)
        .map(|(_, text)| text)
        .collect()
}

/// Mesmo elemento ou um dentro do outro. Num app de abas o seletor se repete, então a aba também conta.
fn same_place(one: &Request, other: &Request) -> bool {
    let from = |item: &Request| item.wish.origem.as_ref().map(|origin| origin.id.clone());
    if from(one) != from(other) {
        return false; // são páginas diferentes, e o mesmo seletor não quer dizer nada
    }
    let tab = |item: &Request| {
        OPEN_TAB
            .captures(&item.wish.contexto)
            .map(|found| found[1].to_owned())
    };
    if let (Some(first), Some(second)) = (tab(one), tab(other))
        && first != second
    {
        return false;
    }
    let (first, second) = (&one.wish.element.seletor, &other.wish.element.seletor);
    let within =
        |inner: &str, outer: &str| format!("{inner} > ").starts_with(&format!("{outer} > "));
    !first.is_empty() && !second.is_empty() && (within(first, second) || within(second, first))
}

fn describe_element(folder: &Path, element: &Element, head: &str) -> Vec<String> {
    let hits = find_in_code(folder, element);
    let kind = if element.especie.is_empty() {
        tr!("element")
    } else {
        element.especie.clone()
    };
    let mut lines = vec![
        format!("  {head}{kind} {}", element.medida)
            .trim_end()
            .to_owned(),
    ];
    if element.lugar.is_empty() {
        lines.push(tr!("where", place = element.seletor));
    } else {
        lines.push(format!("    {}", element.lugar));
        lines.push(tr!("inside", place = element.seletor));
    }
    lines.extend(hits.iter().map(|hit| tr!("code", hit = hit)));
    if !element.trecho.is_empty() {
        lines.push(tr!("seen_text", text = cut(&element.trecho, 120)));
    }
    if !element.estilo.is_empty() {
        lines.push(tr!("style", style = element.estilo));
    }
    if !element.html.is_empty() {
        // com a linha do código em mãos, basta a etiqueta de abertura: o resto a sessão lê no arquivo
        let tag = opening(&element.html);
        let short = if hits.is_empty() {
            cut(&element.html, 500)
        } else if tag.is_empty() {
            element.html.clone()
        } else {
            tag.to_owned()
        };
        lines.push(format!("    html: {short}"));
    }
    lines
}

/// Um "cara?" quase sempre fala do que acabou de mudar.
fn last_change(page: &Page, item: &Request) -> Option<String> {
    let seen = page
        .versions
        .iter()
        .find(|version| version.n == item.versao)?;
    if seen.note.is_empty() || seen.n == 1 {
        return None;
    }
    let (asked, changed) = (
        OffsetDateTime::parse(&item.criado, &Rfc3339).ok()?,
        OffsetDateTime::parse(&seen.created, &Rfc3339).ok()?,
    );
    let minutes = (asked - changed).whole_seconds() as f64 / 60.0;
    let recent = (0.0..=RECENT_MINUTES).contains(&minutes);
    recent.then(|| {
        tr!(
            "last_change",
            minutes = minutes.round(),
            number = seen.n,
            note = cut(&seen.note, 200)
        )
    })
}

/// Quanto há de código para ler. Imagem não conta: ninguém a lê como texto.
fn source_size(folder: &Path) -> u64 {
    let entries = fs::read_dir(folder).into_iter().flatten().flatten();
    entries
        .map(|entry| entry.path())
        .map(|path| match path.extension() {
            _ if path.is_dir() => source_size(&path),
            Some(kind)
                if CODE_SUFFIXES
                    .iter()
                    .any(|known| kind.eq_ignore_ascii_case(known)) =>
            {
                path.metadata().map_or(0, |about| about.len())
            }
            _ => 0,
        })
        .sum()
}

/// Quem manda uma página que está mostrando opções está falando delas.
fn offered_options(store: &Store, id: &str) -> Vec<String> {
    let Some(offer) = store.get(id).ok().and_then(|page| page.options) else {
        return vec![];
    };
    let mut lines = vec![tr!("offered")];
    for item in offer.items {
        let note = if item.note.is_empty() {
            String::new()
        } else {
            format!(" ({})", item.note)
        };
        if let Ok(folder) = store.option_dir(id, &item.key) {
            lines.push(format!(
                "    {}{note}: {}",
                item.key.to_uppercase(),
                folder.display()
            ));
        }
    }
    lines
}

fn describe_request(
    store: &Store,
    page: &Page,
    item: &Request,
    history: &[Request],
) -> Result<Vec<String>> {
    let wish = &item.wish;
    let said = if wish.pedido.is_empty() {
        tr!("no_comment")
    } else {
        wish.pedido.clone()
    };
    let mut lines = vec![String::new(), tr!("request", number = item.n, text = said)];
    match &wish.origem {
        Some(origin) => lines.push(tr!(
            "from_other",
            title = origin.title,
            version = origin.versao
        )),
        None => {
            if item.versao != page.live {
                lines.push(tr!("seen_at", seen = item.versao, live = page.live));
            }
            lines.extend(last_change(page, item));
        }
    }
    let photos = store.requests.photos(&page.id, item);
    if let Some((first, more)) = photos.split_first() {
        lines.push(if more.is_empty() {
            tr!("photo", path = first.display())
        } else {
            tr!("photos", count = photos.len(), path = first.display())
        });
        lines.extend(more.iter().map(|path| format!("    {}", path.display())));
    }
    if wish.rabisco {
        lines.push(tr!("scribble"));
    }
    if !wish.contexto.is_empty() {
        lines.push(tr!("situation", text = wish.contexto));
    }
    let (mut folder, mut owner) = (store.version_dir(&page.id, None)?, &page.id);
    if let Some(origin) = &wish.origem {
        owner = &origin.id;
        // ela pode ter sido apagada, e nos arquivos desta não há o que procurar
        folder = PathBuf::new();
        if let Ok(theirs) = store.version_dir(owner, Some(origin.versao)) {
            lines.push(tr!("their_files", path = theirs.display()));
            folder = theirs;
            if wish.opcao.is_empty() && wish.element.seletor.is_empty() {
                let size = source_size(&folder);
                if size > LARGE {
                    lines.push(tr!("large", size = size / 1000, id = owner));
                }
                lines.extend(offered_options(store, owner));
            }
        }
    }
    // as opções podem já ter saído de cena
    if !wish.opcao.is_empty()
        && let Ok(option) = store.option_dir(owner, &wish.opcao)
    {
        lines.push(tr!(
            "option_files",
            key = wish.opcao.to_uppercase(),
            path = option.display()
        ));
        folder = option;
    }
    if wish.element.seletor.is_empty() {
        lines.push(if wish.opcao.is_empty() {
            tr!("whole_page")
        } else {
            tr!("whole_option")
        });
    } else {
        let elements: Vec<&Element> = std::iter::once(&wish.element).chain(&wish.mais).collect();
        let many = elements.len() > 1;
        if many {
            lines.push(tr!("many_elements", count = elements.len()));
        }
        for (place, element) in elements.into_iter().enumerate() {
            let head = if many {
                format!("{}. ", place + 1)
            } else {
                String::new()
            };
            lines.extend(describe_element(&folder, element, &head));
            if many && !element.tela.is_empty() {
                lines.push(tr!("open_tab", name = element.tela));
            }
        }
    }
    let solved =
        |old: &&Request| old.n < item.n && old.estado == State::Feito && same_place(old, item);
    let before: Vec<&Request> = history.iter().filter(solved).collect();
    if !before.is_empty() {
        lines.push(tr!("asked_before"));
        let last = &before[before.len().saturating_sub(3)..];
        lines.extend(
            last.iter()
                .map(|old| format!("    v{}: {}", old.feito_em.unwrap_or(0), old.wish.pedido)),
        );
    }
    Ok(lines)
}

fn describe_answer(item: &Request) -> Vec<String> {
    let wish = &item.wish;
    let said = if wish.pedido.is_empty() {
        tr!("you_decide")
    } else {
        wish.pedido.clone()
    };
    let question = wish.pergunta.clone().unwrap_or_default();
    let mut lines = vec![
        String::new(),
        tr!("answer", question = question, text = said),
    ];
    let css = wish.css.as_ref().filter(|css| !css.is_empty());
    lines.extend(css.map(|css| tr!("answer_css", css = css)));
    lines
}

pub fn describe_requests(store: &Store, page: &Page, items: &[Request]) -> Result<String> {
    let of = |kind: &str| {
        items
            .iter()
            .filter(move |item| item.wish.tipo.as_deref() == Some(kind))
            .collect::<Vec<_>>()
    };
    let wishes: Vec<&Request> = items
        .iter()
        .filter(|item| item.wish.tipo.is_none())
        .collect();
    let history = store.requests.list(&page.id)?;
    let folder = store.version_dir(&page.id, None)?;
    let mut lines = vec![
        if wishes.len() == 1 {
            tr!("one_request", title = page.title)
        } else {
            tr!("requests", count = wishes.len(), title = page.title)
        },
        tr!(
            "page_line",
            id = page.id,
            live = page.live,
            path = folder.display()
        ),
        tr!("trust"),
    ];
    for item in of("escolha") {
        lines.extend([
            String::new(),
            tr!("choice", label = item.wish.pedido, number = item.versao),
        ]);
    }
    of("resposta")
        .into_iter()
        .for_each(|item| lines.extend(describe_answer(item)));
    for item in &wishes {
        lines.extend(describe_request(store, page, item, &history)?);
    }
    if !wishes.is_empty() {
        let numbers = wishes
            .iter()
            .map(|item| item.n.to_string())
            .collect::<Vec<_>>()
            .join(" ");
        lines.extend([
            String::new(),
            tr!(
                "publish_hint",
                id = page.id,
                live = page.live,
                numbers = numbers
            ),
        ]);
    }
    Ok(lines.join("\n"))
}
