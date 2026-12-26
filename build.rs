//! A interface e os textos vão dentro do executável: mudou um deles, compila de novo.

fn main() {
    for folder in ["web", "textos", "fontes", "icones", "skill"] {
        println!("cargo:rerun-if-changed={folder}");
    }
    // o Windows tira o ícone e o nome do programa de dentro do executável
    #[cfg(windows)]
    winresource::WindowsResource::new()
        .set_icon("icones/slate.ico")
        .set("FileDescription", "Slate")
        .set("ProductName", "Slate")
        .compile()
        .expect("ícone");
}
