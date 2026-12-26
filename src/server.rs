//! O endereço local que a janela abre: a interface, as páginas publicadas e as ações.

use crate::covers::Covers;
use crate::desktop::{open_with_system, save_download};
use crate::disk::size;
use crate::error::{Error, Result};
use crate::pages::unquote;
use crate::screens::{SIZE, Session, small};
use crate::store::Store;
use crate::{assets, texts, tr};
use serde_json::{Value, json};
use std::borrow::Cow;
use std::collections::{BTreeMap, BTreeSet};
use std::io::{Read, Write};
use std::net::{Shutdown, TcpListener, TcpStream};
use std::path::{Path, PathBuf};
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::{Arc, Mutex};
use std::thread::{sleep, spawn};
use std::time::{Duration, Instant};

const MAX_BODY: usize = 500_000;
const MAX_DOWNLOAD: usize = 64 * 1024 * 1024; // o mesmo que uma página pode ter
const IDLE: Duration = Duration::from_secs(120); // conexão parada não prende um lugar para sempre
const MAX_HEAD: usize = 64 * 1024;
const BRIDGE: &str = "~ponte"; // os módulos que ligam a página à janela, em web/ponte
pub const CLEAN: &str = "~limpa"; // a página com a fonte e sem a ponte, para virar PDF ou imagem
pub const PORTRAIT: &str = "~retrato"; // a página como a pessoa a deixou, para o mesmo fim
const FONT_NAME: &str = "~slate.woff2"; // endereço da fonte dentro da pasta da página, que é só o que ela pode carregar
const FONT_STYLE: &str = concat!(
    "\n<style>@font-face{font-family:\"DM Sans\";src:url(\"~slate.woff2\") format(\"woff2\");",
    "font-weight:100 1000;font-display:block}</style>"
);
const BRIDGE_SCRIPT: &str = "<script>import('./~ponte/main.js')</script>";
const MOST_COVERS: usize = 40; // as que cabem na lista sem rolar muito; as outras esperam a vez
const SHELL_POLICY: &str = "default-src 'self' 'unsafe-inline'; img-src 'self' data:; base-uri 'none'; frame-ancestors 'none'";

/// A página roda isolada: sem internet, sem API do Slate, sem ver outras páginas.
fn page_policy(origin: &str, address: &str) -> String {
    format!(
        "sandbox allow-scripts allow-forms allow-modals allow-downloads allow-popups \
         allow-popups-to-escape-sandbox; \
         default-src {origin}{address} 'unsafe-inline' 'unsafe-eval' data: blob:; \
         form-action 'none'; base-uri 'none'; frame-ancestors {origin}"
    )
}

/// A janela, para quem está do lado do servidor. Só quem sabe a chave fala com ela.
pub struct WindowLink {
    pub key: String,
    /// O que a interface precisa saber ao nascer. Ela pode nascer de novo com a janela aberta.
    pub about: Box<dyn Fn() -> Value + Send + Sync>,
    pub send: Box<dyn Fn(Value) -> Result<Value> + Send + Sync>,
}

struct Asked {
    method: String,
    parts: Vec<String>,
    query: String,
    /// O outro lado não vai mandar mais nada por esta conexão.
    last: bool,
    headers: Vec<(String, String)>,
    body: Vec<u8>,
}

impl Asked {
    /// O que dá para recusar antes de receber o corpo: um estranho não pode encher a memória.
    fn refusal(&self, port: u16) -> Option<Reply> {
        // Sem isto, um site qualquer poderia apontar o próprio domínio para 127.0.0.1.
        let known = [format!("127.0.0.1:{port}"), format!("localhost:{port}")];
        if !known.iter().any(|host| host == self.header("Host")) {
            return Some(Reply::refused(403, tr!("bad_host")));
        }
        // Cabeçalho próprio exige preflight, que outra origem não consegue passar.
        (self.method == "POST" && self.header("X-Slate") != "1")
            .then(|| Reply::refused(403, tr!("bad_origin")))
    }

    fn header(&self, name: &str) -> &str {
        self.headers
            .iter()
            .find(|(key, _)| key.eq_ignore_ascii_case(name))
            .map_or("", |(_, value)| value)
    }
}

