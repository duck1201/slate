//! O que só o GTK e o WebKitGTK sabem, com as manhas dos dois.

use super::{Message, Messenger};
use crate::desktop::{clean_name, downloads_folder, free_name, open_with_system};
use crate::disk::{Disk, token};
use crate::error::{Error, Result};
use crate::export::{Look, Scene};
use crate::pages::escape_html;
use crate::screens::{LIST, SIZE, Screen, small};
use crate::server::{CLEAN, Extras, PORTRAIT, Server};
use crate::store::Store;
use crate::tr;
use cairo::{Context, Filter, Format, ImageSurface, Surface};
use gtk::gio::{
    BusType, Cancellable, DBusCallFlags, DBusConnection, DBusSignalFlags, bus_get_sync,
};
use gtk::glib::{self, Propagation, Variant};
use gtk::prelude::*;
use gtk::{gdk, gio};
use javascriptcore::ValueExt;
use serde_json::json;
use std::cell::{Cell, RefCell};
use std::collections::HashSet;
use std::hash::{DefaultHasher, Hash, Hasher};
use std::path::{Path, PathBuf};
use std::rc::Rc;
use std::thread::{JoinHandle, spawn};
use std::time::{Duration, Instant};
use tao::platform::unix::WindowExtUnix;
use tao::window::{Window, WindowBuilder};
use webkit2gtk::{
    DownloadExt, HardwareAccelerationPolicy, InputMethodContextExt, LoadEvent,
    NavigationPolicyDecision, NavigationPolicyDecisionExt, PolicyDecisionExt, PolicyDecisionType,
    PrintOperation, PrintOperationExt, SettingsExt, SnapshotOptions, SnapshotRegion, URIRequestExt,
    WebContext, WebContextExt, WebViewExt,
};
use wry::{WebView, WebViewBuilder, WebViewBuilderExtUnix, WebViewExtUnix};

/// A barra visível é a do HTML; o GTK mantém sombra e bordas de redimensionar.
pub const SYSTEM_BAR: bool = false;
pub const PHOTOGRAPHS: bool = true;
pub const TELLS_FULL: bool = true;

const CSS: &str = "
window, window > .titlebar { background: #0d0d0d; }
decoration, window > .titlebar { border-radius: 0; }
window > .titlebar { min-height: 0; padding: 0; margin: 0; border: 0; box-shadow: none; }
";

/// (com Ctrl?, tecla): atalho da interface. Passa por aqui para valer mesmo com o foco dentro da página.
const SHORTCUTS: [(bool, &str, &str); 8] = [
    (true, "k", "buscar"),
    (true, "b", "lista"),
    (true, "r", "recarregar"),
    (true, "e", "pedir"),
    (false, "F5", "recarregar"),
    (true, "Page_Down", "proxima"),
    (true, "Page_Up", "anterior"),
    (false, "F1", "ajuda"),
];

thread_local!(static FULL: Cell<bool> = const { Cell::new(false) });

pub fn escape_leaves_full(full: bool) {
    FULL.set(full);
}

pub fn prepare() {
    glib::set_prgname(Some("slate")); // é por este nome que o GNOME liga a janela ao ícone
    glib::set_application_name("Slate");
}

/// O ícone vem do menu de aplicativos, pelo nome do programa.
pub fn marked(window: WindowBuilder) -> WindowBuilder {
    window
}

/// Os botões da barra que a pessoa escolheu no sistema.
pub fn controls() -> Vec<&'static str> {
    let layout = gtk::Settings::default()
        .and_then(|settings| settings.gtk_decoration_layout())
        .unwrap_or_default();
    let layout = if layout.is_empty() {
        "close".into()
    } else {
        layout
    };
    let shown = |name: &&str| layout.split([':', ',']).any(|part| part == *name);
    ["minimize", "maximize", "close"]
        .into_iter()
        .filter(shown)
        .collect()
}

