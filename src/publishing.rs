//! Tudo que cria versão: publicar, restaurar, trocar um texto e escolher uma opção.

use crate::disk::{Disk, Files, remove, token};
use crate::error::{Error, Kind, Result};
use crate::pages::{collect_files, cut, escape_html, inspect, one_line, slugify, text_spots};
use crate::requests::{RequestBox, Wish};
use crate::shelf::{Choice, OPTION_KEYS, Offer, Page, Shelf, Version, now};
use crate::tr;
use std::fs;
use std::ops::Range;
use std::path::{Path, PathBuf};

const CODE_FILES: [&str; 3] = ["html", "htm", "js"];

/// O que acompanha uma publicação, seja página nova ou versão.
#[derive(Debug, Clone, Default)]
pub struct Details {
    pub title: String,
    pub id: Option<String>,
    pub base: Option<u32>,
    pub project: String,
    pub done: Vec<u32>,
}

#[derive(Clone)]
pub struct Publisher {
    shelf: Shelf,
    requests: RequestBox,
}

impl Publisher {
    pub fn new(shelf: Shelf, requests: RequestBox) -> Self {
        Self { shelf, requests }
    }

    /// Grava tudo o que acompanha a versão e só então troca o meta.json: ninguém vê meia publicação.
    fn add_version(&self, mut page: Page, files: &Files, note: &str, done: &[u32]) -> Result<Page> {
        let folder = self.shelf.root.join(&page.id);
        let number = page.live + 1;
        let (staging, last) = (
            Disk::stage(&folder, files)?,
            folder.join(format!("v{number}")),
        );
        remove(&last); // sobra de uma publicação interrompida antes do meta.json
        fs::rename(staging, last)?;
        page.updated = now();
        page.live = number;
        page.versions.push(Version {
            n: number,
            created: page.updated.clone(),
            note: note.to_owned(),
        });
        page.options = None; // opções e pergunta eram sobre a versão anterior
        page.question = None;
        self.requests.solve(&page.id, number, done)?;
        self.shelf.write(&page)?;
        remove(&folder.join("opcoes"));
        Ok(page)
    }

    /// Página existente, conferida: quem republica precisa ter lido a versão atual.
    fn open_page(&self, id: &str, details: &Details) -> Result<Page> {
        let mut page = self.shelf.get(id)?;
        let base = details
            .base
            .ok_or_else(|| Error::new(tr!("needs_base", live = page.live)))?;
        if base != page.live {
            return Err(Error::of(
                Kind::Conflict,
                tr!("conflict", live = page.live, base = base),
            ));
        }
        self.requests.check(id, &details.done)?;
        if page.project.is_empty() {
            page.project.clone_from(&details.project);
        }
        Ok(page)
    }

    fn new_page(title: String, details: &Details) -> Result<Page> {
        if title.is_empty() {
            return Err(Error::new(tr!("needs_title")));
        }
        if !details.done.is_empty() {
            return Err(Error::new(tr!("solves_needs_id")));
        }
        Ok(Page {
            id: format!("{}-{}", slugify(&title), token(3)),
            title,
            project: details.project.clone(),
            created: now(),
            updated: String::new(),
            live: 0,
            versions: vec![],
            options: None,
            deleted: None,
            question: None,
            rest: Default::default(),
        })
    }

    pub fn publish(
        &self,
        source: &Path,
        note: &str,
        details: &Details,
    ) -> Result<(Page, Vec<String>)> {
        let found = inspect(source)?;
        let title = one_line(&details.title);
        let _lock = self.shelf.disk.lock()?;
        let mut page = match &details.id {
            Some(id) => self.open_page(id, details)?,
            None => Self::new_page(
                if title.is_empty() {
                    found.title
                } else {
                    title.clone()
                },
                details,
            )?,
        };
        if !title.is_empty() {
            page.title = title;
        }
        Ok((
            self.add_version(page, &found.files, note, &details.done)?,
            found.warnings,
        ))
    }

    /// Restaurar cria uma versão nova com o conteúdo antigo; o histórico não se perde.
    pub fn restore(&self, id: &str, number: u32) -> Result<Page> {
        let _lock = self.shelf.disk.lock()?;
        let (files, _) = collect_files(&self.shelf.version_dir(id, Some(number))?)?;
        self.add_version(
            self.shelf.get(id)?,
            &files,
            &tr!("note_restored", number = number),
            &[],
        )
    }

    /// Troca um texto da página sem passar pela sessão. Só quando há um lugar certo e seguro para mexer.
    pub fn edit_text(&self, id: &str, number: u32, before: &str, after: &str) -> Result<Page> {
        let (before, after) = (one_line(before), one_line(after));
        if before.is_empty() || after.is_empty() || before == after {
            return Err(Error::new(tr!("write_new_text")));
        }
        let _lock = self.shelf.disk.lock()?;
        let page = self.shelf.get(id)?;
        if number != page.live {
            return Err(Error::of(
                Kind::Conflict,
                tr!("already_at", live = page.live),
            ));
        }
        let (mut files, _) = collect_files(&self.shelf.version_dir(id, None)?)?;
        let (name, changed) = replace_text(&files, &before, &after)?;
        let draft = self.shelf.root.join(format!(".novo{}", token(6)));
        Disk::replace(&draft, &changed, false)?;
        files.insert(name, draft.clone());
        let note = tr!(
            "note_text",
            before = cut(&before, 60),
            after = cut(&after, 60)
        );
        let page = self.add_version(page, &files, &note, &[]);
        remove(&draft);
        page
    }