struct Reply {
    status: u16,
    kind: String,
    body: Vec<u8>,
    headers: Vec<(&'static str, String)>,
}

impl Reply {
    fn new(body: impl Into<Vec<u8>>, kind: impl Into<String>) -> Self {
        Self {
            status: 200,
            kind: kind.into(),
            body: body.into(),
            headers: vec![],
        }
    }
    fn json(status: u16, data: &Value) -> Self {
        Self {
            status,
            ..Self::new(data.to_string(), "application/json")
        }
    }
    fn refused(status: u16, text: String) -> Self {
        Self::json(status, &json!({ "erro": text }))
    }
    fn with(mut self, name: &'static str, value: impl Into<String>) -> Self {
        self.headers.push((name, value.into()));
        self
    }
}

fn content_type(name: &str) -> String {
    let kind = mime_guess::from_path(name)
        .first_raw()
        .unwrap_or("application/octet-stream");
    let text = kind.starts_with("text/") || ["application/json", "image/svg+xml"].contains(&kind);
    if text {
        format!("{kind}; charset=utf-8")
    } else {
        kind.to_owned()
    }
}

/// Um arquivo de `web/`. O dicionário não está lá: nasce aqui, no idioma escolhido.
fn interface_file(name: &str) -> Option<Cow<'static, [u8]>> {
    if name != "ponte/idioma.js" {
        return assets::web(name);
    }
    let (language, table) = (json!(texts::language()), json!(texts::interface()));
    Some(Cow::Owned(
        format!("export const language = {language};\nexport default {table};\n").into_bytes(),
    ))
}

/// Troca cada {{texto}} do HTML pelo do idioma escolhido.
fn translate(html: &str) -> String {
    let mut parts = html.split("{{");
    let mut out = parts.next().unwrap_or_default().to_owned();
    for part in parts {
        let (key, rest) = part.split_once("}}").unwrap_or((part, ""));
        let known = if key == "lang" {
            Some(texts::language())
        } else {
            texts::interface().get(key).and_then(Value::as_str)
        };
        out.push_str(known.unwrap_or(key));
        out.push_str(rest);
    }
    out
}

#[derive(Default)]
pub struct Extras {
    /// Quem faz as capas da lista, se houver.
    pub covers: Option<Arc<Covers>>,
    pub window: Option<WindowLink>,
    /// O HTML que responde por `PORTRAIT`.
    pub portrait: Option<PathBuf>,
}

struct Inside {
    store: Store,
    port: u16,
    extras: Extras,
    exported: Mutex<BTreeSet<String>>,
    /// As escolhas de telas em andamento.
    sessions: Mutex<BTreeMap<String, Session>>,
    stopping: AtomicBool,
}

pub struct Server {
    pub url: String,
    pub port: u16,
    listener: TcpListener,
    inside: Arc<Inside>,
}

impl Server {
    pub fn new(store: Store, port: u16, extras: Extras) -> Result<Self> {
        let listener = TcpListener::bind(("127.0.0.1", port))?;
        let port = listener.local_addr()?.port();
        let inside = Inside {
            store,
            port,
            extras,
            exported: Mutex::default(),
            sessions: Mutex::default(),
            stopping: AtomicBool::new(false),
        };
        Ok(Self {
            url: format!("http://127.0.0.1:{port}/"),
            port,
            listener,
            inside: Arc::new(inside),
        })
    }

    pub fn run(&self) {
        for stream in self.listener.incoming() {
            let Ok(stream) = stream else {
                sleep(Duration::from_millis(50)); // sem lugar para mais uma conexão: espera alguma sair
                continue;
            };
            if self.inside.stopping.load(Ordering::Relaxed) {
                return;
            }
            let inside = self.inside.clone();
            spawn(move || inside.talk(stream));
        }
    }

    pub fn start(self) -> Running {
        let running = Running {
            url: self.url.clone(),
            port: self.port,
            inside: self.inside.clone(),
        };
        spawn(move || self.run());
        running
    }
}

pub struct Running {
    pub url: String,
    pub port: u16,
    inside: Arc<Inside>,
}