pub fn attach(
    builder: WebViewBuilder,
    window: &Window,
    messenger: &Messenger,
    home: &str,
) -> wry::Result<WebView> {
    let gtk_window = window.gtk_window();
    if gtk_window.titlebar().is_none() {
        gtk_window.set_titlebar(Some(&gtk::Box::new(gtk::Orientation::Horizontal, 0))); // fora do Wayland o tao não põe
    }
    gtk_window.set_decorated(true); // com a barra vazia, o GTK desenha só a sombra e as bordas
    if let (Some(settings), Some(screen)) = (gtk::Settings::default(), gdk::Screen::default()) {
        settings.set_gtk_application_prefer_dark_theme(true);
        let style = gtk::CssProvider::new();
        let _ = style.load_from_data(CSS.as_bytes());
        gtk::StyleContext::add_provider_for_screen(
            &screen,
            &style,
            gtk::STYLE_PROVIDER_PRIORITY_USER + 1,
        );
    }
    let view = builder.build_gtk(window.default_vbox().expect("caixa da janela"))?;
    let native = view.webview();
    if let Some(input) = native.input_method_context() {
        input.set_enable_preedit(true); // o wry desliga, e a pessoa deixaria de ver o acento enquanto digita
    }
    unlock_frame_rate(&native);
    walk_like_a_browser(&native);
    guard_links(&native, home.to_owned());
    keep_downloads(&native);
    listen_keys(gtk_window, messenger.clone());
    survive_crashes(&native);
    leave_in_order(messenger.clone());
    let (title, tell) = (gtk_window.clone(), messenger.clone());
    native.connect_title_notify(move |view| {
        title.set_title(
            view.title()
                .filter(|text| !text.is_empty())
                .as_deref()
                .unwrap_or("Slate"),
        );
    });
    gtk_window.connect_window_state_event(move |_, event| {
        let full = event
            .new_window_state()
            .contains(gdk::WindowState::FULLSCREEN);
        let _ = tell.send_event(Message::Full(full));
        Propagation::Proceed
    });
    Ok(view)
}

/// Uma página pode derrubar o processo que desenha tudo. Recarrega, a não ser que ela caia logo de novo.
fn survive_crashes(view: &webkit2gtk::WebView) {
    let last = Cell::new(None::<Instant>);
    view.connect_web_process_terminated(move |view, _| {
        let again = last
            .replace(Some(Instant::now()))
            .is_some_and(|before| before.elapsed() < Duration::from_secs(10));
        if !again {
            view.reload();
        }
    });
}

/// Fim da sessão, ou um kill: fecha como se a pessoa tivesse fechado.
fn leave_in_order(messenger: Messenger) {
    const SIGNALS: [i32; 3] = [1, 2, 15]; // HUP, INT e TERM
    for signal in SIGNALS {
        let messenger = messenger.clone();
        glib_unix::unix_signal_add_local(signal, move || {
            let _ = messenger.send_event(Message::Close);
            glib::ControlFlow::Continue
        });
    }
}

const WHEEL_STEP: f64 = 120.0; // px por passo da roda: o que o Chromium anda

/// O WebKit tira o passo da roda da altura da janela, e a página andava bem menos que num navegador. O touchpad, que
/// já anda junto com o dedo, fica como está.
fn walk_like_a_browser(view: &webkit2gtk::WebView) {
    use gtk::glib::translate::ToGlibPtr;
    view.connect_scroll_event(|view, event| {
        let wheel = event
            .source_device()
            .is_some_and(|device| device.source() == gdk::InputSource::Mouse);
        if wheel {
            let usual = f64::from(view.allocated_height().max(1)).powf(2.0 / 3.0); // a conta do WebKit
            let raw: *const gdk::ffi::GdkEventScroll = event.to_glib_none().0;
            // SAFETY: é o evento que o GTK entrega em seguida ao WebKit, nesta mesma linha de execução.
            unsafe {
                let raw = raw.cast_mut();
                (*raw).delta_x *= WHEEL_STEP / usual;
                (*raw).delta_y *= WHEEL_STEP / usual;
            }
        }
        Propagation::Proceed
    });
}

/// O WebKit segura a página perto de 60 quadros; assim ela acompanha o monitor.
fn unlock_frame_rate(view: &webkit2gtk::WebView) {
    use gtk::glib::translate::ToGlibPtr;
    use std::ffi::{CStr, c_char, c_int, c_void};
    // a biblioteca em Rust ainda não traz estas funções, que existem desde o WebKitGTK 2.42
    unsafe extern "C" {
        fn webkit_settings_get_all_features() -> *mut c_void;
        fn webkit_feature_list_get_length(list: *mut c_void) -> usize;
        fn webkit_feature_list_get(list: *mut c_void, place: usize) -> *mut c_void;
        fn webkit_feature_list_unref(list: *mut c_void);
        fn webkit_feature_get_identifier(feature: *mut c_void) -> *const c_char;
        fn webkit_settings_set_feature_enabled(
            settings: *mut c_void,
            feature: *mut c_void,
            enabled: c_int,
        );
    }
    let Some(settings) = WebViewExt::settings(view) else {
        return;
    };
    let settings: *mut webkit2gtk::ffi::WebKitSettings = settings.to_glib_none().0;
    // SAFETY: a lista vale até o unref, e os itens dela só são usados antes disso.
    unsafe {
        let list = webkit_settings_get_all_features();
        for place in 0..webkit_feature_list_get_length(list) {
            let feature = webkit_feature_list_get(list, place);
            if CStr::from_ptr(webkit_feature_get_identifier(feature))
                == c"PreferPageRenderingUpdatesNear60FPS"
            {
                webkit_settings_set_feature_enabled(settings.cast(), feature, 0);
            }
        }
        webkit_feature_list_unref(list);
    }
}

