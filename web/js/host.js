/* Onde a interface está rodando. Os dois adaptadores têm os mesmos métodos: quem usa não pergunta qual é. */
class Browser {
  controls = null;
  ownBar = false;
  startsWithList = true;
  startsFull = false;
  canPhotograph = false;
  canReopen = false;

  photograph() {
    return Promise.resolve('');
  }
  notify() {}
  reopen() {}
  rememberList() {}
  openLink() {}
  drag() {}
  control() {}
  isFull() {
    return Promise.resolve(Boolean(document.fullscreenElement));
  }
  toggleFullscreen() {
    return document.fullscreenElement ? document.exitFullscreen() : document.documentElement.requestFullscreen();
  }
}

/* A janela do Slate: recebe recados por HTTP, com uma chave que só esta interface tem. */
class SlateWindow {
  canReopen = true;
  #key;
  #photos = Promise.resolve();

  constructor({ controles, barra, lista, foto, cheia }, key) {
    this.controls = controles;
    this.ownBar = barra; // a barra do HTML é também a da janela: arrastar move, dois cliques maximizam
    this.startsWithList = lista;
    this.startsFull = cheia;
    this.canPhotograph = foto;
    this.#key = key;
  }

  async #send(tipo, data = {}) {
    const reply = await fetch('/api/janela', {
      method: 'POST',
      headers: { 'X-Slate': '1', 'X-Janela': this.#key },
      body: JSON.stringify({ tipo, ...data }),
    });
    return reply.ok ? reply.json() : {};
  }

  /* devolve o nome da foto, ou vazio: sem foto o pedido segue do mesmo jeito. Uma de cada vez */
  photograph(box) {
    const late = () => new Promise(resolve => setTimeout(resolve, 700, {})); // conta de quando chega a vez dela
    const area = [box.x, box.y, box.width, box.height].map(Math.round);
    this.#photos = this.#photos
      .then(() => Promise.race([this.#send('foto', { area }), late()]))
      .then(
        ({ foto }) => foto || '',
        () => '',
      );
    return this.#photos;
  }

  notify(page, texto) {
    this.#send('aviso', { id: page.id, titulo: page.title, texto });
  }
  reopen(id) {
    this.#send('reabrir', { id });
  }
  rememberList(aberta) {
    this.#send('lista', { aberta });
  }
  openLink(url) {
    this.#send('link', { url });
  }
  drag() {
    this.#send('arrastar');
  }
  control(name) {
    this.#send(name);
  }
  async isFull() {
    return (await this.#send('tela')).cheia;
  }
  toggleFullscreen() {
    this.#send('cheia');
  }
}

const about = JSON.parse(document.documentElement.dataset.slate || '{}');
export const host = about.janela ? new SlateWindow(about.janela, about.chave) : new Browser();