impl Drop for Running {
    fn drop(&mut self) {
        self.inside.stopping.store(true, Ordering::Relaxed);
        let _ = TcpStream::connect(("127.0.0.1", self.port)); // acorda quem espera por visita
    }
}

fn read_request(
    stream: &mut TcpStream,
    rest: &mut Vec<u8>,
    port: u16,
) -> std::result::Result<Option<Asked>, Reply> {
    let mut chunk = [0u8; 16 * 1024];
    let (mut asked, start) = loop {
        let mut slots = [httparse::EMPTY_HEADER; 64];
        let mut head = httparse::Request::new(&mut slots);
        match head.parse(rest) {
            Ok(httparse::Status::Complete(start)) => {
                let (path, query) = head
                    .path
                    .unwrap_or("/")
                    .split_once('?')
                    .unwrap_or((head.path.unwrap_or("/"), ""));
                let text = |raw: &[u8]| String::from_utf8_lossy(raw).trim().to_owned();
                break (
                    Asked {
                        method: head.method.unwrap_or_default().to_owned(),
                        parts: unquote(path)
                            .trim_matches('/')
                            .split('/')
                            .map(str::to_owned)
                            .collect(),
                        query: query.to_owned(),
                        last: head.version == Some(0),
                        headers: head
                            .headers
                            .iter()
                            .map(|one| (one.name.to_owned(), text(one.value)))
                            .collect(),
                        body: vec![],
                    },
                    start,
                );
            }
            Ok(httparse::Status::Partial) if rest.len() < MAX_HEAD => {}
            _ => return Err(Reply::refused(400, tr!("bad_request"))),
        }
        match stream.read(&mut chunk) {
            Ok(0) | Err(_) => return Ok(None),
            Ok(size) => rest.extend_from_slice(&chunk[..size]),
        }
    };
    asked.last |= asked.header("Connection").eq_ignore_ascii_case("close");
    if let Some(reply) = asked.refusal(port) {
        return Err(reply);
    }
    let length = Some(asked.header("Content-Length"))
        .filter(|text| !text.is_empty())
        .unwrap_or("0");
    if !asked.header("Transfer-Encoding").is_empty()
        || !length.bytes().all(|byte| byte.is_ascii_digit())
    {
        return Err(Reply::refused(400, tr!("bad_length")));
    }
    let large = |parts: &[String]| {
        parts == ["api", "baixar"] || parts.last().is_some_and(|last| last == "retrato")
    };
    let limit = if large(&asked.parts) {
        MAX_DOWNLOAD
    } else {
        MAX_BODY
    };
    let length = length.parse().ok().filter(|size| *size <= limit);
    let length: usize = length.ok_or_else(|| Reply::refused(413, tr!("body_too_big")))?;
    if length > 0 && asked.header("Expect").eq_ignore_ascii_case("100-continue") {
        let _ = stream.write_all(b"HTTP/1.1 100 Continue\r\n\r\n");
    }
    while rest.len() < start + length {
        match stream.read(&mut chunk) {
            Ok(0) | Err(_) => return Ok(None),
            Ok(size) => rest.extend_from_slice(&chunk[..size]),
        }
    }
    asked.body = rest[start..start + length].to_vec();
    rest.drain(..start + length);
    Ok(Some(asked))
}

/// `bare`: resposta a HEAD, que diz o tamanho e não leva o corpo.
fn send(stream: &mut TcpStream, reply: &Reply, bare: bool) -> std::io::Result<()> {
    let mut head = format!(
        "HTTP/1.1 {} Slate\r\nContent-Type: {}\r\nContent-Length: {}\r\nCache-Control: no-store\r\n\
         X-Content-Type-Options: nosniff\r\nReferrer-Policy: no-referrer\r\n",
        reply.status,
        reply.kind,
        reply.body.len()
    );
    for (name, value) in &reply.headers {
        head.push_str(&format!("{name}: {value}\r\n"));
    }
    head.push_str("\r\n");
    let mut whole = head.into_bytes();
    if !bare {
        whole.extend_from_slice(&reply.body);
    }
    stream.write_all(&whole)
}

