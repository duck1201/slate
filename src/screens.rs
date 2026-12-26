//! As telas de uma página, desenhadas uma a uma para a pessoa escolher quais viram arquivo.
//!
//! Cada escolha é uma pasta em `.telas`: `lista.json` com o que os menus da página mostraram, um PNG por tela e a
//! miniatura dele. Uma tela pode vir também da janela, do jeito que a pessoa a deixou: é um *retrato*, o HTML daquele
//! instante.
//!
//! O que os menus mostraram fica guardado enquanto o programa está aberto: a versão de uma página não muda, então
//! desenhar de novo daria no mesmo. O retrato, não: vai embora com a caixa.

use crate::book::bind;
use crate::desktop::{downloads_folder, free_name};
use crate::disk::{Disk, remove, size as size_on_disk, token};
use crate::error::{Error, Result};
use crate::export::{KINDS, Look, Scene, draw_scene, write_html};
use crate::pages::slugify;
use crate::store::Store;
use crate::tr;
use serde::{Deserialize, Serialize};
use serde_json::{Value, json};
use std::fs;
use std::path::{Path, PathBuf};
use std::sync::Mutex;
use std::time::Duration;

pub const LIST: &str = "lista.json";
const END: &str = "fim.json";
pub const SIZE: (u32, u32) = (1280, 900);

/// Uma tela a que um menu da página leva.
#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct Screen {
    #[serde(default)]
    pub arquivo: String,
    pub nome: String,
    /// 0 é o menu principal; os outros são estados e abas menores.
    pub grupo: u32,
    /// Já estava aberta quando a página abriu.
    #[serde(default)]
    pub aberta: bool,
}

/// A miniatura de uma tela.
pub fn small(path: &Path) -> PathBuf {
    path.with_extension("p.png")
}

#[derive(Clone)]
pub struct Session {
    store: Store,
    id: String,
    number: u32,
    folder: PathBuf,
}

const MOST_KEPT: usize = 4; // páginas
const HEAVIEST: u64 = 60_000_000; // bytes, com todas juntas. Uma página de dez telas ocupa uns 3 milhões
const SAME_SIZE: f64 = 0.1; // a janela cresceu menos que isto: as telas guardadas ainda servem

struct Kept {
    place: String,
    session: Session,
    size: (u32, u32),
}

/// As escolhas guardadas, da usada há mais tempo à mais recente.
#[derive(Default)]
pub struct Shelved(Mutex<Vec<Kept>>);

impl Shelved {
    pub fn find(&self, place: &str) -> Result<Session> {
        let kept = self.0.lock().expect("telas");
        let found = kept.iter().find(|one| one.place == place);
        found
            .map(|one| one.session.clone())
            .ok_or_else(|| Error::missing(tr!("nothing_here")))
    }

    /// A escolha desta versão: a guardada ou, com `true`, uma nova que ainda precisa dar a volta pelas telas.
    pub fn open(
        &self,
        store: &Store,
        id: &str,
        number: u32,
        size: (u32, u32),
    ) -> Result<(String, Session, bool)> {
        let mut kept = self.0.lock().expect("telas");
        let serves = |one: &Kept| {
            let near = |one: u32, other: u32| {
                f64::from(one.abs_diff(other)) <= f64::from(other) * SAME_SIZE
            };
            (one.session.id.as_str(), one.session.number) == (id, number)
                && near(one.size.0, size.0)
                && near(one.size.1, size.1)
                && !one.session.failed()
        };
        if let Some(at) = kept.iter().position(serves) {
            let one = kept.remove(at);
            let found = (one.place.clone(), one.session.clone(), false);
            kept.push(one);
            return Ok(found);
        }
        let (place, session) = Session::new(store, id, number)?;
        // uma volta de cada vez, e de cada página só a última
        discard(&mut kept, |one| {
            one.session.id == id || !one.session.ended()
        });
        kept.push(Kept {
            place: place.clone(),
            session: session.clone(),
            size,
        });
        while kept.len() > 1
            && (kept.len() > MOST_KEPT
                || kept
                    .iter()
                    .map(|one| size_on_disk(&one.session.folder))
                    .sum::<u64>()
                    > HEAVIEST)
        {
            kept.remove(0).session.forget();
        }
        Ok((place, session, true))
    }

    /// A página foi embora.
    pub fn forget(&self, id: &str) {
        discard(&mut self.0.lock().expect("telas"), |one| {
            one.session.id == id
        });
    }
}

fn discard(kept: &mut Vec<Kept>, gone: impl Fn(&Kept) -> bool) {
    kept.retain(|one| {
        let leaves = gone(one);
        if leaves {
            one.session.forget(); // quem ainda desenhava nota que a pasta sumiu, e para
        }
        !leaves
    });
}

const COMMAND: &str = "comando-";
const COMMAND_LASTS: Duration = Duration::from_secs(600); // mais velha que isto, sobrou de um que caiu

