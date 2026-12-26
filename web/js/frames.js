/* As páginas na tela. Cada uma roda isolada num quadro, e só dá para falar com ela por mensagem:
   este módulo é o único que sabe disso. Quem precisa ouvir registra com onMessage(tipo, função). */
import { t } from './textos.js';
import { $, make, move } from './dom.js';
import { state, offering, find, onRender } from './state.js';

const FIELDS_AND_SCROLL = 'tudo';
const wanted = { slot: '', 'old-slot': '' },
  turns = { slot: 0, 'old-slot': 0 };
const reveals = new WeakMap(),
  answers = new Set(), // perguntas feitas a uma página, que pode ter mais de uma esperando
  handlers = new Map(),
  arrivals = [];

export const shown = slot => $(slot).querySelector('iframe:not(.loading, .leaving, .gone, .kept)');
export const tellFrame = (frame, data) => frame?.contentWindow?.postMessage({ slate: data }, '*');
/* o quadro com que a pessoa está lidando: a página, ou a opção vista de perto no lugar dela */
let front = null;
export const setFront = frame => {
  front = frame;
};
export const mainFrame = () => (front?.isConnected ? front : shown('slot'));
export const tellPage = data => tellFrame(mainFrame(), data);
export const onMessage = (type, handler) => handlers.set(type, handler);
/* uma página nova assumiu a tela principal, ou a opção vista acabou de carregar: quem tinha algo desenhado nela refaz */
export const onArrival = handler => arrivals.push(handler);

export function askFrame(frame, data, reply, patience = 300) {
  return new Promise(resolve => {
    if (!frame) return resolve(null);
    const asked = { frame, reply, done };
    function done(value) {
      answers.delete(asked);
      clearTimeout(timer);
      resolve(value);
    }
    const timer = setTimeout(done, patience, null); // página sem ponte ou travada não segura a troca
    answers.add(asked);
    tellFrame(frame, data);
  });
}

/* a página não é confiável: só quadros nossos são ouvidos, e cada ouvinte confere se pediu aquilo */
addEventListener('message', event => {
  const data = event.data?.slate;
  if (!data || typeof data !== 'object') return;
  const frame = [...$('stage').querySelectorAll('iframe')].find(item => item.contentWindow === event.source);
  if (!frame) return;
  if (data.tipo === 'pronto') {
    const reveal = reveals.get(frame);
    if (reveal) reveal(typeof data.fundo === 'string' ? data.fundo : '');
    arrived(frame, 'pronto');
    return;
  }
  const waiting = [...answers].find(one => one.frame === frame && one.reply === data.tipo);
  if (waiting) return waiting.done(data);
  handlers.get(data.tipo)?.(data, frame, frame === mainFrame());
});

/* a página isolada pede, e a janela marca o passo: um quadro dela para cada pedido (web/ponte/pace.js) */
const paced = new Set();
onMessage('quadro?', (_, frame) => {
  if (!paced.size)
    requestAnimationFrame(() => {
      const now = [...paced];
      paced.clear();
      for (const one of now) tellFrame(one, { tipo: 'quadro' });
    });
  paced.add(frame);
});

/* algo por cima do quadro recebeu a roda do mouse: quem rola é o que está embaixo */
export const frameAt = event =>
  document.elementsFromPoint(event.clientX, event.clientY).find(item => item.localName === 'iframe');
export function rollUnder(event) {
  event.preventDefault();
  const frame = frameAt(event);
  if (!frame) return;
  const box = frame.getBoundingClientRect(),
    zoom = frame.offsetWidth / box.width;
  tellFrame(frame, {
    tipo: 'rolar-por',
    x: (event.clientX - box.left) * zoom,
    y: (event.clientY - box.top) * zoom,
    dx: event.deltaX,
    dy: event.deltaY,
  });
}
onMessage('rolou', (data, frame) => {
  if (state.comparing !== null)
    tellFrame(shown(frame.parentElement.id === 'slot' ? 'old-slot' : 'slot'), {
      tipo: 'rolar',
      parte: Number(data.parte) || 0,
    });
});

const SLOW = 200, // antes disso a espera nem se nota
  PATIENCE = 4000, // página que nunca avisa que está pronta aparece assim mesmo
  FADE = 200;
