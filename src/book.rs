//! Um PDF em que cada folha é uma imagem. O miolo de um PNG já é o que um PDF guarda: entra como está, sem reencolher.

use crate::error::{Error, Result};

/// As telas são desenhadas no dobro do tamanho, e o PDF conta em 1/72 de polegada: 96 px da página são 72 pontos.
const POINTS: f64 = 0.75 / 2.0;
const MOST_POINTS: f64 = 14_400.0; // leitores de PDF não passam disso

struct Picture {
    wide: u32,
    tall: u32,
    data: Vec<u8>,
}

/// Só o PNG que o próprio programa grava: 8 bits por cor, sem transparência nem entrelaçamento.
fn open(png: &[u8]) -> Option<Picture> {
    let number = |at: usize| Some(u32::from_be_bytes(png.get(at..at + 4)?.try_into().ok()?));
    if png.get(..8)? != b"\x89PNG\r\n\x1a\n" || png.get(24..29)? != [8, 2, 0, 0, 0] {
        return None;
    }
    let (wide, tall, mut data, mut at) = (number(16)?, number(20)?, vec![], 8);
    while let Some(size) = number(at) {
        let (kind, start) = (png.get(at + 4..at + 8)?, at + 8);
        let end = start + size as usize;
        if kind == b"IDAT" {
            data.extend_from_slice(png.get(start..end)?);
        }
        at = end + 4;
    }
    Some(Picture { wide, tall, data })
}

pub fn bind(sheets: &[Vec<u8>]) -> Result<Vec<u8>> {
    let mut out = b"%PDF-1.5\n%\xe2\xe3\xcf\xd3\n".to_vec();
    let mut places = vec![];
    let mut add = |head: String, stream: Option<&[u8]>| {
        places.push(out.len());
        out.extend_from_slice(format!("{} 0 obj\n{head}\n", places.len()).as_bytes());
        if let Some(stream) = stream {
            out.extend_from_slice(b"stream\n");
            out.extend_from_slice(stream);
            out.extend_from_slice(b"\nendstream\n");
        }
        out.extend_from_slice(b"endobj\n");
    };
    let kids: Vec<String> = (0..sheets.len())
        .map(|place| format!("{} 0 R", 3 + place * 3))
        .collect();
    add("<< /Type /Catalog /Pages 2 0 R >>".to_owned(), None);
    add(
        format!(
            "<< /Type /Pages /Count {} /Kids [{}] >>",
            kids.len(),
            kids.join(" ")
        ),
        None,
    );
    let pictures = sheets
        .iter()
        .map(|png| open(png).ok_or_else(|| Error::new("PNG")))
        .collect::<Result<Vec<_>>>()?;
    // uma tela alta demais vem sem o dobro do tamanho, mas é da mesma largura que as outras
    let widest = pictures.iter().map(|one| one.wide).max().unwrap_or(1);
    for (place, Picture { wide, tall, data }) in pictures.into_iter().enumerate() {
        let points = (POINTS * f64::from(widest) / f64::from(wide.max(1)))
            .min(MOST_POINTS / f64::from(tall.max(1)));
        let (width, height) = (f64::from(wide) * points, f64::from(tall) * points);
        let own = 3 + place * 3;
        add(
            format!(
                "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {width:.2} {height:.2}] /Contents {} 0 R \
                 /Resources << /XObject << /I {} 0 R >> >> >>",
                own + 1,
                own + 2
            ),
            None,
        );
        let paint = format!("q {width:.2} 0 0 {height:.2} 0 0 cm /I Do Q");
        add(
            format!("<< /Length {} >>", paint.len()),
            Some(paint.as_bytes()),
        );
        add(
            format!(
                "<< /Type /XObject /Subtype /Image /Width {wide} /Height {tall} /ColorSpace /DeviceRGB \
                 /BitsPerComponent 8 /Filter /FlateDecode /DecodeParms << /Predictor 15 /Colors 3 \
                 /BitsPerComponent 8 /Columns {wide} >> /Length {} >>",
                data.len()
            ),
            Some(&data),
        );
    }
    let start = out.len();
    let mut end = format!("xref\n0 {}\n0000000000 65535 f \n", places.len() + 1);
    for place in &places {
        end.push_str(&format!("{place:010} 00000 n \n"));
    }
    end.push_str(&format!(
        "trailer\n<< /Size {} /Root 1 0 R >>\nstartxref\n{start}\n%%EOF\n",
        places.len() + 1
    ));
    out.extend_from_slice(end.as_bytes());
    Ok(out)
}