/// Do próprio Slate, ou do que a página já tem em mãos: nada disso passa pela rede.
fn is_local(url: &str, home: &str) -> bool {
    [home, "about:", "blob:", "data:"]
        .iter()
        .any(|start| url.starts_with(start))
}

/// Fora da tela não há pessoa para clicar: a página não sai para lugar nenhum. A regra de conteúdo não cobre isto, porque
/// ela vale para o que a página carrega, e não para onde ela vai.
fn stay_home(view: &webkit2gtk::WebView, home: String) {
    view.connect_decide_policy(move |_, decision, kind| {
        let leaves = match decision.downcast_ref::<NavigationPolicyDecision>() {
            Some(found) if kind != PolicyDecisionType::Response => {
                let request = found
                    .navigation_action()
                    .and_then(|action| action.request());
                let url = request.and_then(|request| request.uri());
                !url.is_some_and(|url| is_local(&url, &home))
            }
            _ => false,
        };
        if leaves {
            decision.ignore();
        }
        leaves
    });
}

/// Link para fora é o único caso que vai ao navegador, e só com clique da pessoa.
fn guard_links(view: &webkit2gtk::WebView, home: String) {
    view.connect_decide_policy(move |_, decision, kind| {
        let navigation = kind == PolicyDecisionType::NavigationAction;
        if !navigation && kind != PolicyDecisionType::NewWindowAction {
            return false;
        }
        let action = decision
            .downcast_ref::<NavigationPolicyDecision>()
            .and_then(|found| found.navigation_action());
        let Some(action) = action else { return false };
        let url = action
            .request()
            .and_then(|request| request.uri())
            .unwrap_or_default();
        let starts = |list: &[&str]| list.iter().any(|start| url.starts_with(start));
        let local = is_local(&url, &home);
        if local && navigation {
            return false;
        }
        if !local && action.is_user_gesture() && starts(&["http:", "https:", "mailto:"]) {
            open_with_system(&url);
        }
        decision.ignore();
        true
    });
}

fn listen_keys(window: &gtk::ApplicationWindow, messenger: Messenger) {
    window.connect_key_press_event(move |_, event| {
        let held = event.state() & gtk::accelerator_get_default_mod_mask();
        let ctrl = held == gdk::ModifierType::CONTROL_MASK;
        if !ctrl && !held.is_empty() {
            return Propagation::Proceed;
        }
        let name = event.keyval().to_lower().name().unwrap_or_default();
        let known = SHORTCUTS
            .iter()
            .find(|(with, key, _)| *with == ctrl && *key == name);
        let message = match (known, ctrl, name.as_str()) {
            (Some((_, _, shortcut)), ..) => Message::Shortcut(shortcut),
            (None, false, "F11") => Message::ToggleFull,
            (None, false, "Escape") if FULL.get() => Message::ToggleFull,
            (None, true, "w") => Message::Close,
            _ => return Propagation::Proceed,
        };
        let _ = messenger.send_event(message);
        Propagation::Stop
    });
}

/// O tamanho que se pede ao abrir. O do tao conta a sombra, e a janela cresceria a cada vez.
pub fn size(window: &Window) -> (u32, u32) {
    let (wide, tall) = window.gtk_window().size();
    (wide.unsigned_abs(), tall.unsigned_abs())
}

/// No Wayland, só quem traz a senha de um gesto da pessoa pode ir para a frente. Sem ela o sistema só avisa.
pub fn present(window: &Window, token: &str) {
    let (window, now) = (window.gtk_window(), (glib::monotonic_time() / 1000) as u32);
    match window.window().filter(|_| !token.is_empty()) {
        Some(surface) => {
            surface.set_startup_id(token);
            surface.focus(now);
        }
        None => window.present_with_time(now),
    }
}

/// O wry entrega o destino como caminho, e o WebKitGTK 4.1 espera um endereço: o arquivo se perderia.
fn keep_downloads(view: &webkit2gtk::WebView) {
    let Some(context) = view.context() else {
        return;
    };
    context.connect_download_started(|_, download| {
        download.connect_decide_destination(|download, suggested| {
            let target = free_name(downloads_folder().join(clean_name(suggested)));
            download.set_destination(&gio::File::for_path(target).uri());
            true
        });
    });
}

// foto do que a pessoa está vendo, para ir junto com o pedido

const MAX_WIDTH: f64 = 1100.0; // maior que isso só encarece a leitura da foto, sem mostrar mais

/// Recorta e reduz: canto, largura do recorte e tamanho final.
fn shrink(
    whole: &Surface,
    left: f64,
    top: f64,
    scale: f64,
    size: (i32, i32),
    filter: Filter,
) -> std::result::Result<ImageSurface, cairo::Error> {
    let small = ImageSurface::create(Format::Rgb24, size.0.max(1), size.1.max(1))?;
    let brush = Context::new(&small)?;
    brush.scale(scale, scale);
    brush.set_source_surface(whole, -left, -top)?;
    brush.source().set_filter(filter);
    brush.paint()?;
    drop(brush);
    Ok(small)
}

