/* Opções lado a lado, no lugar da página, até a pessoa ficar com uma ou deixar para depois. */
import { $, make, calm, EASE } from './dom.js';
import { act } from './api.js';
import { toast, guard } from './notices.js';
import { state, current, pin, render, leave, onRender } from './state.js';
import { refresh } from './updates.js';
import { askAbout } from './asking/composer.js';

const DESKTOP = 960; // mais estreita que isso, a página viraria versão de celular
const later = new Set();
let drawn = '';

const visible = page =>
  Boolean(page?.options) && !later.has(page.options.token) && state.pinned === null && state.comparing === null;

function card(page, { key, note }) {
  const letter = key.toUpperCase(),
    frame = make('iframe', { title: 'Opção ' + letter, src: '/a/' + page.id + '/' + key + '/' });
  frame.dataset.page = page.id;
  const grow = make('button', { className: 'act' }, 'Ampliar'),
    keep = make('button', { className: 'act main' }, 'Ficar com esta');
  const box = make(
    'div',
    { className: 'option' },
    make('header', {}, make('b', {}, letter), make('span', { title: note }, note), grow, keep),
    make('div', { className: 'view' }, frame),
  );
  grow.onclick = () => {
    const big = box.classList.toggle('big');
    $('options').classList.toggle('one', big);
    grow.textContent = big ? 'Ver todas' : 'Ampliar';
    fit();
  };
  keep.onclick = guard(async () => {
    keep.disabled = true;
    try {
      await act(page.id, 'escolher', { opcao: key });
    } finally {
      keep.disabled = false;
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
  return box;
}

/* cada página é desenhada larga e reduzida, para parecer o que é */
function fit() {
  for (const box of $('options').querySelectorAll('.view')) {
    if (!box.clientWidth) continue;
    const width = Math.max(DESKTOP, box.clientWidth),
      scale = box.clientWidth / width;
    Object.assign(box.firstChild.style, {
      width: width + 'px',
      height: box.clientHeight / scale + 'px',
      transform: 'scale(' + scale + ')',
    });
  }
}

function open(page) {
  if (drawn === page.options.token) return;
  drawn = page.options.token;
  leave();
  $('options').className = '';
  $('options').replaceChildren(...page.options.items.map(item => card(page, item)));
  $('options').hidden = false;
  fit();
  if (!calm.matches)
    [...$('options').children].forEach((box, place) =>
      box.animate(
        [
          { opacity: 0, transform: 'translateY(12px)' },
          { opacity: 1, transform: 'none' },
        ],
        { duration: 220, delay: place * 45, easing: EASE, fill: 'backwards' },
      ),
    );
}
function close() {
  if (!drawn) return;
  drawn = '';
  $('options').hidden = true;
  $('options').replaceChildren();
}

onRender(page => {
  const offer = page?.options,
    showing = visible(page);
  $('choices').hidden = !offer;
  $('choices').textContent = showing ? 'Ver a página' : offer ? offer.items.length + ' opções' : '';
  $('choices').setAttribute('aria-pressed', String(showing));
  $('ask').querySelector('span').textContent = showing ? 'Nenhuma serve' : 'Pedir mudança';
  if (showing) open(page);
  else close();
});
askAbout(() =>
  visible(current())
    ? 'Vendo as opções ' +
      current()
        .options.items.map(({ key, note }) => key.toUpperCase() + (note ? ' (' + note + ')' : ''))
        .join(', ')
    : '',
);

new ResizeObserver(fit).observe($('options'));
$('choices').onclick = () => {
  const { token } = current().options;
  if (!later.delete(token)) later.add(token);
  if (state.pinned !== null || state.comparing !== null) pin(current().live);
  else render();
};