    /// Duas a quatro saídas para o mesmo pedido, até a pessoa escolher uma.
    pub fn offer(
        &self,
        sources: &[PathBuf],
        notes: &[String],
        details: &Details,
    ) -> Result<(Page, Vec<String>)> {
        if !(2..=OPTION_KEYS.len()).contains(&sources.len()) {
            return Err(Error::new(tr!(
                "how_many_options",
                limit = OPTION_KEYS.len()
            )));
        }
        let looked = sources
            .iter()
            .map(|source| inspect(source))
            .collect::<Result<Vec<_>>>()?;
        let title = one_line(&details.title);
        let _lock = self.shelf.disk.lock()?;
        let mut page = match &details.id {
            Some(id) => self.open_page(id, details)?,
            None => {
                // página nova já nasce com a primeira opção, para nunca ficar vazia
                let found = if title.is_empty() {
                    looked[0].title.clone()
                } else {
                    title.clone()
                };
                self.add_version(Self::new_page(found, details)?, &looked[0].files, "", &[])?
            }
        };
        if !title.is_empty() {
            page.title = title;
        }
        // tudo pronto antes de desmontar a oferta da mesa: a nova pode partir de uma opção dela
        let folder = self.shelf.root.join(&page.id);
        let table = folder.join(format!(".nova{}", token(6)));
        fs::create_dir(&table)?;
        let (mut items, mut warnings) = (vec![], vec![]);
        for (place, (key, found)) in OPTION_KEYS.iter().zip(looked).enumerate() {
            let staged = Disk::stage(&table, &found.files)
                .and_then(|path| Ok(fs::rename(path, table.join(key))?));
            if let Err(error) = staged {
                remove(&table);
                return Err(error);
            }
            let note = notes
                .get(place)
                .map(|note| one_line(note))
                .unwrap_or_default();
            items.push(Choice {
                key: (*key).to_owned(),
                note,
            });
            let letter = key.to_uppercase();
            warnings.extend(
                found
                    .warnings
                    .into_iter()
                    .map(|text| tr!("option_warning", key = letter, text = text)),
            );
        }
        let mut done = details.done.clone();
        done.sort_unstable();
        page.question = None;
        page.options = Some(Offer {
            token: token(4),
            done,
            items,
        });
        page.updated = now();
        remove(&folder.join("opcoes"));
        fs::rename(table, folder.join("opcoes"))?;
        self.shelf.write(&page)?;
        Ok((page, warnings))
    }

    /// A opção escolhida vira a versão atual, e a sessão que esperava fica sabendo.
    pub fn choose(&self, id: &str, key: &str) -> Result<Page> {
        let _lock = self.shelf.disk.lock()?;
        let (files, _) = collect_files(&self.shelf.option_dir(id, key)?)?;
        let page = self.shelf.get(id)?;
        let offer = page
            .options
            .clone()
            .ok_or_else(|| Error::missing(tr!("no_option", id = id, key = key)))?;
        let note = offer
            .items
            .iter()
            .find(|item| item.key == key)
            .map(|item| item.note.clone())
            .unwrap_or_default();
        let mut label = tr!("option_name", key = key.to_uppercase());
        if !note.is_empty() {
            label = format!("{label}: {note}");
        }
        let page = self.add_version(page, &files, &label, &offer.done)?;
        let notice = Wish {
            tipo: Some("escolha".to_owned()),
            pedido: label,
            ..Wish::default()
        };
        self.requests.tell(id, page.live, notice)?;
        Ok(page)
    }
}

fn replace_text(files: &Files, before: &str, after: &str) -> Result<(String, String)> {
    let mut places: Vec<(&String, String, Range<usize>, bool)> = vec![];
    for (name, path) in files {
        let kind = path
            .extension()
            .unwrap_or_default()
            .to_string_lossy()
            .to_lowercase();
        let Some(source) = fs::read(path)
            .ok()
            .and_then(|raw| String::from_utf8(raw).ok())
        else {
            continue;
        };
        if CODE_FILES.contains(&kind.as_str()) {
            for spot in text_spots(&source, before, kind != "js") {
                places.push((name, source.clone(), spot.range, spot.in_script));
            }
        }
    }
    let refuse = |text| Err(Error::of(Kind::NotEditable, text));
    if places.len() > 1 {
        return refuse(tr!("text_repeated"));
    }
    let Some((name, source, range, in_script)) = places.pop() else {
        return refuse(tr!("text_from_code"));
    };
    if in_script && after.contains(['\\', '\'', '"', '`', '$', '<', '>', '&', '{', '}']) {
        return refuse(tr!("text_in_script"));
    }
    let after = if in_script {
        after.to_owned()
    } else {
        escape_html(after)
    };
    Ok((
        name.clone(),
        format!("{}{after}{}", &source[..range.start], &source[range.end..]),
    ))
}
