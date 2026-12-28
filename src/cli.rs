//! Comandos do terminal. Cada um tem o nome em inglês e em português, e as opções também.

use crate::covers::Covers;
use crate::desktop::{install, install_skill};
use crate::disk::to_json;
use crate::error::{Error, Result};
use crate::export::{Look, Scene, export_file};
use crate::pages::project_name;
use crate::publishing::Details;
use crate::report::describe_requests;
use crate::requests::State;
use crate::screens::Session;
use crate::server::{Extras, Server};
use crate::session::wait_requests;
use crate::shelf::Page;
use crate::store::{Store, chosen_language};
use crate::texts::settle;
use crate::tr;
use crate::window::{draw, open_window, run_window};
use clap::{Arg, ArgAction, ArgMatches, Command, value_parser};
use std::ffi::OsString;
use std::io::Write;
use std::path::PathBuf;

/// Como println, mas quem parou de ler a saída (um `| head`, por exemplo) não derruba o comando no meio.
macro_rules! say {
    ($($text:tt)*) => {
        let _ = writeln!(std::io::stdout(), $($text)*);
    };
}

/// O nome em inglês, o de sempre em português e o que faz. Sem ajuda, o comando é de uso interno.
fn command(name: &'static str, portuguese: &'static str, help: String) -> Command {
    let command = Command::new(name).visible_alias(portuguese);
    if help.is_empty() {
        command.hide(true)
    } else {
        command.about(help)
    }
}

fn option(name: &'static str, portuguese: &'static str) -> Arg {
    Arg::new(name).long(name).visible_alias(portuguese)
}
/// Um texto da pessoa: pode começar com "-".
fn words(name: &'static str, portuguese: &'static str) -> Arg {
    option(name, portuguese).allow_hyphen_values(true)
}
fn number(name: &'static str, portuguese: &'static str) -> Arg {
    option(name, portuguese).value_parser(value_parser!(u32))
}
fn flag(name: &'static str, portuguese: &'static str) -> Arg {
    option(name, portuguese).action(ArgAction::SetTrue)
}
fn many(name: &'static str, portuguese: &'static str) -> Arg {
    words(name, portuguese).action(ArgAction::Append)
}
fn id() -> Arg {
    Arg::new("id").required(true)
}
fn file(name: &'static str) -> Arg {
    Arg::new(name)
        .required(true)
        .value_parser(value_parser!(PathBuf))
}

fn publishing(command: Command) -> Command {
    command.args([
        words("title", "titulo"),
        Arg::new("id").long("id").help(tr!("help_id")),
        number("base", "sobre").help(tr!("help_base")),
        number("solves", "atende")
            .action(ArgAction::Append)
            .num_args(1..)
            .value_name("N")
            .help(tr!("help_solves")),
        option("project", "projeto").help(tr!("help_project")),
        flag("no-open", "sem-abrir"),
    ])
}

fn parser() -> Command {
    let version = || number("version", "versao");
    let looks = Arg::new("feitio")
        .long("feitio")
        .value_parser(Look::NAMES)
        .required(true);
    let commands = [
        publishing(command("publish", "publicar", tr!("help_publish")).arg(file("source")))
            .arg(words("note", "nota").help(tr!("help_note"))),
        publishing(
            command("options", "opcoes", tr!("help_options")).arg(file("source").num_args(1..)),
        )
        .arg(many("note", "nota").help(tr!("help_notes"))),
        command("ask", "perguntar", tr!("help_ask")).args([
            id(),
            Arg::new("question").default_value(""),
            many("answer", "resposta").help(tr!("help_answer")),
            Arg::new("css")
                .long("css")
                .action(ArgAction::Append)
                .help(tr!("help_css")),
            option("where", "onde").help(tr!("help_where")),
            flag("withdraw", "retirar").help(tr!("help_withdraw")),
            flag("no-open", "sem-abrir"),
        ]),
        command("list", "listar", tr!("help_list")),
        command("trash", "lixeira", tr!("help_trash")),
        command("show", "ver", tr!("help_show")).arg(id()),
        command("open", "abrir", tr!("help_open")).arg(Arg::new("id").default_value("")),
        command("restore", "restaurar", tr!("help_restore")).args([
            id(),
            Arg::new("number")
                .required(true)
                .value_parser(value_parser!(u32)),
        ]),
        command("export", "exportar", tr!("help_export")).args([id(), file("target"), version()]),
        command("save", "salvar", tr!("help_save")).args([
            id(),
            file("target").help(tr!("help_target")),
            version(),
            flag("screens", "telas").help(tr!("help_screens")),
        ]),
        command("delete", "apagar", tr!("help_delete")).arg(id()),
        command("recover", "recuperar", tr!("help_recover")).arg(id()),
        command("wait", "esperar", tr!("help_wait")).arg(id()),
        command("requests", "pedidos", tr!("help_requests")).arg(id()),
        command("done", "feito", tr!("help_done")).args([
            id(),
            Arg::new("numbers")
                .required(true)
                .num_args(1..)
                .value_parser(value_parser!(u32)),
        ]),
        command("memory", "memoria", tr!("help_memory")).arg(id()),
        command("install", "instalar", tr!("help_install")),
        command("serve", "servir", tr!("help_serve"))
            .arg(
                option("port", "porta")
                    .value_parser(value_parser!(u16))
                    .default_value("0"),
            )
            .arg(flag("covers", "capas").help(tr!("help_covers"))),
        command("window", "janela", tr!("help_window")).args([
            Arg::new("id").default_value(""),
            flag("notify", "avisar").help(tr!("help_notify")),
        ]),
        command("draw", "desenhar", String::new()).args([
            id(),
            Arg::new("what").required(true),
            file("target"),
            looks,
            Arg::new("simples")
                .long("simples")
                .action(ArgAction::SetTrue),
            Arg::new("retrato")
                .long("retrato")
                .value_parser(value_parser!(PathBuf)),
            Arg::new("largura")
                .long("largura")
                .value_parser(value_parser!(u32)),
            Arg::new("altura")
                .long("altura")
                .value_parser(value_parser!(u32)),
        ]),
    ];
    let commands = commands.map(|command| {
        command
            .disable_version_flag(true)
            .disable_help_subcommand(true)
    });
    Command::new("slate")
        .about(tr!("about"))
        .version(env!("CARGO_PKG_VERSION"))
        .subcommand_required(true)
        .subcommands(commands)
}

