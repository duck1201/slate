/* Opções no lugar da página: uma por vez em tamanho real, e as miniaturas ao lado para trocar e comparar. */
import { $, make, move } from './dom.js';
import { act } from './api.js';
import { toast, guard } from './notices.js';
import { state, current, pin, render, leave, onRender } from './state.js';
import { onMessage, setFront } from './frames.js';
import { refresh } from './updates.js';
import { askAbout, asking, cancelAsking, startAsking, drawAsk } from './asking/composer.js';

const DESKTOP = 960, // mais estreita que isso, a página viraria versão de celular
  MINI = 1280; // a miniatura mostra a página como numa janela desta largura
const later = new Set();
let drawn = '',
  near = null, // a letra da opção na tela
  refusing = false; // o pedido é sobre todas: nenhuma serve

const visible = page =>
  Boolean(page?.options) && !later.has(page.options.token) && state.pinned === null && state.comparing === null;
const items = () => current().options.items;
const name = ({ key, note }) => key.toUpperCase() + (note ? ' (' + note + ')' : '');
const each = selector => [...$('options').querySelectorAll(selector)];
const source = (page, key) => '/a/' + page.id + '/' + key + '/';

const keep = guard(async event => {
  const button = event.currentTarget,
    page = current(),
    letter = near.toUpperCase();
  button.disabled = true;
  try {
    await act(page.id, 'escolher', { opcao: near });
  } finally {
    button.disabled = false;
  }
  await refresh();
  toast('Opção ' + letter + ' virou a versão atual', {
    page: page.id,
    label: 'Desfazer',
    action: guard(async () => {
      await act(page.id, 'restaurar', { versao: page.live });
      await refresh();
    }),
  });
});

function sheet(page, { key }) {
  const frame = make('iframe', { title: 'Opção ' + key.toUpperCase() });
  frame.dataset.page = page.id;
  const box = make('div', { className: 'option' }, frame);
  box.dataset.key = key;
  return box;
}
function thumb({ key, note }) {
  const mini = make('iframe', { tabIndex: -1, title: '' });
  mini.setAttribute('aria-hidden', 'true');
  const button = make(
    'button',
    { className: 'thumb', title: note, onclick: () => look(key) },
    make('span', { className: 'mini' }, mini),
    make('span', { className: 'name' }, make('b', {}, key.toUpperCase()), make('span', {}, note)),
  );
  button.dataset.key = key;
  return button;
}
/* a que está na tela carrega primeiro; as outras e as miniaturas vêm depois, para não disputar com ela */
function load(page) {
  const frames = each('.option iframe'),
    first = frames.find(frame => frame.parentElement.dataset.key === near);
  first.onload = () => {
    first.onload = null;
    for (const frame of frames) if (frame !== first) frame.src = source(page, frame.parentElement.dataset.key);
    for (const button of each('.thumb'))
      button.querySelector('iframe').src = source(page, button.dataset.key) + '~limpa';
  };
  first.src = source(page, near);
}

/* cada página é desenhada larga e reduzida, para parecer o que é */
function scale(frame, box, width) {
  if (!box.clientWidth) return;
  const ratio = box.clientWidth / width;
  Object.assign(frame.style, {
    width: width + 'px',
    height: box.clientHeight / ratio + 'px',
    transform: 'scale(' + ratio + ')',
  });
}
let resting;
function fit() {
  const size = box => scale(box.firstChild, box, Math.max(DESKTOP, box.clientWidth));
  each('.near').forEach(size);
  clearTimeout(resting); // as escondidas esperam o movimento acabar
  resting = setTimeout(() => each('.option:not(.near)').forEach(size), 400);
  for (const box of each('.mini')) scale(box.firstChild, box, MINI);
}

function mark() {
  for (const box of each('.option')) {
    box.classList.toggle('near', box.dataset.key === near);
    box.inert = box.dataset.key !== near;
  }
  for (const button of each('.thumb')) button.setAttribute('aria-pressed', String(button.dataset.key === near));
  setFront(each('.near iframe')[0]);
}
/* a nova aparece por cima da antiga, que só sai depois: nada pisca, e nada muda de tamanho */
function look(key) {
  if (key === near) return;
  if (asking.picking || asking.target) cancelAsking();
  for (const box of each('.option')) box.classList.toggle('leaving', box.dataset.key === near);
  near = key;
  mark();
  const box = each('.near')[0],
    motion = move(box, { opacity: 0 }, 140),
    done = () => each('.leaving').forEach(old => old.classList.remove('leaving'));
  if (motion) motion.onfinish = done;
  else done();
}
/* devolve se havia o que fazer, para a tecla não ser engolida à toa */
export function stepOption(by) {
  if (!drawn || asking.picking || asking.target) return false;
  const keys = items().map(item => item.key);
  look(keys.at((keys.indexOf(near) + by) % keys.length));
  return true;
}
const KEYS = { ArrowLeft: -1, ArrowRight: 1 };
onMessage('tecla', (data, frame) => {
  if ($('options').contains(frame) && Object.hasOwn(KEYS, data.tecla)) stepOption(KEYS[data.tecla]);
});

function open(page) {
  if (drawn === page.options.token) return;
  leave();
  drawn = page.options.token;
  near = page.options.items[0].key;
  $('options').replaceChildren(
    make('div', { className: 'sheets' }, ...page.options.items.map(item => sheet(page, item))),
    make(
      'aside',
      {},
      make('div', { className: 'thumbs' }, ...page.options.items.map(thumb)),
      make('button', { className: 'act main', onclick: keep }, 'Ficar com esta'),
      make('button', { className: 'act none', onclick: refuse }, 'Nenhuma serve'),
    ),
  );
  $('options').hidden = false;
  mark();
  fit();
  load(page);
  move($('options'), { opacity: 0 }, 180);
}
function close() {
  if (!drawn) return;
  drawn = '';
  near = null;
  setFront(null);
  $('options').hidden = true;
  $('options').replaceChildren();
}
function refuse() {
  refusing = true;
  startAsking();
  refusing = false;
}

onRender(page => {
  const offer = page?.options,
    showing = visible(page);
  $('choices').hidden = !offer;
  $('choices').textContent = showing ? 'Ver a página' : offer ? offer.items.length + ' opções' : '';
  $('choices').setAttribute('aria-pressed', String(showing));
  if (showing) open(page);
  else close();
  drawAsk();
});
askAbout(() => {
  if (!visible(current())) return null;
  const all = items().map(name).join(', '),
    one = items().find(item => item.key === near);
  return refusing || !one
    ? { nome: 'As opções', contexto: 'Vendo as opções ' + all, apontavel: false }
    : {
        nome: 'Opção ' + name(one),
        botao: 'Ajustar esta',
        contexto: 'Vendo a opção ' + name(one) + ', entre ' + all,
        opcao: near,
        apontavel: true,
      };
});

new ResizeObserver(fit).observe($('options'));
$('choices').onclick = () => {
  const { token } = current().options;
  if (!later.delete(token)) later.add(token);
  if (state.pinned !== null || state.comparing !== null) pin(current().live);
  else render();
};