/// O tamanho da tela da pessoa, dentro do que dá para desenhar.
fn size_of(data: &Value) -> Option<(u32, u32)> {
    let side = |name: &str| {
        let size = u32::try_from(data[name].as_u64()?).ok()?;
        (100..=8000).contains(&size).then_some(size)
    };
    Some((side("largura")?, side("altura")?))
}

fn file_inside(folder: &Path, names: &[String]) -> Result<PathBuf> {
    let lost = || Error::missing(tr!("no_file", name = names.join("/")));
    let folder = folder.canonicalize().map_err(|_| lost())?;
    let path = names
        .iter()
        .fold(folder.clone(), |path, name| path.join(name))
        .canonicalize()
        .map_err(|_| lost())?;
    if path.starts_with(&folder) && path.is_file() {
        Ok(path)
    } else {
        Err(lost())
    }
}

impl Inside {
    fn talk(&self, mut stream: TcpStream) {
        let _ = stream.set_read_timeout(Some(IDLE));
        let _ = stream.set_nodelay(true); // sem isto cada resposta espera ~40 ms pelo ACK atrasado
        let mut rest = vec![];
        loop {
            let asked = match read_request(&mut stream, &mut rest, self.port) {
                Ok(Some(asked)) => asked,
                Ok(None) => return,
                Err(reply) => {
                    let _ = send(&mut stream, &reply.with("Connection", "close"), false);
                    let _ = stream.shutdown(Shutdown::Write);
                    let _ = stream.set_read_timeout(Some(Duration::from_millis(200)));
                    let _ = std::io::copy(
                        &mut (&stream).take(4 * MAX_BODY as u64),
                        &mut std::io::sink(),
                    );
                    return;
                }
            };
            let parts: Vec<&str> = asked.parts.iter().map(String::as_str).collect();
            if asked.method == "GET" && parts == ["api", "eventos"] {
                let _ = self.events(&mut stream);
                return;
            }
            let answer = match asked.method.as_str() {
                "GET" | "HEAD" => self.get(&asked, &parts),
                "POST" => self.post(&asked, &parts),
                _ => Ok(Reply::refused(405, tr!("nothing_here"))),
            };
            let reply = answer.unwrap_or_else(|error| {
                let text = if error.status() == 500 {
                    tr!("computer", reason = error)
                } else {
                    error.to_string()
                };
                Reply::refused(error.status(), text)
            });
            if send(&mut stream, &reply, asked.method == "HEAD").is_err() || asked.last {
                return;
            }
        }
    }

    fn get(&self, asked: &Asked, parts: &[&str]) -> Result<Reply> {
        let lost = || Error::missing(tr!("nothing_here"));
        let picture = |path: PathBuf| -> Result<Reply> {
            let (folder, name) = (
                path.parent().unwrap_or(&path),
                path.file_name().unwrap_or_default(),
            );
            let path = file_inside(folder, &[name.to_string_lossy().into_owned()])?;
            Ok(Reply::new(std::fs::read(path)?, "image/png"))
        };
        match parts {
            [""] => Ok(self.shell(asked)),
            ["web", names @ ..] => {
                let name = names.join("/");
                Ok(Reply::new(
                    interface_file(&name).ok_or_else(lost)?,
                    content_type(&name),
                ))
            }
            ["fonte.woff2"] => Ok(Reply::new(assets::FONT, "font/woff2")),
            ["a", id, version, ..] => self.page(asked, id, version),
            ["capa", id, number] => {
                let covers = self.extras.covers.as_ref().ok_or_else(lost)?;
                let kept = self.store.folder(id);
                kept.or_else(|_| self.store.trashed_folder(id))?;
                picture(covers.path(id, number.parse().map_err(|_| lost())?))
            }
            ["capa", id, token, key] => {
                let covers = self.extras.covers.as_ref().ok_or_else(lost)?;
                self.store.folder(id)?;
                picture(covers.option_path(id, token, key))
            }
            ["api", "paginas"] => Ok(Reply::json(200, &json!(self.overview()))),
            ["api", "paginas", id, "memoria"] => {
                Ok(Reply::json(200, &self.store.notes.memory(id)?))
            }
            ["api", "telas", place] => Ok(Reply::json(200, &self.session(place)?.state())),
            ["telas", place, name] => picture(small(&self.session(place)?.picture(name)?)),
            ["api", "lixeira"] => Ok(Reply::json(200, &json!(self.trash()))),
            _ => Err(lost()),
        }
    }