fn save(image: &ImageSurface, target: &Path) -> Result<()> {
    let mut file = std::fs::File::create(target)?;
    image
        .write_to_png(&mut file)
        .map_err(|error| Error::new(error.to_string()))
}

/// Grava só a área pedida e devolve o nome da foto, ou vazio se não deu.
pub fn photograph(
    view: &WebView,
    area: [f64; 4],
    folder: &Path,
    done: impl FnOnce(String) + 'static,
) {
    let (native, folder) = (view.webview(), folder.to_owned());
    let wide = native.allocated_width().max(1);
    native.snapshot(
        SnapshotRegion::Visible,
        SnapshotOptions::NONE,
        Cancellable::NONE,
        move |shot| {
            let name = token(8);
            let taken = shot
                .map_err(|error| Error::new(error.to_string()))
                .and_then(|shot| {
                    let broken = |error: cairo::Error| Error::new(error.to_string());
                    let whole = ImageSurface::try_from(shot).map_err(|_| Error::new("snapshot"))?;
                    let density = f64::from(whole.width()) / f64::from(wide);
                    let [left, top, width, height] = area.map(|value| value * density);
                    let scale = (MAX_WIDTH / width.max(1.0)).min(1.0);
                    let size = (
                        (width * scale).round() as i32,
                        (height * scale).round() as i32,
                    );
                    save(
                        &shrink(&whole, left, top, scale, size, Filter::Best).map_err(broken)?,
                        &folder.join(format!("{name}.png")),
                    )
                });
            done(match taken {
                Ok(()) => name,
                Err(error) => {
                    eprintln!("foto: {error}");
                    String::new()
                }
            });
        },
    );
}

// avisos do sistema (org.freedesktop.Notifications)

const SERVICE: &str = "org.freedesktop.Notifications";
const PATH: &str = "/org/freedesktop/Notifications";

/// Um aviso por vez: o novo toma o lugar do anterior.
pub struct Notifier {
    messenger: Messenger,
    bus: Option<DBusConnection>,
    /// O número do aviso na tela e a página dele.
    shown: Rc<RefCell<(u32, String)>>,
}

impl Notifier {
    pub fn new(messenger: Messenger) -> Self {
        Self {
            messenger,
            bus: None,
            shown: Rc::default(),
        }
    }

    pub fn show(&mut self, id: &str, title: &str, text: &str) {
        if let Err(error) = self.try_show(id, title, text) {
            eprintln!("aviso: {error}"); // sem serviço de avisos, a janela segue normal
        }
    }

    fn try_show(
        &mut self,
        id: &str,
        title: &str,
        text: &str,
    ) -> std::result::Result<(), glib::Error> {
        let bus = match &self.bus {
            Some(bus) => bus.clone(),
            None => self.bus.insert(self.connect()?).clone(),
        };
        let hints = glib::VariantDict::new(None);
        hints.insert("desktop-entry", "slate");
        let before = self.shown.borrow().0;
        let values = Variant::tuple_from_iter([
            "Slate".to_variant(),
            before.to_variant(),
            "slate".to_variant(),
            title.to_variant(),
            escape_html(text).to_variant(),
            ["default".to_owned(), tr!("open")].to_vec().to_variant(),
            hints.end(),
            (-1i32).to_variant(),
        ]);
        let reply = bus.call_sync(
            Some(SERVICE),
            PATH,
            SERVICE,
            "Notify",
            Some(&values),
            None,
            DBusCallFlags::NONE,
            1000,
            Cancellable::NONE,
        )?;
        let number = reply.child_value(0).get::<u32>().unwrap_or(0);
        *self.shown.borrow_mut() = (number, id.to_owned());
        Ok(())
    }

    fn connect(&self) -> std::result::Result<DBusConnection, glib::Error> {
        let bus = bus_get_sync(BusType::Session, Cancellable::NONE)?;
        let (shown, messenger) = (self.shown.clone(), self.messenger.clone());
        let token = RefCell::new(String::new());
        #[allow(deprecated)]
        bus.signal_subscribe(
            Some(SERVICE),
            Some(SERVICE),
            None,
            Some(PATH),
            None,
            DBusSignalFlags::NONE,
            move |_, _, _, _, signal, values| {
                let (number, id) = shown.borrow().clone();
                if values.child_value(0).get::<u32>() != Some(number) {
                    return;
                }
                match signal {
                    // chega logo antes do clique, e é o que deixa a janela vir para a frente
                    "ActivationToken" => {
                        *token.borrow_mut() = values.child_value(1).get().unwrap_or_default();
                    }
                    "ActionInvoked" => {
                        let _ = messenger.send_event(Message::Clicked(id, token.take()));
                    }
                    _ => {}
                }
            },
        );
        Ok(bus)
    }
}

