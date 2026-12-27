//! Imagem pequena de cada página para a lista, e de cada opção para a coluna ao lado: em segundo plano, uma por vez.

use crate::disk::{remove, token};
use crate::error::Result;
use crate::export::{Look, draw_apart};
use crate::shelf::{Page, owner};
use crate::store::Store;
use std::collections::{BTreeSet, VecDeque};
use std::fs;
use std::path::{Path, PathBuf};
use std::sync::{Arc, Condvar, Mutex};
use std::thread::{sleep, spawn};
use std::time::Duration;

const PATIENCE: Duration = Duration::from_secs(5); // abrir a janela vem antes de enfeitar a lista
const BREATH: Duration = Duration::from_millis(500);
const ABANDONED: Duration = Duration::from_secs(300); // rascunho mais velho é de um programa que morreu

/// (acervo, página, versão ou letra da opção, destino, feitio)
type Draw = Box<dyn Fn(&Store, &str, &str, &Path, Look) -> Result<()> + Send + Sync>;

#[derive(Clone)]
struct Job {
    id: String,
    /// A versão ou a letra da opção.
    what: String,
    target: PathBuf,
    look: Look,
}

#[derive(Default)]
struct Line {
    waiting: VecDeque<Job>,
    asked: BTreeSet<PathBuf>,
    failed: BTreeSet<PathBuf>,
}

pub struct Covers {
    store: Store,
    draw: Draw,
    folder: PathBuf,
    line: Mutex<Line>,
    news: Condvar,
}

impl Covers {
    pub fn new(store: Store, draw: Draw) -> Result<Self> {
        let folder = store.pictures_folder();
        fs::create_dir_all(&folder)?;
        Ok(Self {
            store,
            draw,
            folder,
            line: Mutex::default(),
            news: Condvar::new(),
        })
    }

    /// Com as imagens desenhadas de verdade, cada uma num processo à parte.
    pub fn drawn(store: &Store) -> Result<Self> {
        let draw = |store: &Store, id: &str, what: &str, target: &Path, look: Look| {
            draw_apart(store, id, what, target, look)
        };
        Self::new(store.clone(), Box::new(draw))
    }

    pub fn start(self) -> Arc<Self> {
        let (covers, worker) = {
            let covers = Arc::new(self);
            (covers.clone(), covers)
        };
        spawn(move || {
            sleep(PATIENCE);
            worker.forget_old();
            loop {
                let job = worker.next();
                worker.make(&job);
                if job.look == Look::Cover {
                    sleep(BREATH); // a miniatura a pessoa está esperando: entre elas não há pausa
                }
            }
        });
        covers
    }

    pub fn path(&self, id: &str, number: u32) -> PathBuf {
        self.folder.join(format!("{id}-{number}.png"))
    }

    pub fn option_path(&self, id: &str, token: &str, key: &str) -> PathBuf {
        self.folder.join(format!("{id}-{token}{key}.png"))
    }

    fn cover(&self, page: &Page) -> Job {
        let (id, what) = (page.id.clone(), page.live.to_string());
        Job {
            target: self.path(&id, page.live),
            id,
            what,
            look: Look::Cover,
        }
    }

    fn option(&self, id: &str, token: &str, key: &str) -> Job {
        let target = self.option_path(id, token, key);
        Job {
            id: id.to_owned(),
            what: key.to_owned(),
            target,
            look: Look::Miniature,
        }
    }

    /// Já existe? Se não, entra na fila. Uma que falhou não é tentada de novo nesta janela.
    pub fn ready(&self, page: &Page) -> bool {
        self.ask(self.cover(page))
    }

    /// Como ready, mas passa na frente das capas. `None`: esta não vai ter imagem.
    pub fn option_ready(&self, id: &str, token: &str, key: &str) -> Option<bool> {
        let job = self.option(id, token, key);
        let target = job.target.clone();
        let ready = self.ask(job);
        let failed = self.line.lock().expect("fila").failed.contains(&target);
        (ready || !failed).then_some(ready)
    }

    fn ask(&self, job: Job) -> bool {
        if job.target.is_file() {
            return true;
        }
        let mut line = self.line.lock().expect("fila");
        if line.asked.insert(job.target.clone()) {
            let place = match job.look {
                Look::Miniature => line
                    .waiting
                    .iter()
                    .take_while(|job| job.look == Look::Miniature)
                    .count(),
                _ => line.waiting.len(),
            };
            line.waiting.insert(place, job);
            self.news.notify_one();
        }
        false
    }