fn text<'a>(given: &'a ArgMatches, name: &str) -> &'a str {
    given.get_one::<String>(name).map_or("", String::as_str)
}
fn texts(given: &ArgMatches, name: &str) -> Vec<String> {
    given
        .get_many::<String>(name)
        .into_iter()
        .flatten()
        .cloned()
        .collect()
}
fn path(given: &ArgMatches, name: &str) -> PathBuf {
    given.get_one::<PathBuf>(name).cloned().unwrap_or_default()
}
fn numbers(given: &ArgMatches, name: &str) -> Vec<u32> {
    given
        .get_many::<u32>(name)
        .into_iter()
        .flatten()
        .copied()
        .collect()
}
fn joined(numbers: &[u32]) -> String {
    numbers
        .iter()
        .map(u32::to_string)
        .collect::<Vec<_>>()
        .join(" ")
}

fn details(given: &ArgMatches) -> Details {
    let here = || {
        std::env::current_dir()
            .map(|folder| project_name(&folder))
            .unwrap_or_default()
    };
    Details {
        title: text(given, "title").to_owned(),
        id: given.get_one::<String>("id").cloned(),
        base: given.get_one("base").copied(),
        project: given
            .get_one::<String>("project")
            .cloned()
            .unwrap_or_else(here),
        done: numbers(given, "solves"),
    }
}

fn announce(
    store: &Store,
    given: &ArgMatches,
    page: &Page,
    line: String,
    warnings: &[String],
) -> Result<()> {
    say!(
        "id: {}\n{}\n{line}",
        page.id,
        tr!("out_version", number = page.live)
    );
    let requests = store.requests.list(&page.id)?;
    let of = |state| {
        let found = requests.iter().filter(|item| item.estado == state);
        joined(&found.map(|item| item.n).collect::<Vec<_>>())
    };
    // pedido que a sessão leu e não disse que resolveu fica na tela da pessoa como se estivesse na fila
    let (open, unread) = (of(State::Entregue), of(State::Novo));
    if !open.is_empty() {
        say!("{}", tr!("still_open", numbers = open, id = page.id));
    }
    // quem publica sem esperar não teria como saber que a pessoa pediu algo
    if !unread.is_empty() {
        say!("{}", tr!("unread", numbers = unread, id = page.id));
    }
    if !store.presence.listening(&page.id) {
        say!("{}", tr!("nobody_waits", id = page.id));
    }
    for warning in warnings {
        say!("{}", tr!("out_warning", text = warning));
    }
    if given.get_flag("no-open") {
        Ok(())
    } else {
        open_window(store, &page.id, true)
    }
}

fn print_pages(pages: &[Page]) {
    for page in pages {
        say!(
            "{}\tv{}\t{}\t{}",
            page.id,
            page.live,
            page.updated,
            page.title
        );
    }
}

fn show(store: &Store, id: &str) -> Result<()> {
    let page = store.get(id)?;
    let folder = store.version_dir(id, None)?;
    say!(
        "id: {id}\n{}\n{}",
        tr!("out_title", title = page.title),
        tr!("out_version", number = page.live)
    );
    say!("{}", tr!("out_folder", path = folder.display()));
    for version in page.versions.iter().rev() {
        say!(
            "{}",
            format!("  v{}  {}  {}", version.n, version.created, version.note).trim_end()
        );
    }
    Ok(())
}