/// Ao fechar o programa, e ao abrir: ele pode ter caído. A pasta de um comando em andamento não é da janela.
pub fn forget_old(store: &Store) {
    let folder = store.root.join(".telas");
    let working = |entry: &fs::DirEntry| {
        let changed = entry.metadata().and_then(|about| about.modified());
        entry.file_name().to_string_lossy().starts_with(COMMAND)
            && changed.is_ok_and(|when| when.elapsed().is_ok_and(|age| age < COMMAND_LASTS))
    };
    let entries = fs::read_dir(&folder).into_iter().flatten().flatten();
    entries
        .filter(|entry| !working(entry))
        .for_each(|entry| remove(&entry.path()));
    let _ = fs::remove_dir(folder); // só sai se ficou vazia
}

impl Session {
    pub fn new(store: &Store, id: &str, number: u32) -> Result<(String, Self)> {
        let name = token(8);
        let session = Self::named(store, id, number, &name)?;
        Ok((name, session))
    }

    /// Para um comando do terminal, que não depende de haver janela.
    pub fn for_command(store: &Store, id: &str, number: u32) -> Result<Self> {
        Self::named(store, id, number, &format!("{COMMAND}{}", token(8)))
    }

    fn named(store: &Store, id: &str, number: u32, name: &str) -> Result<Self> {
        store.version_dir(id, Some(number))?;
        let folder = store.root.join(".telas").join(name);
        fs::create_dir_all(&folder)?;
        Ok(Self {
            store: store.clone(),
            id: id.to_owned(),
            number,
            folder,
        })
    }

    /// Passa pelos menus da página e desenha cada tela. Demora: uns 400 ms por tela.
    pub fn tour(&self, size: (u32, u32), plain: bool) -> Result<Vec<Screen>> {
        let scene = Scene {
            size: Some(size),
            plain,
            portrait: None,
        };
        let done = self.draw(&self.folder, Look::Screens, &scene);
        let said = done.as_ref().err().map(ToString::to_string);
        // a pessoa pode ter desistido no meio, e aí a pasta já não existe
        let _ = Disk::replace(
            &self.folder.join(END),
            &json!({ "erro": said }).to_string(),
            false,
        );
        done?;
        Ok(self.list())
    }

    fn draw(&self, target: &Path, look: Look, scene: &Scene) -> Result<()> {
        let number = self.number.to_string();
        draw_scene(&self.store, &self.id, &number, target, look, scene)
    }

    fn list(&self) -> Vec<Screen> {
        Disk::read_json(&self.folder.join(LIST))
            .ok()
            .flatten()
            .unwrap_or_default()
    }

    fn end(&self) -> Option<Value> {
        Disk::read_json(&self.folder.join(END)).ok().flatten()
    }

    fn ended(&self) -> bool {
        self.end().is_some()
    }

    fn failed(&self) -> bool {
        self.end().is_some_and(|end| !end["erro"].is_null())
    }

    /// Como a volta está indo.
    pub fn state(&self) -> Value {
        let end = self.end();
        let mut screens = vec![];
        for screen in self.list() {
            let ready = small(&self.path(&screen.arquivo)).is_file();
            if ready || end.is_none() {
                let mut whole = json!(screen);
                whole["pronta"] = json!(ready);
                screens.push(whole);
            }
        }
        let error = end.as_ref().map_or(&Value::Null, |end| &end["erro"]);
        json!({ "telas": screens, "fim": end.is_some(), "erro": error })
    }

    fn path(&self, name: &str) -> PathBuf {
        self.folder.join(format!("{name}.png"))
    }

    /// O nome vem de fora: só vale o que é desta pasta.
    pub fn picture(&self, name: &str) -> Result<PathBuf> {
        let plain = !name.is_empty() && name.bytes().all(|byte| byte.is_ascii_alphanumeric());
        let path = self.path(name);
        if plain && path.is_file() {
            Ok(path)
        } else {
            Err(Error::missing(tr!("no_file", name = name)))
        }
    }

    pub fn portrait(&self, html: &str, size: (u32, u32)) -> Result<String> {
        let name = format!("r{}", token(4));
        let source = self.folder.join(format!("{name}.html"));
        fs::write(&source, html)?;
        let scene = Scene {
            size: Some(size),
            portrait: Some(&source),
            ..Scene::default()
        };
        self.draw(&self.path(&name), Look::Screen, &scene)?;
        Ok(name)
    }