    /// Só a janela, que sabe a chave, recebe os controles dela. Um navegador comum abre a interface sem eles.
    fn shell(&self, asked: &Asked) -> Reply {
        let raw = assets::web("index.html").unwrap_or_default();
        let mut html = translate(&String::from_utf8_lossy(&raw));
        let mut about = json!({});
        let link = self.extras.window.as_ref();
        if let Some(link) = link.filter(|link| asked.query == format!("janela={}", link.key)) {
            about["janela"] = (link.about)();
            about["chave"] = json!(link.key);
        }
        let about = about
            .to_string()
            .replace('&', "&amp;")
            .replace('\'', "&#39;")
            .replace('<', "&lt;");
        html = html.replacen("<html", &format!("<html data-slate='{about}'"), 1);
        Reply::new(html, "text/html; charset=utf-8").with("Content-Security-Policy", SHELL_POLICY)
    }

    fn session(&self, place: &str) -> Result<Session> {
        let sessions = self.sessions.lock().expect("telas");
        let found = sessions.get(place).cloned();
        found.ok_or_else(|| Error::missing(tr!("nothing_here")))
    }

    fn trash(&self) -> Vec<Value> {
        let covers = self.extras.covers.as_ref();
        let look = |page: crate::shelf::Page| {
            let mut whole = json!(page);
            let folder = self.store.trashed_folder(&page.id);
            whole["tamanho"] = json!(folder.map_or(0, |folder| size(&folder)));
            whole["capa"] =
                json!(covers.is_some_and(|covers| covers.path(&page.id, page.live).is_file()));
            whole
        };
        self.store.trashed().into_iter().map(look).collect()
    }

    fn overview(&self) -> Vec<Value> {
        let mut pages = self.store.overview();
        let covers = self.extras.covers.as_ref();
        for (place, whole) in pages.iter_mut().enumerate() {
            let Ok(page) = serde_json::from_value::<crate::shelf::Page>(whole.clone()) else {
                continue;
            };
            whole["capa"] =
                json!(place < MOST_COVERS && covers.is_some_and(|covers| covers.ready(&page)));
            for (place, item) in page
                .options
                .iter()
                .flat_map(|offer| offer.items.iter().enumerate())
            {
                let token = page.options.as_ref().map_or("", |offer| &offer.token);
                let ready =
                    covers.and_then(|covers| covers.option_ready(&page.id, token, &item.key));
                whole["options"]["items"][place]["capa"] = json!(ready);
            }
        }
        pages
    }

    fn page(&self, asked: &Asked, id: &str, version: &str) -> Result<Reply> {
        let names = &asked.parts[3..];
        let folder = match version.parse() {
            Ok(number) => self.store.version_dir(id, Some(number))?,
            Err(_) => self.store.option_dir(id, version)?,
        };
        let name = names.join("/");
        let portrait = self.extras.portrait.as_ref().filter(|_| name == PORTRAIT);
        let (mut body, kind) = if let Some(path) = portrait {
            (std::fs::read(path)?, content_type("index.html"))
        } else if name == FONT_NAME {
            (assets::FONT.to_vec(), "font/woff2".to_owned())
        } else if names.first().is_some_and(|first| first == BRIDGE) {
            let inner = format!("ponte/{}", names[1..].join("/"));
            let found = interface_file(&inner)
                .ok_or_else(|| Error::missing(tr!("no_file", name = name)))?;
            (found.into_owned(), content_type(&inner))
        } else {
            let index = ["index.html".to_owned()];
            let path = file_inside(
                &folder,
                if name.is_empty() || name == CLEAN {
                    &index
                } else {
                    names
                },
            )?;
            (std::fs::read(&path)?, content_type(&path.to_string_lossy()))
        };
        if name.is_empty() || name == CLEAN {
            body.extend_from_slice(FONT_STYLE.as_bytes());
        }
        if name.is_empty() {
            // Na janela a página ganha a ponte (rolagem, campos, apontar); o arquivo publicado não muda.
            body.extend_from_slice(BRIDGE_SCRIPT.as_bytes());
        }
        let policy = page_policy(
            &format!("http://{}", asked.header("Host")),
            &format!("/a/{id}/{version}/"),
        );
        // O sandbox dá origem "null" à página; sem isto fontes e módulos dela não carregam.
        Ok(Reply::new(body, kind)
            .with("Content-Security-Policy", policy)
            .with("Access-Control-Allow-Origin", "null"))
    }

