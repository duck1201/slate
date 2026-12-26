//! Pedidos: o que a pessoa apontou na janela, na ordem em que enviou.
//!
//! Estados: novo, entregue (uma sessão leu), feito (uma versão resolveu) e descartado (ainda dá para desfazer).

use crate::disk::{Disk, remove};
use crate::error::{Error, Result};
use crate::pages::{cut, tame};
use crate::shelf::{OPTION_KEYS, Shelf, now};
use crate::tr;
use serde::{Deserialize, Serialize};
use serde_json::Value;
use std::fs;
use std::path::{Path, PathBuf};

pub const MAX_WISHES: usize = 50;
const MAX_TEXT: usize = 4000;
const MAX_ELEMENTS: usize = 20;
const MAX_PHOTOS: usize = 8;

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "lowercase")]
pub enum State {
    Novo,
    Entregue,
    Feito,
    Descartado,
}
const OPEN: [State; 2] = [State::Novo, State::Entregue];

/// O que foi apontado. Vem da página, então entra cortado e como texto.
#[derive(Debug, Clone, Default, PartialEq, Serialize, Deserialize)]
#[serde(default)]
pub struct Element {
    pub seletor: String,
    pub trecho: String,
    pub html: String,
    pub especie: String,
    pub medida: String,
    pub estilo: String,
    pub tela: String,
    pub lugar: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct Origin {
    pub id: String,
    pub title: String,
    pub versao: u32,
}

#[derive(Debug, Clone, Default, PartialEq, Serialize, Deserialize)]
#[serde(default)]
pub struct Wish {
    /// Aviso à sessão que não é pedido: "escolha" ou "resposta".
    #[serde(skip_serializing_if = "Option::is_none")]
    pub tipo: Option<String>,
    /// A única parte que é a voz da pessoa.
    pub pedido: String,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub pergunta: Option<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub css: Option<String>,
    pub contexto: String,
    pub fotos: usize,
    /// Pedidos antigos só diziam se havia foto.
    #[serde(skip_serializing)]
    pub foto: bool,
    pub rabisco: bool,
    pub opcao: String,
    #[serde(flatten)]
    pub element: Element,
    pub mais: Vec<Element>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub origem: Option<Origin>,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct Request {
    pub n: u32,
    pub versao: u32,
    pub estado: State,
    #[serde(default)]
    pub criado: String,
    #[serde(flatten)]
    pub wish: Wish,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub feito_em: Option<u32>,
}

/// Um pedido conferido e os nomes das fotos que a janela tirou para ele.
struct Clean(Wish, Vec<String>);

fn field(item: &Value, name: &str) -> String {
    match &item[name] {
        Value::String(text) => text.trim().to_owned(),
        Value::Number(number) => number.to_string(),
        _ => String::new(),
    }
}

fn clean_element(item: &Value) -> Element {
    let short = |name, size| cut(&tame(&field(item, name)), size);
    Element {
        seletor: short("seletor", 600),
        trecho: short("trecho", 300),
        html: short("html", 1500),
        especie: short("especie", 20),
        medida: short("medida", 60),
        estilo: short("estilo", 500),
        tela: short("tela", 120),
        lugar: short("lugar", 900),
    }
}

fn clean_wish(wish: &Value, silent: bool) -> Result<Clean> {
    let text = cut(&field(wish, "pedido"), MAX_TEXT);
    if !wish.is_object() || (text.is_empty() && !silent) {
        return Err(Error::new(tr!("empty_wish")));
    }
    // um pedido pode apontar vários elementos; sem nenhum, vale para a página toda
    let alone = [wish.clone()];
    let pointed = wish["elementos"]
        .as_array()
        .map_or(&alone[..], Vec::as_slice);
    let pointed = pointed
        .iter()
        .take(MAX_ELEMENTS)
        .filter(|item| item.is_object())
        .map(clean_element);
    let mut elements = pointed.filter(|item| !item.seletor.is_empty());
    let more = wish["fotos"].as_array().into_iter().flatten(); // uma por tela em que algo foi marcado
    let photos = std::iter::once(&wish["foto"])
        .chain(more)
        .filter_map(Value::as_str)
        .filter(|name| !name.is_empty());
    let option = field(wish, "opcao");
    let clean = Wish {
        pedido: text,
        contexto: cut(&tame(&field(wish, "contexto")), 300),
        rabisco: wish["rabisco"] == true,
        opcao: if OPTION_KEYS.contains(&option.as_str()) {
            option
        } else {
            String::new()
        },
        element: elements.next().unwrap_or_default(),
        mais: elements.collect(),
        ..Wish::default()
    };
    Ok(Clean(
        clean,
        photos.take(MAX_PHOTOS).map(str::to_owned).collect(),
    ))
}

fn clean_all(wishes: &Value, silent: bool) -> Result<Vec<Clean>> {
    let wishes = wishes
        .as_array()
        .filter(|list| (1..=MAX_WISHES).contains(&list.len()));
    let wishes = wishes.ok_or_else(|| Error::new(tr!("how_many_wishes", limit = MAX_WISHES)))?;
    wishes.iter().map(|wish| clean_wish(wish, silent)).collect()
}

#[derive(Clone)]
pub struct RequestBox {
    shelf: Shelf,
}

impl RequestBox {
    pub fn new(shelf: Shelf) -> Self {
        Self { shelf }
    }

