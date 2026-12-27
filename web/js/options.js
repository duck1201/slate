/* Opções no lugar da página: uma por vez em tamanho real, e as miniaturas ao lado para trocar e comparar. */
import { t } from './textos.js';
import { $, make, move, calm, picture } from './dom.js';
import { act } from './api.js';
import { toast, guard } from './notices.js';
import { state, offering, current, pin, render, leave, onRender } from './state.js';
import { onMessage, setFront, load, appear, arrive, landed, clearOther, retire } from './frames.js';
import { refresh } from './updates.js';
import { askAbout, asking, cancelAsking, startAsking, drawAsk } from './asking/composer.js';

const DESKTOP = 960; // mais estreita que isso, a página viraria versão de celular
let drawn = '',
  near = null, // a letra da opção na tela
  refusing = false, // o pedido é sobre todas: nenhuma serve
  unveil = null; // mostra as opções; só existe enquanto elas esperam a primeira página
const outgoing = new Set(); // ofertas de que a pessoa já saiu, na tela até o que vem depois chegar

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
  toast(t('Opção {letter} virou a versão atual', { letter }), {
    page: page.id,
    label: t('Desfazer'),
    action: guard(async () => {
      await act(page.id, 'restaurar', { versao: page.live });
      await refresh();
    }),
  });
});

function sheet(page, { key }) {
  const frame = make('iframe', { title: t('Opção {name}', { name: key.toUpperCase() }) });
  frame.dataset.page = page.id;
  const box = make('div', { className: 'option' }, frame);
  box.dataset.key = key;
  return box;
}
/* a miniatura é uma imagem: várias páginas vivas ao mesmo tempo pesam, e ninguém mexe nelas ali */
function thumb({ key, note }) {
  const mini = make('span', { className: 'mini' });
  mini.dataset.letter = key.toUpperCase();
  const button = make(
    'button',
    { className: 'thumb', title: note, onclick: () => look(key) },
    mini,
    make('span', { className: 'name' }, make('b', {}, key.toUpperCase()), make('span', {}, note)),
  );
  button.dataset.key = key;
  return button;
}
function drawThumbs({ id, options }) {
  for (const { key, capa } of options.items) {
    const mini = each('.thumb[data-key=' + key + '] .mini')[0];
    if (mini.firstChild) continue;
    mini.classList.toggle('coming', capa === false); // null: esta não vai ter imagem, e fica a letra
    if (!capa) continue;
    mini.append(
      picture('/capa/' + id + '/' + options.token + '/' + key, image => {
        mini.classList.remove('coming');
        move(image, { opacity: 0 }, 200, 'ease');
      }),
    );
  }
}

/* cada página é desenhada larga e reduzida, para parecer o que é */
function scale(frame, box, width) {
  if (!box.clientWidth) return;
  const ratio = box.clientWidth / width;
  Object.assign(frame.style, {
    width: width + 'px',
    height: box.clientHeight / ratio + 'px',
    transform: ratio === 1 ? '' : 'scale(' + ratio + ')',
  });
}
const size = box => scale(box.firstChild, box, Math.max(DESKTOP, box.clientWidth));
let resting;
function fit() {
  const unsized = box => !box.firstChild.style.width;
  each('.option')
    .filter(box => box.dataset.key === near || unsized(box))
    .forEach(size);
  clearTimeout(resting); // as escondidas que já têm tamanho esperam o movimento acabar
  resting = setTimeout(() => each('.option:not(.near)').forEach(size), 400);
}

function mark() {
  for (const box of each('.option')) {
    box.classList.toggle('near', box.dataset.key === near);
    box.inert = box.dataset.key !== near;
  }
  for (const button of each('.thumb')) button.setAttribute('aria-pressed', String(button.dataset.key === near));
  setFront(each('.near iframe')[0]);
}
/* cada opção só carrega quando é vista, e fica pronta para a volta. Carregar escondida custaria caro e a deixaria sem
   rolar: o WebKit decide onde a roda do mouse vale quando a página nasce */
