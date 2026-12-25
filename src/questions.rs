//! Pergunta da sessão sobre a página aberta: uma por vez, para escolher olhando. O resto se pergunta no terminal.

use crate::disk::token;
use crate::error::{Error, Result};
use crate::pages::{cut, one_line};
use crate::requests::{RequestBox, Wish};
use crate::shelf::{Answer, Page, Question, Shelf};
use crate::tr;
use std::collections::BTreeSet;

const MAX_ANSWERS: usize = 4;
const MAX_TEXT: usize = 300;
const MAX_CSS: usize = 4000;

#[derive(Clone)]
pub struct Questions {
    shelf: Shelf,
    requests: RequestBox,
}

impl Questions {
    pub fn new(shelf: Shelf, requests: RequestBox) -> Self {
        Self { shelf, requests }
    }

    /// `styles`: o CSS que mostra cada resposta na página, na mesma ordem. Serve só para ver, não publica nada.
    pub fn ask(
        &self,
        id: &str,
        text: &str,
        answers: &[String],
        styles: &[String],
        place: &str,
    ) -> Result<Page> {
        let (text, answers) = (
            one_line(text),
            answers
                .iter()
                .map(|answer| one_line(answer))
                .collect::<Vec<_>>(),
        );
        if text.is_empty() || text.chars().count() > MAX_TEXT {
            return Err(Error::new(tr!("question_size", limit = MAX_TEXT)));
        }
        let different = answers
            .iter()
            .filter(|answer| !answer.is_empty())
            .collect::<BTreeSet<_>>()
            .len();
        if !(2..=MAX_ANSWERS).contains(&answers.len()) || different < answers.len() {
            return Err(Error::new(tr!("question_answers", limit = MAX_ANSWERS)));
        }
        if !styles.is_empty() && styles.len() != answers.len() {
            return Err(Error::new(tr!("question_styles")));
        }
        if styles.iter().any(|style| style.chars().count() > MAX_CSS) {
            return Err(Error::new(tr!("question_css", limit = MAX_CSS)));
        }
        let css = |place| styles.get(place).cloned().unwrap_or_default();
        let answers = answers
            .into_iter()
            .enumerate()
            .map(|(place, text)| Answer {
                text,
                css: css(place),
            })
            .collect();
        let _lock = self.shelf.disk.lock()?;
        let mut page = self.shelf.get(id)?;
        page.question = Some(Question {
            token: token(4),
            text,
            place: place.to_owned(),
            answers,
        });
        self.shelf.write(&page)?;
        Ok(page)
    }

    pub fn withdraw(&self, id: &str) -> Result<()> {
        let _lock = self.shelf.disk.lock()?;
        let mut page = self.shelf.get(id)?;
        if page.question.take().is_some() {
            self.shelf.write(&page)
        } else {
            Ok(())
        }
    }

    /// Uma das respostas, um texto da pessoa, ou nada: aí quem decide é a sessão.
    pub fn answer(&self, id: &str, token: &str, choice: Option<usize>, text: &str) -> Result<()> {
        let _lock = self.shelf.disk.lock()?;
        let mut page = self.shelf.get(id)?;
        let question = page
            .question
            .take()
            .filter(|question| question.token == token);
        let question = question.ok_or_else(|| Error::missing(tr!("question_gone")))?;
        let own = Answer {
            text: cut(text.trim(), MAX_CSS),
            css: String::new(),
        };
        let chosen = match choice {
            None => own,
            Some(place) => question
                .answers
                .get(place)
                .cloned()
                .ok_or_else(|| Error::new(tr!("unknown_answer")))?,
        };
        let notice = Wish {
            tipo: Some("resposta".to_owned()),
            pedido: chosen.text,
            pergunta: Some(question.text),
            css: Some(chosen.css),
            ..Wish::default()
        };
        // primeiro a resposta: uma queda no meio pode repetir a pergunta, mas nunca perder o que a pessoa disse
        self.requests.tell(id, page.live, notice)?;
        self.shelf.write(&page)
    }
}