    fn all(&self, id: &str) -> Result<Vec<Request>> {
        let path = self.shelf.folder(id)?.join("pedidos.json");
        let mut items: Vec<Request> = Disk::read_json(&path)?.unwrap_or_default();
        for item in items.iter_mut().filter(|item| item.wish.foto) {
            item.wish.fotos = item.wish.fotos.max(1);
        }
        Ok(items)
    }

    fn write(&self, id: &str, items: &[Request]) -> Result<()> {
        self.shelf
            .disk
            .write_json(&self.shelf.folder(id)?.join("pedidos.json"), &items)
    }

    pub fn list(&self, id: &str) -> Result<Vec<Request>> {
        Ok(self
            .all(id)?
            .into_iter()
            .filter(|item| item.estado != State::Descartado)
            .collect())
    }

    fn append(&self, id: &str, version: u32, wishes: Vec<Clean>) -> Result<()> {
        let mut items = self.all(id)?;
        for Clean(mut wish, photos) in wishes {
            let n = items.iter().map(|item| item.n).max().unwrap_or(0) + 1;
            wish.fotos = self.keep_photos(id, n, &photos)?;
            items.push(Request {
                n,
                versao: version,
                estado: State::Novo,
                criado: now(),
                wish,
                feito_em: None,
            });
        }
        self.write(id, &items)
    }

    pub fn ask(&self, id: &str, version: u32, wishes: &Value) -> Result<()> {
        self.shelf.version_dir(id, Some(version))?;
        let clean = clean_all(wishes, false)?;
        let _lock = self.shelf.disk.lock()?;
        self.append(id, version, clean)
    }

    /// Pedidos feitos sobre uma página para a sessão de outra: chegam lá com a origem, como material.
    pub fn hand(&self, source: &str, version: u32, wishes: &Value, target: &str) -> Result<()> {
        self.shelf.version_dir(source, Some(version))?;
        let (from, to) = (self.shelf.get(source)?, self.shelf.get(target)?);
        let mut clean = clean_all(wishes, true)?;
        for Clean(wish, _) in &mut clean {
            wish.origem = Some(Origin {
                id: from.id.clone(),
                title: from.title.clone(),
                versao: version,
            });
        }
        let _lock = self.shelf.disk.lock()?;
        self.append(target, to.live, clean)
    }

    /// Aviso à sessão que não é pedido: uma opção escolhida, uma resposta. Quem chama já segura a trava.
    pub fn tell(&self, id: &str, version: u32, notice: Wish) -> Result<()> {
        self.append(id, version, vec![Clean(notice, vec![])])
    }

    /// Entrega os pedidos abertos a quem vai atender e marca que foram entregues.
    pub fn take(&self, id: &str, only_new: bool) -> Result<Vec<Request>> {
        let wanted: &[State] = if only_new { &OPEN[..1] } else { &OPEN };
        let _lock = self.shelf.disk.lock()?;
        let mut items = self.all(id)?;
        let (mut taken, mut news) = (vec![], false);
        for item in items
            .iter_mut()
            .filter(|item| wanted.contains(&item.estado))
        {
            news |= item.estado == State::Novo;
            if item.wish.tipo.is_some() {
                item.estado = State::Feito; // é um aviso: ao ser lido, acabou
                item.feito_em = Some(item.versao);
            } else {
                item.estado = State::Entregue;
            }
            taken.push(item.clone());
        }
        if news {
            self.write(id, &items)?;
        }
        Ok(taken)
    }

    pub fn check(&self, id: &str, numbers: &[u32]) -> Result<()> {
        let known: Vec<u32> = self.list(id)?.iter().map(|item| item.n).collect();
        match numbers
            .iter()
            .filter(|number| !known.contains(number))
            .min()
        {
            Some(number) => Err(Error::missing(tr!("no_wish", number = number))),
            None => Ok(()),
        }
    }