    fn next(&self) -> Job {
        let mut line = self.line.lock().expect("fila");
        loop {
            match line.waiting.pop_front() {
                Some(job) => return job,
                None => line = self.news.wait(line).expect("fila"),
            }
        }
    }

    fn make(&self, job: &Job) {
        match self.try_make(job) {
            Ok(false) => return, // a página já andou: a imagem nova vem atrás
            Ok(true) => {}
            Err(_) => {
                let mut line = self.line.lock().expect("fila");
                if self.store.get(&job.id).is_ok() {
                    line.failed.insert(job.target.clone());
                } else {
                    line.asked.remove(&job.target); // foi para a lixeira, e pode voltar
                }
            }
        }
        let _ = self.store.disk.touch();
    }

    fn try_make(&self, job: &Job) -> Result<bool> {
        if !self.current(&job.id)?.contains(&job.target) {
            return Ok(false);
        }
        let name = job.target.file_name().unwrap_or_default().to_string_lossy();
        // um nome só deste desenho: outra janela pode estar fazendo a mesma imagem
        let draft = job.target.with_file_name(format!(".{}-{name}", token(4)));
        let drawn = (self.draw)(&self.store, &job.id, &job.what, &draft, job.look);
        if let Err(error) = drawn {
            remove(&draft);
            return Err(error);
        }
        fs::rename(draft, &job.target)?;
        // apagada enquanto se desenhava: a imagem não pode ficar para trás
        let current = self.current(&job.id).inspect_err(|_| remove(&job.target))?;
        for old in self.store.pictures() {
            if owner(&old) == Some(&job.id) && !current.contains(&old) {
                remove(&old);
            }
        }
        Ok(true)
    }

    /// As imagens que a página tem hoje.
    fn current(&self, id: &str) -> Result<BTreeSet<PathBuf>> {
        let page = self.store.get(id)?;
        let options = page.options.iter().flat_map(|offer| {
            offer
                .items
                .iter()
                .map(|item| self.option_path(id, &offer.token, &item.key))
                .collect::<Vec<_>>()
        });
        Ok(options.chain([self.path(id, page.live)]).collect())
    }

    /// Imagem de página que não existe mais.
    fn forget_old(&self) {
        let known: BTreeSet<String> = self
            .store
            .list()
            .into_iter()
            .chain(self.store.trashed())
            .map(|page| page.id)
            .collect();
        for path in self.store.pictures() {
            if !being_drawn(&path) && !owner(&path).is_some_and(|id| known.contains(id)) {
                remove(&path);
            }
        }
    }
}