    fn events(&self, stream: &mut TcpStream) -> std::io::Result<()> {
        stream.write_all(
            b"HTTP/1.1 200 Slate\r\nContent-Type: text/event-stream\r\nCache-Control: no-store\r\n\
              Connection: close\r\n\r\nretry: 1000\n\ndata: pronto\n\n",
        )?;
        let program = assets::stamp();
        let mut seen = (self.store.disk.signature(), self.store.presence.listeners());
        let (mut beat, mut checked, mut told) = (Instant::now(), Instant::now(), false);
        while !self.stopping.load(Ordering::Relaxed) {
            sleep(Duration::from_millis(200));
            let mut listeners = seen.1.clone();
            if checked.elapsed() > Duration::from_secs(2) {
                checked = Instant::now();
                listeners = self.store.presence.listeners(); // quem esperava pode ter morrido sem avisar
                let now = assets::stamp();
                if !told && now.is_some() && now != program {
                    told = true;
                    stream.write_all(b"event: programa\ndata: novo\n\n")?;
                }
            }
            let now = (self.store.disk.signature(), listeners);
            if now != seen {
                seen = (now.0, self.store.presence.listeners());
                beat = Instant::now();
                stream.write_all(b"data: mudou\n\n")?;
            } else if beat.elapsed() > Duration::from_secs(10) {
                beat = Instant::now();
                stream.write_all(b": vivo\n\n")?;
            }
        }
        Ok(())
    }

    fn post(&self, asked: &Asked, parts: &[&str]) -> Result<Reply> {
        if parts == ["api", "baixar"] {
            return self.keep_download(asked);
        }
        let malformed = || Error::new(tr!("malformed"));
        let raw = if asked.body.is_empty() {
            b"{}"
        } else {
            &asked.body[..]
        };
        let data: Value = serde_json::from_slice(raw).map_err(|_| malformed())?;
        match parts {
            ["api", "paginas", id, action] => Ok(Reply::json(200, &self.act(action, id, &data)?)),
            ["api", "idioma"] => {
                let name = data["idioma"].as_str().ok_or_else(malformed)?;
                if !texts::choose(name) {
                    return Err(Error::new(tr!("unknown_language")));
                }
                self.store.keep_language(name)?;
                Ok(Reply::json(200, &json!({ "ok": true })))
            }
            ["api", "janela"] => {
                let link = self
                    .extras
                    .window
                    .as_ref()
                    .filter(|link| link.key == asked.header("X-Janela"));
                let link = link.ok_or_else(|| Error::missing(tr!("nothing_here")))?;
                Ok(Reply::json(200, &(link.send)(data)?))
            }
            _ => Err(Error::missing(tr!("nothing_here"))),
        }
    }

    /// Um arquivo que a página criou. Quem abre depois é a pasta: o arquivo em si a pessoa ainda não viu.
    fn keep_download(&self, asked: &Asked) -> Result<Reply> {
        let name = unquote(asked.query.strip_prefix("nome=").unwrap_or_default());
        let path = save_download(&name, &asked.body)?;
        let folder = path
            .parent()
            .unwrap_or(&path)
            .to_string_lossy()
            .into_owned();
        self.exported.lock().expect("salvos").insert(folder.clone());
        Ok(Reply::json(
            200,
            &json!({ "arquivo": path.to_string_lossy(), "pasta": folder }),
        ))
    }