    /// Marca como feitos. Quem chama já segura a trava.
    pub fn solve(&self, id: &str, version: u32, numbers: &[u32]) -> Result<()> {
        if numbers.is_empty() {
            return Ok(());
        }
        let mut items = self.all(id)?;
        // um descartado depois de prometido (as opções guardam a promessa) continua descartado
        let named =
            |item: &&mut Request| numbers.contains(&item.n) && item.estado != State::Descartado;
        for item in items.iter_mut().filter(named) {
            item.estado = State::Feito;
            item.feito_em = Some(version);
            self.drop_photos(id, item);
        }
        self.write(id, &items)
    }

    /// Feitos sem publicar nada agora: a sessão resolveu antes e esqueceu de dizer.
    pub fn finish(&self, id: &str, numbers: &[u32]) -> Result<()> {
        let _lock = self.shelf.disk.lock()?;
        self.check(id, numbers)?;
        self.solve(id, self.shelf.get(id)?.live, numbers)
    }

    fn change(
        &self,
        id: &str,
        number: u32,
        states: &[State],
        with: impl FnOnce(&mut Request),
    ) -> Result<()> {
        let mut items = self.all(id)?;
        let found = items
            .iter_mut()
            .find(|item| item.n == number && states.contains(&item.estado));
        with(
            found
                .ok_or_else(|| Error::missing(tr!("no_wish_for_that", number = number, id = id)))?,
        );
        self.write(id, &items)
    }

    /// Troca o texto enquanto ninguém leu. Depois disso a mudança não chegaria a quem atende.
    pub fn reword(&self, id: &str, number: u32, text: &str) -> Result<()> {
        let text = cut(text.trim(), MAX_TEXT);
        if text.is_empty() {
            return Err(Error::new(tr!("empty_wish")));
        }
        let _lock = self.shelf.disk.lock()?;
        let changed = self.change(id, number, &OPEN[..1], |item| item.wish.pedido = text);
        changed.map_err(|error| {
            if error.status() == 404 {
                Error::new(tr!("already_read"))
            } else {
                error
            }
        })
    }

    /// Fica guardado até o próximo descarte, para o "Desfazer" ter o que devolver.
    pub fn dismiss(&self, id: &str, number: u32) -> Result<()> {
        let _lock = self.shelf.disk.lock()?;
        let before = self.all(id)?;
        self.change(id, number, &OPEN, |item| item.estado = State::Descartado)?;
        let gone: Vec<&Request> = before
            .iter()
            .filter(|item| item.estado == State::Descartado)
            .collect();
        if gone.is_empty() {
            return Ok(());
        }
        gone.iter().for_each(|item| self.drop_photos(id, item));
        let items = self.all(id)?;
        // o de número mais alto fica: sem ele, o próximo pedido repetiria um número que a sessão pode ter lido
        let highest = items.iter().map(|item| item.n).max();
        let kept: Vec<Request> = items
            .into_iter()
            .filter(|item| Some(item.n) == highest || !gone.iter().any(|old| old.n == item.n))
            .collect();
        self.write(id, &kept)
    }

    pub fn reclaim(&self, id: &str, number: u32) -> Result<()> {
        let _lock = self.shelf.disk.lock()?;
        self.change(id, number, &[State::Descartado], |item| {
            item.estado = State::Novo
        })
    }

    pub fn photos(&self, id: &str, item: &Request) -> Vec<PathBuf> {
        (1..=item.wish.fotos)
            .map(|place| self.photo_path(id, item.n, place))
            .filter(|path| path.is_file())
            .collect()
    }

    pub fn photo_path(&self, id: &str, number: u32, place: usize) -> PathBuf {
        let name = if place == 1 {
            format!("{number}.png")
        } else {
            format!("{number}-{place}.png")
        };
        self.shelf.root.join(id).join("fotos").join(name)
    }

    fn drop_photos(&self, id: &str, item: &Request) {
        self.photos(id, item).iter().for_each(|path| remove(path));
    }

    /// Traz para a página as fotos que a janela deixou em .fotos. Só aceita o nome que ela mesma dá.
    fn keep_photos(&self, id: &str, number: u32, tokens: &[String]) -> Result<usize> {
        let mut kept = 0;
        for token in tokens.iter().filter(|token| photo_token(token)) {
            let source = self.shelf.root.join(".fotos").join(format!("{token}.png"));
            if source.is_file() {
                kept += 1;
                let target = self.photo_path(id, number, kept);
                fs::create_dir_all(target.parent().unwrap_or(Path::new(".")))?;
                fs::rename(source, target)?;
            }
        }
        Ok(kept)
    }
}

fn photo_token(token: &str) -> bool {
    token.len() == 16
        && token
            .bytes()
            .all(|byte| byte.is_ascii_digit() || (b'a'..=b'f').contains(&byte))
}