// página em arquivo

const POINTS: f64 = 0.8; // o WebKit imprime cada pixel da página com 0,8 ponto
const MAX_POINTS: f64 = 14400.0; // leitores de PDF não passam disso
const SETTLE: Duration = Duration::from_millis(700); // fontes e animações de entrada assentam
const COVER: (i32, i32) = (112, 76); // o dobro do tamanho na lista, para telas densas
const MINIATURE: (i32, i32) = (368, 230);
const LEAST: usize = 520; // mais perto que isso, a capa vira um borrão de uma palavra
const SHARP: f64 = 2.0; // tela para guardar: nítida também com zoom
const WIDEST: f64 = 2800.0; // px: numa janela muito larga, o dobro só pesaria
const TALLEST: f64 = 16_000.0; // px: acima do dobro disto o cairo não desenha
const THUMB: (i32, i32) = (440, 310);
const LEAST_CHANGE: Duration = Duration::from_millis(250);
const MOST_CHANGE: Duration = Duration::from_millis(1200); // há animação que não acaba
const LOOK: Duration = Duration::from_millis(40);
const LOADING: Duration = Duration::from_secs(3); // o módulo que acha as telas costuma chegar em 20 ms

type Finish = Rc<dyn Fn(std::result::Result<(), String>)>;

/// Abre a página fora da tela, com o mesmo desenho da janela, e grava do jeito pedido.
pub fn draw(
    store: &Store,
    id: &str,
    what: &str,
    target: &Path,
    look: Look,
    scene: &Scene,
) -> Result<()> {
    gtk::init().map_err(|error| Error::new(error.to_string()))?;
    let extras = Extras {
        portrait: scene.portrait.map(Path::to_owned),
        ..Extras::default()
    };
    let server = Server::new(store.clone(), 0, extras)?.start();
    if let Some(settings) = gtk::Settings::default() {
        settings.set_gtk_application_prefer_dark_theme(true);
    }
    let window = gtk::OffscreenWindow::new();
    let (wide, tall) = scene.size.unwrap_or(SIZE);
    let sharp = matches!(look, Look::Screen | Look::Screens) && !scene.plain;
    let zoom = if sharp {
        (WIDEST / f64::from(wide)).clamp(1.0, SHARP)
    } else {
        1.0
    };
    let zoomed = |size: u32| (f64::from(size) * zoom).round() as i32;
    window.set_default_size(zoomed(wide), zoomed(tall));
    let context = WebContext::new_ephemeral();
    // sem isto o WebKit gravaria na pasta pessoal o que a página baixasse sozinha
    context.connect_download_started(|_, download| download.cancel());
    let view = webkit2gtk::WebView::with_context(&context);
    stay_home(&view, server.url.clone());
    if let Some(settings) = WebViewExt::settings(&view) {
        settings.set_hardware_acceleration_policy(HardwareAccelerationPolicy::Never);
        // o retrato já é o resultado dos scripts da página: rodar de novo o desfaria
        settings.set_enable_javascript_markup(scene.portrait.is_none());
    }
    view.set_zoom_level(zoom);
    window.add(&view);
    window.show_all();
    let outcome: Rc<RefCell<Option<std::result::Result<(), String>>>> = Rc::default();
    let finish: Finish = {
        let outcome = outcome.clone();
        Rc::new(move |result| {
            outcome.borrow_mut().get_or_insert(result);
            gtk::main_quit();
        })
    };
    let (ready, target) = (finish.clone(), target.to_owned());
    view.connect_load_changed(move |view, event| {
        if event != LoadEvent::Finished {
            return;
        }
        let (view, target, finish) = (view.clone(), target.clone(), ready.clone());
        match look {
            Look::Screen => with_finder(&view, move |view| {
                run(view, "slateFound.settle()", |_, _| {});
                settled(view, Instant::now(), move |view| {
                    keep_screen(view, &target, move |kept| {
                        let stopped = |_| Err("snapshot".to_owned());
                        finish(kept.and_then(|shot| shot.save().join().unwrap_or_else(stopped)));
                    });
                });
            }),
            Look::Screens => with_finder(&view, move |view| {
                settled(view, Instant::now(), move |view| {
                    tour(view, &target, finish)
                });
            }),
            Look::Pdf => {
                glib::timeout_add_local_once(SETTLE, move || {
                    with_finder(&view, move |view| print(view, &target, finish));
                });
            }
            _ => {
                glib::timeout_add_local_once(SETTLE, move || {
                    snapshot(&view, &target, look, finish)
                });
            }
        }
    });
    let name = if scene.portrait.is_some() {
        PORTRAIT
    } else {
        CLEAN
    };
    view.load_uri(&format!("{}a/{id}/{what}/{name}", server.url));
    glib::timeout_add_seconds_local_once(45, move || {
        // numa volta comprida, vale o que já saiu
        finish(if look == Look::Screens {
            Ok(())
        } else {
            Err(tr!("too_slow"))
        });
    });
    gtk::main();
    let result = outcome.borrow_mut().take();
    result
        .unwrap_or_else(|| Err(tr!("too_slow")))
        .map_err(Error::new)
}