const late = new Set();
const drawBusy = () =>
  $('busy').classList.toggle(
    'on',
    [...late].some(frame => frame.isConnected && !frame.closest('.gone')),
  );

/* tira um quadro, ou algo com quadros dentro, sem cancelar o que ainda carrega. Cancelar no meio derruba o processo de
   rede do WebKit (CVE-2025-12105 da libsoup), e nenhuma página abre até ele voltar. Some da vista já; do documento, depois */
const pending = new WeakMap(), // quadro: sinais que faltam para ele ter carregado tudo
  gone = new Set();
const framesIn = node => (node.localName === 'iframe' ? [node] : [...node.querySelectorAll('iframe')]);
const stillLoads = node => framesIn(node).some(frame => pending.get(frame)?.size);
function bury(node) {
  gone.delete(node);
  node.remove();
}
export function retire(node) {
  if (gone.has(node)) return;
  if (!stillLoads(node)) return node.remove();
  gone.add(node);
  node.classList.add('gone');
  drawBusy();
  setTimeout(bury, PATIENCE, node);
}
function arrived(frame, sign) {
  pending.get(frame)?.delete(sign);
  for (const node of gone) if (!stillLoads(node)) bury(node);
}

/* carrega a página num quadro e chama ready uma vez, quando ela já está montada */
export function load(frame, url, ready) {
  let done = false;
  const slow = setTimeout(() => {
    late.add(frame);
    drawBusy();
  }, SLOW);
  const reveal = ground => {
    if (done) return;
    done = true;
    clearTimeout(slow);
    late.delete(frame);
    drawBusy();
    if (ground) frame.style.backgroundColor = ground; // a cor da própria página: sem clarão branco antes do desenho
    if (frame.isConnected && !frame.closest('.gone')) ready();
  };
  reveals.set(frame, reveal); // a ponte avisa antes do load, que espera imagens
  pending.set(frame, new Set(['load', 'pronto'])); // a ponte chega por import(), que o load não espera
  frame.onload = () => {
    setTimeout(reveal, 500); // reserva: quem manda é o "pronto", que vem com a ponte já ouvindo
    arrived(frame, 'load');
  };
  setTimeout(reveal, PATIENCE);
  frame.src = url;
}
export const arrive = () => arrivals.forEach(handler => handler());
/* aparece por cima do que está lá, que só sai depois: o fundo nunca fica à mostra no meio da troca */
export function appear(node, done) {
  const motion = move(node, { opacity: 0 }, FADE, 'ease');
  if (!motion) return done();
  const spare = setTimeout(done, FADE * 2);
  motion.onfinish = () => {
    clearTimeout(spare);
    done();
  };
}

/* as últimas páginas vistas ficam prontas, paradas e escondidas: voltar a uma delas não carrega nada, e ela está como foi
   deixada. Só a versão atual fica */
const MOST_KEPT = 3;
const kept = [];
const addressOf = page => '/a/' + page.id + '/' + page.live + '/';
const isCurrent = frame => {
  const page = find(frame.dataset.page);
  return Boolean(page) && frame.getAttribute('src') === addressOf(page);
};
function putAway(frame) {
  if (frame.getAttribute('src') === wanted.slot || !isCurrent(frame) || stillLoads(frame)) return retire(frame);
  if (document.activeElement === frame) frame.blur(); // o teclado não pode ir para quem ninguém vê
  /* parada no tamanho em que estava: refazer o desenho dela a cada mudança da janela seria gasto à toa */
  Object.assign(frame.style, { width: frame.offsetWidth + 'px', height: frame.offsetHeight + 'px' });
  frame.className = 'kept';
  frame.tabIndex = -1;
  frame.ariaHidden = 'true';
  tellFrame(frame, { tipo: 'dormir' });
  kept.push(frame);
  if (kept.length > MOST_KEPT) retire(kept.shift());
}
function takeBack(url) {
  const place = kept.findIndex(frame => frame.getAttribute('src') === url);
  if (place < 0) return null;
  const [frame] = kept.splice(place, 1);
  Object.assign(frame.style, { width: '', height: '' });
  frame.removeAttribute('tabindex');
  frame.ariaHidden = null;
  tellFrame(frame, { tipo: 'acordar' });
  return frame;
}
function dropOutdated() {
  for (const frame of kept.filter(one => !isCurrent(one))) {
    kept.splice(kept.indexOf(frame), 1);
    retire(frame);
  }
}

