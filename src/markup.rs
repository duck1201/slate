//! Onde pôr algo nosso no HTML de uma página sem mudar o que ela é.

/// Põe `extra` no começo do `<head>`. No fim do arquivo ele cairia dentro do `<body>`, e a página que refaz o próprio
/// corpo o apagaria. Antes do doctype não pode: o navegador desenharia a página no modo antigo.
pub fn into_head(html: &mut Vec<u8>, extra: &str) {
    let at = head_start(html);
    html.splice(at..at, extra.bytes());
}

/// Logo depois do que abre o arquivo: doctype, comentários, `<html>` e `<head>`, os que houver. Sem `<head>` escrito, o
/// navegador cria um ali mesmo.
fn head_start(html: &[u8]) -> usize {
    let mut place = if html.starts_with(b"\xef\xbb\xbf") {
        3
    } else {
        0
    };
    let mut found = place;
    loop {
        place += html[place..]
            .iter()
            .take_while(|letter| letter.is_ascii_whitespace())
            .count();
        let rest = &html[place..];
        let size = if rest.starts_with(b"<!--") {
            rest.windows(3)
                .position(|end| end == b"-->")
                .map(|at| at + 3)
        } else if ["<!doctype", "<?xml", "<html", "<head"]
            .iter()
            .any(|name| opens(rest, name))
        {
            tag_size(rest)
        } else {
            None
        };
        let Some(size) = size else {
            return found;
        };
        let head = opens(rest, "<head");
        place += size;
        found = place;
        if head {
            return found;
        }
    }
}

/// `<head>` e `<head lang=pt>`, mas não `<header>`.
fn opens(text: &[u8], name: &str) -> bool {
    text.len() > name.len()
        && text[..name.len()].eq_ignore_ascii_case(name.as_bytes())
        && !text[name.len()].is_ascii_alphanumeric()
}

/// Até o `>` que fecha, sem contar os que estão entre aspas.
fn tag_size(text: &[u8]) -> Option<usize> {
    let mut quote = None;
    text.iter()
        .position(|&letter| {
            match quote {
                Some(open) if open == letter => quote = None,
                None if matches!(letter, b'"' | b'\'') => quote = Some(letter),
                None => return letter == b'>',
                Some(_) => {}
            }
            false
        })
        .map(|at| at + 1)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn goes_to_the_start_of_the_head_whatever_the_page_writes() {
        for (before, after) in [
            (
                "<!doctype html><html lang=\"pt\"><head>",
                "<title>x</title></head>",
            ),
            ("<!DOCTYPE html>\n<HTML>\n<HEAD data-a='>'>", "\n<title>x"),
            ("<!doctype html>", "<title>x</title><p>"),
            ("<!doctype html><!-- <head> -->", "\n<header>x</header>"),
            ("<!doctype html><html>", "<body>x"),
            ("\u{feff}<!doctype html>", "x"),
            ("", "<p>solto <head>"),
            ("", "<!-- sem fim"),
            ("", ""),
        ] {
            let mut html = format!("{before}{after}").into_bytes();
            into_head(&mut html, "[aqui]");
            assert_eq!(
                String::from_utf8(html).unwrap(),
                format!("{before}[aqui]{after}")
            );
        }
    }
}