fn snapshot(view: &webkit2gtk::WebView, target: &Path, look: Look, finish: Finish) {
    let region = if look == Look::Whole {
        SnapshotRegion::FullDocument
    } else {
        SnapshotRegion::Visible
    };
    let target = target.to_owned();
    view.snapshot(
        region,
        SnapshotOptions::NONE,
        Cancellable::NONE,
        move |shot| {
            let saved = shot.map_err(|error| error.to_string()).and_then(|shot| {
                let mut whole = ImageSurface::try_from(shot).map_err(|_| "snapshot".to_owned())?;
                let broken = |error: cairo::Error| error.to_string();
                let small = match look {
                    Look::Cover => {
                        let (left, top, wide) =
                            busy_part(&mut whole).map_err(|error| error.to_string())?;
                        let scale = f64::from(COVER.0) / wide as f64;
                        shrink(&whole, left as f64, top as f64, scale, COVER, Filter::Best)
                            .map_err(broken)?
                    }
                    Look::Miniature => {
                        let scale = f64::from(MINIATURE.0) / f64::from(whole.width());
                        shrink(&whole, 0.0, 0.0, scale, MINIATURE, Filter::Best).map_err(broken)?
                    }
                    Look::Whole | Look::Pdf | Look::Screen | Look::Screens => whole,
                };
                save(&small, &target).map_err(|error| error.to_string())
            });
            finish(saved);
        },
    );
}

/// Onde a página tem algo, sem a margem vazia: canto e largura do recorte, na proporção da capa.
fn busy_part(
    image: &mut ImageSurface,
) -> std::result::Result<(usize, usize, usize), cairo::BorrowError> {
    const STEP: usize = 6;
    let (stride, wide, tall) = (
        image.stride() as usize,
        image.width() as usize,
        image.height() as usize,
    );
    image.flush();
    let data = image.data()?;
    let color = |x: usize, y: usize| &data[y * stride + x * 4..][..3];
    let blank = color(0, 0);
    let busy = |x, y| {
        color(x, y)
            .iter()
            .zip(blank)
            .any(|(one, other)| one.abs_diff(*other) > 24)
    };
    let (mut left, mut right, mut top) = (wide, 0, tall);
    for y in (0..tall).step_by(STEP) {
        for x in (0..wide).step_by(STEP).filter(|x| busy(*x, y)) {
            (left, right, top) = (left.min(x), right.max(x), top.min(y));
        }
    }
    if left > right {
        return Ok((0, 0, wide));
    }
    let size = ((right - left) * 106 / 100).max(LEAST).min(wide);
    let start = ((left + right) / 2)
        .saturating_sub(size / 2)
        .min(wide - size);
    Ok((start, top.saturating_sub(size * 6 / 100), size))
}

fn run(
    view: &webkit2gtk::WebView,
    code: &str,
    done: impl FnOnce(&webkit2gtk::WebView, String) + 'static,
) {
    let page = view.clone();
    view.evaluate_javascript(code, None, None, Cancellable::NONE, move |answer| {
        let text = answer.map(|value| value.to_str().to_string());
        done(&page, text.unwrap_or_default());
    });
}

/// Põe na página o módulo que acha as telas dela e deixa o PDF leve, e segue quando ele e as fontes carregaram.
fn with_finder(view: &webkit2gtk::WebView, then: impl FnOnce(&webkit2gtk::WebView) + 'static) {
    let code = "Promise.all([import('./~ponte/screens.js'), document.fonts.ready])
        .then(([found]) => { globalThis.slateFound = found; }); 1";
    run(view, code, move |view, _| {
        loaded(view, Instant::now(), then)
    });
}

fn loaded(
    view: &webkit2gtk::WebView,
    since: Instant,
    then: impl FnOnce(&webkit2gtk::WebView) + 'static,
) {
    run(
        view,
        "String(Boolean(globalThis.slateFound))",
        move |view, there| {
            if there == "true" || since.elapsed() > LOADING {
                return then(view);
            }
            let view = view.clone();
            glib::timeout_add_local_once(LOOK, move || loaded(&view, since, then));
        },
    );
}

/// A imagem que outra linha de execução está comprimindo.
type Saving = JoinHandle<std::result::Result<(), String>>;