    /// Um PDF ou, com várias imagens, uma pasta delas. Devolve o que a pessoa vai querer abrir.
    /// `labels` são os nomes que a pessoa viu, na mesma ordem.
    pub fn save(&self, names: &[String], labels: &[String], kind: &str) -> Result<PathBuf> {
        let title = slugify(&self.store.get(&self.id)?.title);
        let target = downloads_folder().join(format!("{title}-v{}", self.number));
        let paths: Vec<PathBuf> = names
            .iter()
            .map(|name| self.picture(name))
            .collect::<Result<_>>()?;
        match (kind, &paths[..]) {
            ("html", _) => {
                let target = free_name(named(&target, "html"));
                write_html(&self.store, &self.id, self.number, &target)?;
                Ok(target)
            }
            (_, []) => Err(Error::new(tr!("no_screens"))),
            ("pdf", [only]) if only.with_extension("html").is_file() => {
                // uma só, vinda da janela: o texto continua sendo texto
                let (target, source) = (
                    free_name(named(&target, "pdf")),
                    only.with_extension("html"),
                );
                let scene = Scene {
                    size: None,
                    portrait: Some(&source),
                    ..Scene::default()
                };
                self.draw(&target, Look::Pdf, &scene)?;
                Ok(target)
            }
            ("pdf", _) => {
                let target = free_name(named(&target, "pdf"));
                write_book(&paths, &target)?;
                Ok(target)
            }
            ("png", [only]) => {
                let target = free_name(named(&target, "png"));
                fs::copy(only, &target)?;
                Ok(target)
            }
            ("png", _) => {
                let target = free_name(target);
                write_album(&paths, labels.iter().map(String::as_str), &target)?;
                Ok(target)
            }
            _ => Err(Error::new(tr!("file_kinds", kinds = KINDS.join(", ")))),
        }
    }

    /// Pelo terminal: o menu principal inteiro, num PDF ou numa pasta de imagens.
    pub fn save_all(&self, target: &Path) -> Result<Vec<Screen>> {
        if target.exists() {
            return Err(Error::new(tr!("target_exists", path = target.display())));
        }
        let book = target
            .extension()
            .is_some_and(|kind| kind.eq_ignore_ascii_case("pdf"));
        let mut screens = self.tour(SIZE, !book)?;
        screens.retain(|screen| screen.grupo == 0 && self.picture(&screen.arquivo).is_ok());
        let paths: Vec<PathBuf> = screens
            .iter()
            .map(|screen| self.path(&screen.arquivo))
            .collect();
        if book {
            write_book(&paths, target)?;
        } else {
            write_album(
                &paths,
                screens.iter().map(|screen| screen.nome.as_str()),
                target,
            )?;
        }
        Ok(screens)
    }

    pub fn forget(&self) {
        remove(&self.folder);
    }

    pub fn drop_portraits(&self) {
        let entries = fs::read_dir(&self.folder).into_iter().flatten().flatten();
        entries
            .filter(|entry| entry.file_name().to_string_lossy().starts_with('r'))
            .for_each(|entry| remove(&entry.path()));
    }
}

/// Acrescenta o fim do nome. `with_extension` cortaria um título com ponto.
fn named(path: &Path, kind: &str) -> PathBuf {
    let mut whole = path.as_os_str().to_owned();
    whole.push(format!(".{kind}"));
    whole.into()
}

fn write_book(paths: &[PathBuf], target: &Path) -> Result<()> {
    let sheets: Vec<Vec<u8>> = paths.iter().map(fs::read).collect::<std::io::Result<_>>()?;
    Ok(fs::write(target, bind(&sheets)?)?)
}

fn write_album<'a>(
    paths: &[PathBuf],
    mut names: impl Iterator<Item = &'a str>,
    target: &Path,
) -> Result<()> {
    fs::create_dir_all(target)?;
    for (place, path) in paths.iter().enumerate() {
        let name = format!(
            "{:02} {}",
            place + 1,
            slugify(names.next().unwrap_or_default())
        );
        fs::copy(path, target.join(format!("{}.png", name.trim_end())))?;
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::publishing::Details;

    fn shop() -> (tempfile::TempDir, Store, String) {
        let folder = tempfile::tempdir().unwrap();
        let store = Store::at(&folder.path().join("acervo")).unwrap();
        let source = folder.path().join("p.html");
        fs::write(&source, "<title>Loja</title>").unwrap();
        let published = store.publisher.publish(&source, "", &Details::default());
        let id = published.unwrap().0.id;
        (folder, store, id)
    }

    /// Aqui o desenho sempre falha: o programa chamado é o destes testes, que não sabe desenhar.
    #[test]
    fn tour_that_fails_says_so_and_can_be_tried_again() {
        let (_folder, store, id) = shop();
        let shelved = Shelved::default();
        let (place, session, _) = shelved.open(&store, &id, 1, SIZE).unwrap();
        assert!(session.tour(SIZE, false).is_err());
        let state = shelved.find(&place).unwrap().state();
        assert_eq!(state["fim"], true);
        assert!(state["erro"].is_string());
        assert!(shelved.open(&store, &id, 1, SIZE).unwrap().2);
    }

    #[test]
    fn window_that_opens_or_closes_does_not_stop_a_command_saving_screens() {
        let (_folder, store, id) = shop();
        let (_, window) = Session::new(&store, &id, 1).unwrap();
        let command = Session::for_command(&store, &id, 1).unwrap();
        forget_old(&store);
        assert!(!window.folder.exists());
        assert!(command.folder.exists());
    }
}
