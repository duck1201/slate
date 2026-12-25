//! A interface e os textos vão dentro do executável: mudou um deles, compila de novo.

fn main() {
    for folder in ["web", "textos", "fontes", "icones", "skill"] {
        println!("cargo:rerun-if-changed={folder}");
    }
}