/// Rascunho recente: outra janela pode estar desenhando, e ainda vai dar o nome certo a ele.
fn being_drawn(path: &Path) -> bool {
    let draft = path
        .file_name()
        .is_some_and(|name| name.to_string_lossy().starts_with('.'));
    let age = || fs::metadata(path).ok()?.modified().ok()?.elapsed().ok();
    draft && age().is_none_or(|age| age < ABANDONED)
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::error::Error;
    use crate::publishing::Details;

    fn shop() -> (tempfile::TempDir, Store, Page) {
        let folder = tempfile::tempdir().unwrap();
        let (store, source) = (
            Store::at(&folder.path().join("acervo")).unwrap(),
            folder.path().join("p.html"),
        );
        fs::write(&source, "<title>Capa</title>").unwrap();
        let page = store
            .publisher
            .publish(&source, "", &Details::default())
            .unwrap()
            .0;
        let details = Details {
            id: Some(page.id.clone()),
            base: Some(1),
            ..Details::default()
        };
        let page = store
            .publisher
            .offer(&[source.clone(), source], &[], &details)
            .unwrap()
            .0;
        (folder, store, page)
    }
    fn covers(store: &Store, works: bool) -> Covers {
        let draw = move |_: &Store, _: &str, _: &str, target: &Path, _: Look| {
            if works {
                Ok(fs::write(target, "imagem")?)
            } else {
                Err(Error::new("sem desenho"))
            }
        };
        Covers::new(store.clone(), Box::new(draw)).unwrap()
    }
    fn names(covers: &Covers) -> Vec<String> {
        covers
            .store
            .pictures()
            .iter()
            .map(|path| path.file_name().unwrap().to_string_lossy().into_owned())
            .collect()
    }

    #[test]
    fn miniatures_pass_ahead_of_covers() {
        let (_folder, store, page) = shop();
        let covers = covers(&store, true);
        let token = page.options.as_ref().unwrap().token.clone();
        assert!(!covers.ready(&page));
        assert_eq!(covers.option_ready(&page.id, &token, "a"), Some(false));
        assert_eq!(covers.option_ready(&page.id, &token, "b"), Some(false));
        assert_eq!(
            [covers.next().what, covers.next().what, covers.next().what],
            ["a", "b", "1"]
        );
    }

    #[test]
    fn options_get_a_picture_each_and_lose_it_when_one_is_chosen() {
        let (_folder, store, page) = shop();
        let covers = covers(&store, true);
        let token = page.options.as_ref().unwrap().token.clone();
        covers.make(&covers.option(&page.id, &token, "b"));
        covers.make(&covers.cover(&page)); // a capa da página não derruba as das opções
        assert_eq!(covers.option_ready(&page.id, &token, "b"), Some(true));
        let late = covers.option(&page.id, &token, "a");
        let page = store.publisher.choose(&page.id, "b").unwrap();
        covers.make(&late); // atrasada: a oferta já acabou
        covers.make(&covers.cover(&page));
        assert_eq!(names(&covers), [format!("{}-2.png", page.id)]);
        fs::remove_dir_all(store.root.join(&page.id)).unwrap();
        covers.forget_old();
        assert!(names(&covers).is_empty());
    }

    #[test]
    fn two_windows_drawing_the_same_page_do_not_share_the_draft() {
        let (_folder, store, page) = shop();
        let drafts = Arc::new(Mutex::new(BTreeSet::new()));
        for _ in 0..2 {
            let known = drafts.clone();
            let draw = move |_: &Store, _: &str, _: &str, target: &Path, _: Look| {
                known.lock().unwrap().insert(target.to_owned());
                Ok(fs::write(target, "png")?)
            };
            let covers = Covers::new(store.clone(), Box::new(draw)).unwrap();
            covers.make(&covers.cover(&page));
        }
        assert_eq!(drafts.lock().unwrap().len(), 2);
    }

    #[test]
    fn cleaning_spares_what_another_window_is_still_drawing() {
        let (_folder, store, page) = shop();
        let cleaner = covers(&store, true);
        let draw = move |_: &Store, _: &str, _: &str, target: &Path, _: Look| {
            fs::write(target, "png")?;
            cleaner.forget_old(); // a outra janela acabou de abrir
            Ok(())
        };
        let covers = Covers::new(store.clone(), Box::new(draw)).unwrap();
        covers.make(&covers.cover(&page));
        assert!(covers.ready(&page));
    }

    #[test]
    fn draft_left_by_a_program_that_died_is_cleaned() {
        let (_folder, store, page) = shop();
        let covers = covers(&store, true);
        let draft = covers.folder.join(format!(".abc-{}-1.png", page.id));
        let file = fs::File::create(&draft).unwrap();
        file.set_modified(std::time::SystemTime::now() - ABANDONED * 2)
            .unwrap();
        covers.forget_old();
        assert!(!draft.exists());
    }

    #[test]
    fn page_erased_while_it_was_drawn_leaves_no_picture() {
        let (_folder, store, page) = shop();
        let draw = |store: &Store, id: &str, _: &str, target: &Path, _: Look| {
            fs::write(target, "png")?;
            store.delete(id)?;
            store.erase(id)
        };
        let covers = Covers::new(store, Box::new(draw)).unwrap();
        covers.make(&covers.cover(&page));
        assert!(names(&covers).is_empty());
    }

    #[test]
    fn page_that_comes_back_from_the_trash_still_gets_its_cover() {
        let (_folder, store, page) = shop();
        let covers = covers(&store, true);
        covers.ready(&page);
        store.delete(&page.id).unwrap();
        covers.make(&covers.next()); // a vez dela chegou enquanto estava na lixeira
        store.recover(&page.id).unwrap();
        covers.ready(&page);
        assert_eq!(covers.line.lock().unwrap().waiting.len(), 1);
    }

    #[test]
    fn picture_that_failed_is_reported_as_never_coming() {
        let (_folder, store, page) = shop();
        let covers = covers(&store, false);
        let token = page.options.as_ref().unwrap().token.clone();
        assert_eq!(covers.option_ready(&page.id, &token, "a"), Some(false));
        covers.make(&covers.option(&page.id, &token, "a"));
        assert_eq!(covers.option_ready(&page.id, &token, "a"), None);
    }
}
