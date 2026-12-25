/* Onde a interface está rodando. Os dois adaptadores têm os mesmos métodos: quem usa não pergunta qual é. */
class Browser {
  controls = null;
  startsWithList = true;
  canPhotograph = false;
  canReopen = false;

  photograph() {
    return Promise.resolve('');
  }
  photographed() {}
  notify() {}
  reopen() {}
  rememberList() {}
  overBar() {}
  control() {}
  toggleFullscreen() {
    return document.fullscreenElement ? document.exitFullscreen() : document.documentElement.requestFullscreen();
  }
}

/* A janela GTK: manda recados por um atributo do documento, que o mundo isolado dela lê e repassa. */
class GtkWindow {
  canPhotograph = true;
  canReopen = true;
  #waiting = null;
  #queue = Promise.resolve();
  #timer = 0;
  #over = false;

  constructor({ controles, lista }) {
    this.controls = controles;
    this.startsWithList = lista;
  }

  #send(tipo, data = {}) {
    document.documentElement.dataset.recado = JSON.stringify({ tipo, ...data });
    document.dispatchEvent(new Event('janela'));
  }

  /* devolve o nome da foto, ou vazio: sem foto o pedido segue do mesmo jeito. Uma de cada vez */
  photograph(box) {
    this.#queue = this.#queue.then(() => this.#shoot(box));
    return this.#queue;
  }
  #shoot(box) {
    return new Promise(resolve => {
      this.#waiting = resolve;
      this.#timer = setTimeout(() => this.photographed(''), 700);
      this.#send('foto', { area: [box.x, box.y, box.width, box.height].map(Math.round) });
    });
  }

  photographed(name) {
    clearTimeout(this.#timer);
    this.#waiting?.(name);
    this.#waiting = null;
  }

  overBar(dentro) {
    if (dentro === this.#over) return;
    this.#over = dentro;
    this.#send('barra', { dentro });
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
  control(name) {
    this.#send(name);
  }
  toggleFullscreen() {
    this.#send('cheia');
  }
}

const about = document.documentElement.dataset.janela;
export const host = about ? new GtkWindow(JSON.parse(about)) : new Browser();