/// Muda o tamanho do desenho junto com o da tela: a página continua vendo a mesma largura, e não se rearruma.
fn zoom_to(view: &webkit2gtk::WebView, zoom: f64) {
    let ratio = zoom / view.zoom_level();
    let window = view
        .toplevel()
        .and_then(|top| top.downcast::<gtk::Window>().ok());
    if let Some(window) = window {
        let (wide, tall) = window.default_size();
        let sized = |size: i32| (f64::from(size) * ratio).round() as i32;
        window.set_default_size(sized(wide), sized(tall));
        window.queue_resize();
    }
    view.set_zoom_level(zoom);
}

/// Uma foto ainda na memória. Só quem sabe se ela serve manda gravar.
struct Shot {
    data: Vec<u8>,
    size: (i32, i32),
    stride: i32,
    target: PathBuf,
}

impl Shot {
    /// Reconhece uma igual.
    fn mark(&self) -> u64 {
        let mut mark = DefaultHasher::new();
        self.data.hash(&mut mark);
        mark.finish()
    }

    fn save(self) -> Saving {
        spawn(move || {
            save_screen(self.data, self.size, self.stride, &self.target)
                .map_err(|error| error.to_string())
        })
    }
}

/// Fotografa a página inteira.
fn keep_screen(
    view: &webkit2gtk::WebView,
    target: &Path,
    done: impl FnOnce(std::result::Result<Shot, String>) + 'static,
) {
    let target = target.to_owned();
    let page = view.clone();
    run(
        view,
        "document.documentElement.scrollHeight",
        move |_, tall| {
            let tall = tall.parse::<f64>().unwrap_or_default();
            let zoom = page.zoom_level();
            if zoom <= 1.0 || tall * zoom <= TALLEST {
                return photograph_all(&page, target, done);
            }
            zoom_to(&page, 1.0);
            glib::timeout_add_local_once(LEAST_CHANGE, move || {
                let back = page.clone();
                photograph_all(&page, target, move |kept| {
                    zoom_to(&back, zoom); // a próxima tela volta ao tamanho de sempre
                    done(kept);
                });
            });
        },
    );
}

fn photograph_all(
    page: &webkit2gtk::WebView,
    target: PathBuf,
    done: impl FnOnce(std::result::Result<Shot, String>) + 'static,
) {
    page.snapshot(
        SnapshotRegion::FullDocument,
        SnapshotOptions::NONE,
        Cancellable::NONE,
        move |shot| {
            let kept = shot.map_err(|error| error.to_string()).and_then(|shot| {
                let mut whole = ImageSurface::try_from(shot).map_err(|_| "snapshot".to_owned())?;
                let (size, stride) = ((whole.width(), whole.height()), whole.stride());
                whole.flush();
                let data = whole.data().map_err(|error| error.to_string())?.to_vec();
                Ok(Shot {
                    data,
                    size,
                    stride,
                    target,
                })
            });
            done(kept);
        },
    );
}

/// A miniatura é o sinal de que a tela está pronta: vem por último, e só aparece inteira.
fn save_screen(data: Vec<u8>, size: (i32, i32), stride: i32, target: &Path) -> Result<()> {
    let broken = |error: cairo::Error| Error::new(error.to_string());
    let sheet = ImageSurface::create_for_data(data, Format::Rgb24, size.0, size.1, stride)
        .map_err(broken)?;
    save(&sheet, target)?;
    let scale = f64::from(THUMB.0) / f64::from(size.0.max(1));
    let thumb = shrink(&sheet, 0.0, 0.0, scale, THUMB, Filter::Good).map_err(broken)?;
    let draft = target.with_extension("rascunho");
    save(&thumb, &draft)?;
    Ok(std::fs::rename(&draft, small(target))?)
}

/// A volta pelos menus: uma tela de cada vez, na ordem em que aparecem.
struct Tour {
    view: webkit2gtk::WebView,
    folder: PathBuf,
    screens: RefCell<Vec<Screen>>,
    seen: RefCell<HashSet<u64>>,
    saving: RefCell<Vec<Saving>>,
    finish: Finish,
}

impl Tour {
    fn end(&self, result: std::result::Result<(), String>) {
        for saving in self.saving.take() {
            let _ = saving.join(); // a que falhou fica sem miniatura, e some da lista
        }
        (self.finish)(result);
    }
}

fn write_list(folder: &Path, screens: &[Screen]) -> Result<()> {
    Disk::replace(&folder.join(LIST), &json!(screens).to_string(), false)
}

fn tour(view: &webkit2gtk::WebView, folder: &Path, finish: Finish) {
    let (page, folder) = (view.clone(), folder.to_owned());
    run(
        view,
        "JSON.stringify(slateFound.screens())",
        move |_, text| {
            let mut screens: Vec<Screen> = match serde_json::from_str(&text) {
                Ok(screens) => screens,
                Err(error) => return finish(Err(error.to_string())),
            };
            for (place, screen) in screens.iter_mut().enumerate() {
                screen.arquivo = (place + 1).to_string();
            }
            if let Err(error) = write_list(&folder, &screens) {
                return finish(Err(error.to_string()));
            }
            let tour = Tour {
                view: page,
                folder,
                screens: RefCell::new(screens),
                seen: RefCell::default(),
                saving: RefCell::default(),
                finish,
            };
            visit(Rc::new(tour), 0);
        },
    );
}