fn ask(store: &Store, given: &ArgMatches, id: &str) -> Result<()> {
    if given.get_flag("withdraw") {
        store.questions.withdraw(id)?;
        say!("{}", tr!("question_withdrawn"));
        return Ok(());
    }
    let (answers, styles) = (texts(given, "answer"), texts(given, "css"));
    store.questions.ask(
        id,
        text(given, "question"),
        &answers,
        &styles,
        text(given, "where"),
    )?;
    say!("{}", tr!("question_shown", id = id));
    if given.get_flag("no-open") {
        Ok(())
    } else {
        open_window(store, id, true)
    }
}

pub fn run(arguments: impl IntoIterator<Item = OsString>) -> Result<()> {
    settle(chosen_language());
    let matches = parser().get_matches_from(arguments);
    let (name, given) = matches.subcommand().expect("comando");
    let store = Store::open()?;
    let id = given
        .try_get_one::<String>("id")
        .ok()
        .flatten()
        .map_or("", String::as_str);
    let version = |name| given.get_one::<u32>(name).copied();
    match name {
        "publish" => {
            let (page, warnings) = store.publisher.publish(
                &path(given, "source"),
                text(given, "note"),
                &details(given),
            )?;
            announce(
                &store,
                given,
                &page,
                tr!("out_title", title = page.title),
                &warnings,
            )?;
        }
        "options" => {
            let sources: Vec<PathBuf> = given
                .get_many("source")
                .into_iter()
                .flatten()
                .cloned()
                .collect();
            let (page, warnings) =
                store
                    .publisher
                    .offer(&sources, &texts(given, "note"), &details(given))?;
            announce(
                &store,
                given,
                &page,
                tr!("out_options", count = sources.len()),
                &warnings,
            )?;
        }
        "ask" => ask(&store, given, id)?,
        "list" => print_pages(&store.list()),
        "trash" => print_pages(&store.trashed()),
        "show" => show(&store, id)?,
        "open" => {
            if !id.is_empty() {
                store.get(id)?;
            }
            open_window(&store, id, false)?;
        }
        "restore" => {
            let page = store
                .publisher
                .restore(id, version("number").unwrap_or(0))?;
            say!("{}", tr!("out_version", number = page.live));
        }
        "export" => {
            let folder = store.export(id, &path(given, "target"), version("version"))?;
            say!("{}", tr!("out_folder", path = folder.display()));
        }
        "save" => {
            let target = path(given, "target");
            let kind = target
                .extension()
                .unwrap_or_default()
                .to_string_lossy()
                .to_lowercase();
            let number =
                version("version").map_or_else(|| store.get(id).map(|page| page.live), Ok)?;
            if given.get_flag("screens") {
                let session = Session::for_command(&store, id, number)?;
                let screens = session.save_all(&std::path::absolute(&target)?);
                session.forget();
                let screens = screens?;
                say!("{}", tr!("out_file", path = target.display()));
                for screen in screens {
                    say!("  {}", screen.nome);
                }
                return Ok(());
            }
            let file = export_file(&store, id, number, &kind, &target)?;
            say!("{}", tr!("out_file", path = file.display()));
        }
        "delete" => {
            store.delete(id)?;
            say!("{}", tr!("out_deleted", id = id));
        }
        "recover" => {
            store.recover(id)?;
            say!("{}", tr!("out_recovered", id = id));
        }
        "wait" => {
            let items = wait_requests(&store, id)?;
            say!("{}", describe_requests(&store, &store.get(id)?, &items)?);
        }
        "requests" => {
            let items = store.requests.take(id, false)?;
            let none = items.is_empty();
            say!(
                "{}",
                if none {
                    tr!("no_requests")
                } else {
                    describe_requests(&store, &store.get(id)?, &items)?
                }
            );
        }
        "done" => {
            let solved = numbers(given, "numbers");
            store.requests.finish(id, &solved)?;
            say!("{}", tr!("out_done", numbers = joined(&solved)));
        }
        "memory" => {
            say!("{}", to_json(&store.notes.memory(id)?));
        }
        "install" => {
            if cfg!(target_os = "linux") {
                say!("{}", tr!("out_installed", path = install()?.display()));
            }
            say!(
                "{}",
                tr!("out_installed", path = install_skill()?.display())
            );
        }
        "serve" => {
            let covers = if given.get_flag("covers") {
                Some(Covers::drawn(&store)?.start())
            } else {
                None
            };
            let port = given.get_one("port").copied().unwrap_or(0);
            let server = Server::new(
                store,
                port,
                Extras {
                    covers,
                    ..Extras::default()
                },
            )?;
            say!("{}", server.url);
            server.run();
        }
        "window" => run_window(&store, id, given.get_flag("notify"))?,
        "draw" => {
            let look =
                Look::from_name(text(given, "feitio")).ok_or_else(|| Error::new("feitio"))?;
            let side = |name| given.get_one::<u32>(name).copied();
            let scene = Scene {
                size: side("largura").zip(side("altura")),
                portrait: given.get_one::<PathBuf>("retrato").map(PathBuf::as_path),
                plain: given.get_flag("simples"),
            };
            draw(
                &store,
                id,
                text(given, "what"),
                &path(given, "target"),
                look,
                &scene,
            )?;
        }
        _ => unreachable!("comando sem ação: {name}"),
    }
    Ok(())
}
