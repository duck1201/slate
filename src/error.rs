//! Erros que a pessoa ou a sessão podem resolver. `exit_code` é do terminal; `status`, do servidor.

use std::fmt;

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Kind {
    Plain,
    NotFound,
    Conflict,
    /// O texto não pode ser trocado direto com segurança; a janela transforma em pedido.
    NotEditable,
    /// Disco cheio, sem permissão, caminho impossível.
    Computer,
}

#[derive(Debug, Clone)]
pub struct Error {
    pub kind: Kind,
    pub text: String,
}

pub type Result<T> = std::result::Result<T, Error>;

impl Error {
    pub fn new(text: impl Into<String>) -> Self {
        Self {
            kind: Kind::Plain,
            text: text.into(),
        }
    }
    pub fn of(kind: Kind, text: impl Into<String>) -> Self {
        Self {
            kind,
            text: text.into(),
        }
    }
    pub fn missing(text: impl Into<String>) -> Self {
        Self::of(Kind::NotFound, text)
    }
    pub fn exit_code(&self) -> i32 {
        if self.kind == Kind::Conflict { 3 } else { 1 }
    }
    pub fn status(&self) -> u16 {
        match self.kind {
            Kind::Plain => 400,
            Kind::NotFound => 404,
            Kind::Conflict => 409,
            Kind::NotEditable => 422,
            Kind::Computer => 500,
        }
    }
}

impl fmt::Display for Error {
    fn fmt(&self, out: &mut fmt::Formatter<'_>) -> fmt::Result {
        out.write_str(&self.text)
    }
}
impl std::error::Error for Error {}

impl From<std::io::Error> for Error {
    fn from(error: std::io::Error) -> Self {
        Self::of(Kind::Computer, error.to_string())
    }
}