/* cumprida quando a página pedida por último já está na tela */
let landing = Promise.resolve(),
  land = () => {};
export const landed = () => landing;
function takeOff() {
  const earlier = land;
  landing = new Promise(resolve => {
    land = () => {
      resolve();
      earlier();
      land = () => {};
    };
  });
}

/* a nova só aparece depois de montada. keep: 'rolagem' ou 'tudo' (rolagem e campos). still: algo por cima já faz a passagem */
async function show(slot, url, { force, keep, still } = {}) {
  if (url === wanted[slot] && !force) return;
  wanted[slot] = url;
  if (slot === 'slot') takeOff();
  const turn = ++turns[slot],
    left = keep && (await askFrame(shown(slot), { tipo: 'estado?' }, 'estado'));
  if (turn !== turns[slot]) return;
  $(slot).querySelectorAll('.loading').forEach(retire);
  const back = slot === 'slot' && !force ? takeBack(url) : null,
    frame = back ?? make('iframe', { className: 'loading', title: t('Conteúdo da página') });
  const ready = async () => {
    if (left)
      await askFrame(
        frame,
        { ...left, tipo: 'restaurar', campos: keep === FIELDS_AND_SCROLL ? left.campos : [] },
        'restaurado',
      );
    if (!frame.isConnected || gone.has(frame)) return;
    const others = [...$(slot).querySelectorAll('iframe:not(.gone, .kept)')].filter(other => other !== frame),
      away = slot === 'slot' ? putAway : retire,
      drop = () => others.filter(other => other.className === 'leaving').forEach(away); // uma delas pode já ter voltado
    for (const other of others) other.className = 'leaving';
    frame.className = '';
    if (still) drop();
    else appear(frame, drop);
    tellFrame(frame, { tipo: 'sincronizar', ligado: state.comparing !== null });
    if (slot === 'slot') {
      land();
      arrive();
    }
  };
  if (back) return ready();
  frame.allow = 'fullscreen';
  frame.dataset.page = pageOf(url);
  load(frame, url, ready);
  $(slot).append(frame);
}
const pageOf = url => url.split('/')[2];
function clear(slot) {
  wanted[slot] = '';
  turns[slot]++;
  $(slot).querySelectorAll('iframe').forEach(retire);
  if (slot !== 'slot') return;
  kept.length = 0;
  land();
}
/* com as opções já por cima, uma página que não é a delas não tem por que continuar viva embaixo */
export function clearOther(id) {
  if (!wanted.slot || pageOf(wanted.slot) === id) return;
  wanted.slot = '';
  turns.slot++;
  $('slot').querySelectorAll('iframe:not(.gone, .kept)').forEach(putAway);
  land();
}
export function reload(keep = 'rolagem') {
  for (const slot of Object.keys(wanted)) if (wanted[slot]) show(slot, wanted[slot], { force: true, keep });
}

let covered = false; // as opções estão no lugar da página
onRender((page, keep) => {
  const lifted = covered;
  covered = offering(page);
  if (!page) {
    clear('slot');
    clear('old-slot');
    return;
  }
  dropOutdated();
  const duo = state.comparing !== null;
  if (duo !== $('stage').classList.contains('duo')) {
    move($('slot'), { opacity: 0.6, transform: 'translateX(' + (duo ? 24 : -24) + 'px)' });
    if (duo) requestAnimationFrame(() => move($('old-slot'), { opacity: 0, transform: 'translateX(-24px)' }));
  }
  $('stage').classList.toggle('duo', duo);
  $('old-slot').hidden = $('slot').firstElementChild.hidden = !duo;
  $('old-slot').firstElementChild.textContent = 'v' + state.comparing;
  $('slot').firstElementChild.textContent = t('v{live} atual', { live: page.live });
  if (!covered) show('slot', addressOf({ id: page.id, live: state.pinned ?? page.live }), { keep, still: lifted });
  if (duo) show('old-slot', '/a/' + page.id + '/' + state.comparing + '/');
  else clear('old-slot');
  for (const slot of Object.keys(wanted)) tellFrame(shown(slot), { tipo: 'sincronizar', ligado: duo });
});