    /// O que a janela pode mandar fazer numa página.
    fn act(&self, action: &str, id: &str, data: &Value) -> Result<Value> {
        let store = &self.store;
        let malformed = || Error::new(tr!("malformed"));
        let number = |name: &str| {
            data[name]
                .as_u64()
                .and_then(|n| u32::try_from(n).ok())
                .ok_or_else(malformed)
        };
        let text = |name: &str| data[name].as_str().ok_or_else(malformed);
        let requests = || Ok(json!({ "pedidos": store.requests.list(id)? }));
        let done = json!({ "ok": true });
        match action {
            "restaurar" => Ok(json!(store.publisher.restore(id, number("versao")?)?)),
            "escolher" => Ok(json!(store.publisher.choose(id, text("opcao")?)?)),
            "texto" => Ok(json!(store.publisher.edit_text(
                id,
                number("numero")?,
                text("antes")?,
                text("depois")?
            )?)),
            "responder" => {
                let choice = data["escolha"].as_u64().map(|place| place as usize);
                if choice.is_none() && !data["escolha"].is_null() {
                    return Err(malformed());
                }
                store.questions.answer(
                    id,
                    text("token")?,
                    choice,
                    data["texto"].as_str().unwrap_or_default(),
                )?;
                Ok(json!({ "ouvindo": store.presence.listening(id) }))
            }
            "pedir" => {
                let target = data["para"]
                    .as_str()
                    .filter(|target| !target.is_empty())
                    .unwrap_or(id);
                if target == id {
                    store
                        .requests
                        .ask(id, number("numero")?, &data["pedidos"])?;
                } else {
                    store
                        .requests
                        .hand(id, number("numero")?, &data["pedidos"], target)?;
                }
                Ok(
                    json!({ "pedidos": store.requests.list(id)?, "ouvindo": store.presence.listening(target) }),
                )
            }
            "descartar" => {
                store.requests.dismiss(id, number("numero")?)?;
                requests()
            }
            "reescrever" => {
                store
                    .requests
                    .reword(id, number("numero")?, text("pedido")?)?;
                requests()
            }
            "devolver" => store.requests.reclaim(id, number("numero")?).map(|()| done),
            "memoria" => store.notes.remember(id, data).map(|()| done),
            "rascunhos" => store.notes.keep_drafts(id, data).map(|()| done),
            "apagar" => store.delete(id).map(|()| done),
            "recuperar" => store.recover(id).map(|()| done),
            "eliminar" => store.erase(id).map(|()| done),
            "pasta" => {
                open_with_system(&store.version_dir(id, None)?.to_string_lossy());
                Ok(done)
            }
            // começa a volta pelas telas; `api/telas` diz como ela vai
            "telas" => {
                let (place, session) = Session::new(store, id, number("numero")?)?;
                let size = size_of(data).unwrap_or(SIZE);
                self.sessions
                    .lock()
                    .expect("telas")
                    .insert(place.clone(), session.clone());
                spawn(move || session.tour(size, false));
                Ok(json!({ "lugar": place }))
            }
            "retrato" => {
                let size = size_of(data).ok_or_else(malformed)?;
                let name = self
                    .session(text("lugar")?)?
                    .portrait(text("html")?, size)?;
                Ok(json!({ "arquivo": name }))
            }
            "guardar" => {
                let words = |name: &str| -> Vec<String> {
                    let items = data[name].as_array().into_iter().flatten();
                    items
                        .filter_map(|item| item.as_str().map(str::to_owned))
                        .collect()
                };
                let session = self.session(text("lugar")?)?;
                let path = session.save(&words("telas"), &words("nomes"), text("formato")?)?;
                let folder = path
                    .parent()
                    .unwrap_or(&path)
                    .to_string_lossy()
                    .into_owned();
                let path = path.to_string_lossy().into_owned();
                let mut exported = self.exported.lock().expect("salvos");
                exported.extend([path.clone(), folder.clone()]);
                Ok(json!({ "arquivo": path, "pasta": folder }))
            }
            "esquecer" => {
                let place = text("lugar")?;
                self.session(place)?.forget();
                self.sessions.lock().expect("telas").remove(place);
                Ok(done)
            }
            "mostrar" => {
                let path = text("arquivo")?;
                // só abre o que esta janela acabou de salvar
                if !self.exported.lock().expect("salvos").contains(path) {
                    return Err(Error::missing(tr!("unknown_file")));
                }
                open_with_system(path);
                Ok(done)
            }
            _ => Err(Error::missing(tr!("unknown_action"))),
        }
    }
}