/// `place` é a posição na lista que a página deu; a do programa encolhe quando duas telas saem iguais.
fn visit(tour: Rc<Tour>, place: usize) {
    let name = (place + 1).to_string();
    if !tour
        .screens
        .borrow()
        .iter()
        .any(|screen| screen.arquivo == name)
    {
        return tour.end(Ok(()));
    }
    run(
        &tour.view.clone(),
        &format!("slateFound.visit({place})"),
        move |view, _| {
            settled(view, Instant::now(), move |view| {
                let target = tour.folder.join(format!("{name}.png"));
                keep_screen(view, &target, move |kept| {
                    let fresh = match kept {
                        // a repetida nem chega ao disco: quem olha a pasta a teria como pronta
                        Ok(shot) if tour.seen.borrow_mut().insert(shot.mark()) => {
                            tour.saving.borrow_mut().push(shot.save());
                            true
                        }
                        _ => false,
                    };
                    if !fresh {
                        tour.screens
                            .borrow_mut()
                            .retain(|screen| screen.arquivo != name);
                    }
                    // regravada também quando nada mudou: é assim que se nota que a pessoa desistiu e a pasta sumiu
                    let written = write_list(&tour.folder, &tour.screens.borrow());
                    if let Err(error) = written {
                        return tour.end(Err(error.to_string()));
                    }
                    visit(tour, place + 1);
                });
            });
        },
    );
}

/// Espera a troca de tela assentar: um mínimo, para o que a página faz com relógio, e o fim das animações dela.
fn settled(
    view: &webkit2gtk::WebView,
    since: Instant,
    then: impl FnOnce(&webkit2gtk::WebView) + 'static,
) {
    let view = view.clone();
    let wait = LEAST_CHANGE.saturating_sub(since.elapsed()).max(LOOK);
    glib::timeout_add_local_once(wait, move || {
        run(&view, "String(slateFound.still())", move |view, still| {
            if still == "true" || since.elapsed() > MOST_CHANGE {
                then(view);
            } else {
                settled(view, since, then);
            }
        });
    });
}

/// Folha contínua, para não cortar linha no meio. Página com regra @page foi feita para papel: vai em A4.
fn print(view: &webkit2gtk::WebView, target: &Path, finish: Finish) {
    let code = "slateFound.lighten(); slateFound.settle(); [Math.ceil(document.documentElement.getBoundingClientRect().height),\
                /@page/.test(document.documentElement.outerHTML) ? 1 : 0].join()";
    let (page, target) = (view.clone(), target.to_owned());
    view.evaluate_javascript(code, None, None, Cancellable::NONE, move |answer| {
        let text = answer
            .map(|value| value.to_str().to_string())
            .unwrap_or_default();
        let Some((Ok(tall), paper)) = text
            .split_once(',')
            .map(|(tall, paper)| (tall.parse::<f64>(), paper))
        else {
            return finish(Err(text));
        };
        let size = if paper == "1" {
            gtk::PaperSize::new(Some("iso_a4"))
        } else {
            let height = ((tall + 2.0) * POINTS).min(MAX_POINTS);
            gtk::PaperSize::new_custom(
                "slate",
                "slate",
                f64::from(SIZE.0) * POINTS,
                height,
                gtk::Unit::Points,
            )
        };
        let (settings, setup) = (gtk::PrintSettings::new(), gtk::PageSetup::new());
        settings.set("printer", Some("Print to File"));
        settings.set("output-file-format", Some("pdf"));
        settings.set("output-uri", Some(&gio::File::for_path(&target).uri()));
        settings.set_paper_size(&size);
        setup.set_paper_size(&size);
        // sem margem: o fundo escuro vai até a borda da folha
        setup.set_top_margin(0.0, gtk::Unit::Mm);
        setup.set_bottom_margin(0.0, gtk::Unit::Mm);
        setup.set_left_margin(0.0, gtk::Unit::Mm);
        setup.set_right_margin(0.0, gtk::Unit::Mm);
        let job = PrintOperation::new(&page);
        job.set_print_settings(&settings);
        job.set_page_setup(&setup);
        let failed = finish.clone();
        job.connect_failed(move |_, error| failed(Err(error.to_string())));
        let held = RefCell::new(Some(job.clone())); // o trabalho precisa viver até terminar
        job.connect_finished(move |_| {
            held.take();
            finish(Ok(()));
        });
        job.print();
    });
}