function bring(key) {
  const box = each('.option[data-key=' + key + ']')[0],
    frame = box.firstChild;
  const enter = () => {
    if (key !== near || !box.isConnected) return;
    const others = each('.front').filter(other => other !== box);
    box.classList.add('front');
    if (unveil) {
      for (const other of others) other.classList.remove('front');
      return unveil();
    }
    appear(box, () =>
      others.filter(other => other.dataset.key !== near).forEach(other => other.classList.remove('front')),
    );
  };
  if (box.classList.contains('loaded')) return enter();
  if (frame.src) return; // já vem vindo, e entra sozinha
  load(frame, source(current(), key), () => {
    box.classList.add('loaded');
    enter();
    if (key === near) arrive();
  });
}
/* a de antes fica inteira por baixo até a nova terminar de aparecer: nada pisca, e nada muda de tamanho */
function look(key) {
  if (key === near) return;
  if (asking.picking || asking.target) cancelAsking();
  near = key;
  mark();
  each('.near').forEach(size); // pode ter sido escolhida antes de as escondidas acompanharem a janela
  bring(key);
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
  close();
  drawn = page.options.token;
  near = page.options.items[0].key;
  const offer = $('options');
  offer.replaceChildren(
    make('div', { className: 'sheets' }, ...page.options.items.map(item => sheet(page, item))),
    make(
      'aside',
      {},
      make('div', { className: 'thumbs' }, ...page.options.items.map(thumb)),
      make('button', { className: 'act main', onclick: keep }, t('Ficar com esta')),
      make('button', { className: 'act none', onclick: refuse }, t('Nenhuma serve')),
    ),
  );
  offer.hidden = false;
  offer.classList.add('coming');
  mark();
  each('.near')[0].classList.add('front');
  fit();
  unveil = () => {
    unveil = null;
    offer.classList.remove('coming');
    appear(offer, () => {
      if (drawn !== page.options.token) return;
      forget();
      clearOther(page.id);
    });
  };
  bring(near);
}
function close() {
  if (!drawn) return;
  drawn = '';
  near = null;
  setFront(null);
  const old = $('options'),
    next = old.cloneNode(false);
  next.hidden = true;
  next.classList.remove('coming');
  old.removeAttribute('id');
  old.inert = true;
  old.after(next);
  if (unveil)
    retire(old); // nem chegou a aparecer
  else outgoing.add(old);
  unveil = null;
}
function forget() {
  for (const old of outgoing) retire(old);
  outgoing.clear();
}
/* a página chegou por baixo: o que ficou por cima dissolve */
async function dissolve() {
  if (!outgoing.size) return;
  await landed();
  if (drawn) return; // já há outras opções a caminho, e elas mesmas entram por cima
  if (calm.matches) return forget();
  for (const old of outgoing)
    old.animate({ opacity: [1, 0] }, { duration: 200, easing: 'ease', fill: 'forwards' }).onfinish = forget;
}
function refuse() {
  refusing = true;
  startAsking();
  refusing = false;
}

onRender(page => {
  const offer = page?.options,
    showing = offering(page);
  $('choices').hidden = !offer;
  $('choices').textContent = showing ? t('Ver a página') : offer ? t('{n} opções', { n: offer.items.length }) : '';
  $('choices').setAttribute('aria-pressed', String(showing));
  if (showing) {
    open(page);
    drawThumbs(page);
  } else {
    close();
    dissolve();
  }
  drawAsk();
});
askAbout(() => {
  if (!offering(current())) return null;
  const all = items().map(name).join(', '),
    one = items().find(item => item.key === near);
  return refusing || !one
    ? { nome: t('As opções'), contexto: t('Vendo as opções {all}', { all }), apontavel: false }
    : {
        nome: t('Opção {name}', { name: name(one) }),
        botao: t('Ajustar esta'),
        contexto: t('Vendo a opção {name}, entre {all}', { name: name(one), all }),
        opcao: near,
        apontavel: true,
      };
});

new ResizeObserver(fit).observe($('stage'));
$('choices').onclick = () => {
  const { token } = current().options;
  if (!state.later.delete(token)) state.later.add(token);
  if (state.pinned !== null || state.comparing !== null) pin(current().live);
  else render();
};
