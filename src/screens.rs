//! As telas de uma página, desenhadas uma a uma para a pessoa escolher quais viram arquivo.
//!
//! Cada escolha é uma pasta em `.telas`: `lista.json` com o que os menus da página mostraram, um PNG por tela e a
//! miniatura dele. Uma tela pode vir também da janela, do jeito que a pessoa a deixou: é um *retrato*, o HTML daquele
//! instante.

use crate::book::bind;
use crate::desktop::{downloads_folder, free_name};
use crate::disk::{Disk, remove, token};
use crate::error::{Error, Result};
use crate::export::{KINDS, Look, Scene, draw_scene, write_html};
use crate::pages::slugify;
use crate::store::Store;
use crate::tr;
use serde::{Deserialize, Serialize};
use serde_json::{Value, json};
use std::fs;
use std::path::{Path, PathBuf};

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

/// A janela fecha a escolha ao terminar, mas pode cair antes disso.
pub fn forget_old(store: &Store) {
    remove(&store.root.join(".telas"));
}

impl Session {
    pub fn new(store: &Store, id: &str, number: u32) -> Result<(String, Self)> {
        store.version_dir(id, Some(number))?;
        let name = token(8);
        let folder = store.root.join(".telas").join(&name);
        fs::create_dir_all(&folder)?;
        let session = Self {
            store: store.clone(),
            id: id.to_owned(),
            number,
            folder,
        };
        Ok((name, session))
    }

    /// Passa pelos menus da página e desenha cada tela. Demora: uns 700 ms por tela.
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

    /// Como a volta está indo.
    pub fn state(&self) -> Value {
        let end: Option<Value> = Disk::read_json(&self.folder.join(END)).ok().flatten();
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
