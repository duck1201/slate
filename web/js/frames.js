/* As páginas na tela. Cada uma roda isolada num quadro, e só dá para falar com ela por mensagem:
   este módulo é o único que sabe disso. Quem precisa ouvir registra com onMessage(tipo, função). */
import { $, make, move, calm } from './dom.js';
import { state, onRender } from './state.js';

const FIELDS_AND_SCROLL = 'tudo';
const wanted = { slot: '', 'old-slot': '' },
  turns = { slot: 0, 'old-slot': 0 };
const reveals = new WeakMap(),
  answers = new Map(),
  handlers = new Map(),
  arrivals = [];

export const shown = slot => $(slot).querySelector('iframe:not(.loading, .leaving)');
export const tellFrame = (frame, data) => frame?.contentWindow?.postMessage({ slate: data }, '*');
/* o quadro com que a pessoa está lidando: a página, ou a opção vista de perto no lugar dela */
let front = null;
export const setFront = frame => {
  front = frame;
};
export const mainFrame = () => (front?.isConnected ? front : shown('slot'));
export const tellPage = data => tellFrame(mainFrame(), data);
export const onMessage = (type, handler) => handlers.set(type, handler);
/* uma página nova assumiu a tela principal: quem tinha algo desenhado nela refaz */
export const onArrival = handler => arrivals.push(handler);

export function askFrame(frame, data, reply) {
  return new Promise(resolve => {
    if (!frame) return resolve(null);
    const done = value => {
      answers.delete(frame);
      clearTimeout(timer);
      resolve(value);
    };
    const timer = setTimeout(done, 300, null); // página sem ponte ou travada não segura a troca
    answers.set(frame, { reply, done });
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
    if (reveal) reveal();
    else if (frame === mainFrame()) arrivals.forEach(handler => handler()); // uma opção que acabou de carregar
    return;
  }
  const waiting = answers.get(frame);
  if (waiting?.reply === data.tipo) return waiting.done(data);
  handlers.get(data.tipo)?.(data, frame, frame === mainFrame());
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

const parse = url => {
  const [, , id, number] = url.split('/');
  return { id, number: Number(number) };
};
/* página nova sobe; versão vem do lado em que ela fica na linha do tempo; atualização só dissolve */
function entrance(before, after, live) {
  if (live || (before.id === after.id && before.number === after.number)) return { opacity: 0 };
  if (before.id !== after.id) return { opacity: 0, transform: 'translateY(14px)' };
  return { opacity: 0, transform: 'translateX(' + (after.number > before.number ? 22 : -22) + 'px)' };
}

/* a nova só aparece depois de montada, sem piscar. keep: 'rolagem' ou 'tudo' (rolagem e campos) */
async function show(slot, url, { force, keep } = {}) {
  if (url === wanted[slot] && !force) return;
  const before = parse(wanted[slot]),
    after = parse(url);
  wanted[slot] = url;
  const turn = ++turns[slot],
    kept = keep && (await askFrame(shown(slot), { tipo: 'estado?' }, 'estado'));
  if (turn !== turns[slot]) return;
  $(slot)
    .querySelectorAll('.loading')
    .forEach(frame => frame.remove());
  const frame = make('iframe', { className: 'loading', title: 'Conteúdo da página' });
  let revealed = false;
  const slow = setTimeout(() => {
    if (turn === turns[slot]) $('busy').hidden = false;
  }, 300);
  const reveal = async () => {
    if (revealed) return;
    revealed = true;
    clearTimeout(slow);
    if (turn === turns[slot]) $('busy').hidden = true;
    if (kept)
      await askFrame(
        frame,
        { ...kept, tipo: 'restaurar', campos: keep === FIELDS_AND_SCROLL ? kept.campos : [] },
        'restaurado',
      );
    if (!frame.isConnected) return;
    frame.className = '';
    const others = [...$(slot).querySelectorAll('iframe')].filter(other => other !== frame);
    for (const other of others) {
      other.className = 'leaving'; // some depressa, para as duas não ficarem sobrepostas
      if (!calm.matches && keep !== FIELDS_AND_SCROLL)
        other.animate([{ opacity: 1 }, { opacity: 0 }], { duration: 90, easing: 'ease-out', fill: 'forwards' });
    }
    const motion = move(frame, entrance(before, after, keep === FIELDS_AND_SCROLL), 220),
      drop = () => others.forEach(other => other.remove());
    if (motion) {
      motion.onfinish = motion.oncancel = drop;
      setTimeout(drop, 400);
    } else drop();
    tellFrame(frame, { tipo: 'sincronizar', ligado: state.comparing !== null });
    if (slot === 'slot') arrivals.forEach(handler => handler());
  };
  frame.allow = 'fullscreen';
  frame.dataset.page = after.id;
  reveals.set(frame, reveal); // a ponte avisa antes do load, que espera imagens
  frame.onload = () => setTimeout(reveal, 500); // reserva: quem manda é o "pronto", que vem com a ponte já ouvindo
  setTimeout(reveal, 1500);
  frame.src = url;
  $(slot).append(frame);
}
function clear(slot) {
  wanted[slot] = '';
  turns[slot]++;
  $(slot)
    .querySelectorAll('iframe')
    .forEach(frame => frame.remove());
}
export function reload(keep = 'rolagem') {
  for (const slot of Object.keys(wanted)) if (wanted[slot]) show(slot, wanted[slot], { force: true, keep });
}

onRender((page, keep) => {
  if (!page) {
    clear('slot');
    clear('old-slot');
    return;
  }
  const duo = state.comparing !== null;
  if (duo !== $('stage').classList.contains('duo')) {
    move($('slot'), { opacity: 0.6, transform: 'translateX(' + (duo ? 24 : -24) + 'px)' });
    if (duo) requestAnimationFrame(() => move($('old-slot'), { opacity: 0, transform: 'translateX(-24px)' }));
  }
  $('stage').classList.toggle('duo', duo);
  $('old-slot').hidden = $('slot').firstElementChild.hidden = !duo;
  $('old-slot').firstElementChild.textContent = 'v' + state.comparing;
  $('slot').firstElementChild.textContent = 'v' + page.live + ' atual';
  show('slot', '/a/' + page.id + '/' + (state.pinned ?? page.live) + '/', { keep });
  if (duo) show('old-slot', '/a/' + page.id + '/' + state.comparing + '/');
  else clear('old-slot');
  for (const slot of Object.keys(wanted)) tellFrame(shown(slot), { tipo: 'sincronizar', ligado: duo });
});
