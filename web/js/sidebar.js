/* A lista de páginas, a busca e a lixeira. */
import { t } from './textos.js';
import { $, make, icon, plain, move, narrow } from './dom.js';
import { age } from './time.js';
import { host } from './host.js';
import { read, act } from './api.js';
import { toast, guard } from './notices.js';
import { state, seen, current, currentId, pin, onRender } from './state.js';
import { openMenu, closeMenu, menuInside } from './menus.js';
import { pageMenu } from './actions.js';
import { visit } from './updates.js';
import { asked } from './asking/requests.js';

const LIMIT = 80;
const GLIDE = 'cubic-bezier(.4, 0, .2, 1)'; // sai devagar e chega devagar
let drawn = '',
  lastQuery = '',
  whole = false,
  peeking = false;

/* a lista se refaz a cada mudança; a imagem é sempre a mesma, senão piscaria */
const pictures = new Map();
function picture(page) {
  const src = '/capa/' + page.id + '/' + page.live;
  let image = pictures.get(page.id);
  if (image?.getAttribute('src') !== src) {
    image = make('img', { src, alt: '' });
    image.onload = () => move(image, { opacity: 0 }, 200, 'ease');
    pictures.set(page.id, image);
  }
  return image;
}
/* a cara da página e, no canto, se há sessão esperando por ela */
function cover(page) {
  const box = make('div', { className: 'cover', title: page.ouvindo ? t('Sessão esperando') : '' });
  box.append(page.capa ? picture(page) : icon('page'));
  if (page.ouvindo) box.append(make('i', { className: 'live' }));
  return box;
}
const openOf = page => asked(page).filter(item => item.estado !== 'feito').length;
/* o que pede a atenção da pessoa: a pergunta, senão quantos pedidos ainda estão abertos */
function signal(page) {
  if (page.question) return make('b', { className: 'asks' }, t('Pergunta'));
  const open = openOf(page);
  return open
    ? make('b', { title: open > 1 ? t('{n} pedidos abertos', { n: open }) : t('1 pedido aberto') }, String(open))
    : '';
}

const row = page => {
  const when = age(page.updated),
    isCurrent = page.id === currentId(),
    isNew = !isCurrent && seen.get(page.id) !== page.live;
  const info = page.project
    ? [make('i', {}, page.project), make('i', {}, ' · ' + when.short)]
    : [make('i', {}, when.short)];
  const link = make(
    'a',
    { href: '#' + page.id, title: page.title, className: isNew ? 'new' : '' },
    cover(page),
    make('div', { className: 'text' }, make('span', {}, page.title), make('small', {}, ...info, signal(page))),
  );
  if (isCurrent) link.setAttribute('aria-current', 'page');
  if (isNew) link.setAttribute('aria-label', t('{title}, novidade', { title: page.title }));
  link.onclick = event => {
    event.preventDefault();
    choose(page.id);
  };
  const more = make(
    'button',
    { className: 'icon', onclick: event => openMenu(more, pageMenu(page, more), event) },
    icon('more'),
  );
  more.setAttribute('aria-label', t('Ações de {title}', { title: page.title }));
  more.setAttribute('aria-haspopup', 'menu');
  return make(
    'li',
    {
      oncontextmenu: event => {
        closeMenu();
        openMenu(more, pageMenu(page, more), event);
      },
    },
    link,
    more,
  );
};

/* o destaque desliza até a escolhida, e quem mudou de lugar vai até ele: nada pula */
const here = make('div', { id: 'here' });
const TRAVEL = 40; // com mais linhas que isso, o movimento só atrapalharia
function placesNow() {
  const links = [...$('list').querySelectorAll('a')];
  return {
    rows: new Map(links.map(link => [link.getAttribute('href'), link.offsetParent?.offsetTop])),
    here: here.offsetTop,
  };
}
function placeHere() {
  const chosen = $('list').querySelector('[aria-current]');
  here.hidden = !chosen;
  if (chosen) {
    here.style.top = chosen.parentElement.offsetTop + 'px';
    here.style.height = chosen.parentElement.offsetHeight + 'px';
  }
  return chosen;
}
/* na primeira vez a lista ainda nem apareceu, e um título pode mudar de linha com a janela */
new ResizeObserver(placeHere).observe($('list'));
function settle(before) {
  const links = [...$('list').querySelectorAll('a')],
    chosen = placeHere();
  if (!before?.rows.size || links.length > TRAVEL) return;
  const from = distance => ({ transform: 'translateY(' + distance + 'px)', opacity: 1 });
  if (chosen && before.here && before.here !== here.offsetTop)
    move(here, from(before.here - here.offsetTop), 240, GLIDE);
  for (const link of links) {
    const old = before.rows.get(link.getAttribute('href')),
      now = link.parentElement.offsetTop;
    if (old === undefined) move(link.parentElement, { opacity: 0 }, 240);
    else if (old !== now) move(link.parentElement, from(old - now), 240, GLIDE);
  }
}

function draw() {
  const query = $('search').value.trim(),
    wanted = plain(query);
  const found = state.pages.filter(page => plain(page.title + ' ' + (page.project || '')).includes(wanted));
  const visible = query || whole ? found : found.slice(0, LIMIT);
  /* redesenhar custa e tira o foco: só quando algo que aparece mudou */
  const key = JSON.stringify([
    query,
    currentId(),
    found.length,
    new Date().toDateString(),
    visible.map(page => [
      page.question?.token,
      page.ouvindo,
      page.capa,
      openOf(page),
      page.id,
      page.live,
      page.title,
      page.project,
      page.updated,
      seen.get(page.id) === page.live,
    ]),
  ]);
  if (key === drawn) return;
  const before = drawn && query === lastQuery ? placesNow() : null;
  drawn = key;
  lastQuery = query;
  const focused = document.activeElement?.closest?.('#list a')?.getAttribute('href');
  if (menuInside('#list')) closeMenu();
  const groups = Object.groupBy(visible, page => age(page.updated).group);
  $('list').replaceChildren(
    here,
    ...Object.entries(groups).flatMap(([name, pages]) => [make('h2', {}, name), make('ul', {}, ...pages.map(row))]),
  );
  if (visible.length < found.length)
    $('list').append(
      make(
        'button',
        {
          id: 'list-more',
          onclick: () => {
            whole = true;
            draw();
          },
        },
        t('Mostrar mais {n}', { n: found.length - visible.length }),
      ),
    );
  $('list').hidden = !found.length;
  settle(before);
  $('none').hidden = !state.pages.length || found.length > 0;
  $('none').textContent = t('Nada com “{query}”.', { query });
  if (focused) [...$('list').querySelectorAll('a')].find(link => link.getAttribute('href') === focused)?.focus();
}

function clearSearch() {
  if (!$('search').value) return;
  $('search').value = '';
  draw();
}
function choose(id) {
  clearSearch();
  if (id !== currentId()) location.hash = id;
  else if (state.pinned !== null || state.comparing !== null) pin(current().live);
  if (peeking || narrow.matches) setSide(false);
}

export const sideOpen = () => !document.body.classList.contains('closed');
/* a página muda de largura de uma vez, e o movimento sai de onde cada coisa estava. Ela passa por cima da lista, que
   só recua um pouco; o conteúdo, que se recentraliza, anda metade do que a borda anda */
const SLIDE = 340; // igual em lista.css
function measureSlide() {
  const shell = [$('stage'), $('head')],
    inner = [...$('stage').children].filter(node => node.matches('.slot, #options') && !node.hidden);
  const left = node => node.getBoundingClientRect().left,
    middle = node => left(node) + node.getBoundingClientRect().width / 2;
  const lefts = shell.map(left),
    middles = inner.map(middle);
  return () => {
    for (const node of [...shell, ...inner]) node.getAnimations().forEach(motion => motion.cancel());
    const shift = (node, from) => move(node, { transform: 'translateX(' + from + 'px)', opacity: 1 }, SLIDE, GLIDE);
    const edges = shell.map((node, place) => lefts[place] - left(node)),
      rest = inner.map((node, place) => middles[place] - middle(node) - edges[0]);
    shell.forEach((node, place) => shift(node, edges[place]));
    inner.forEach((node, place) => shift(node, rest[place]));
  };
}
/* peek: aberta só para uma busca, some depois da escolha */
export function setSide(visible, peek = false) {
  const slide = sideOpen() !== visible && state.pages && !narrow.matches ? measureSlide() : null;
  peeking = visible && peek;
  document.body.classList.toggle('closed', !visible);
  $('toggle').setAttribute('aria-expanded', String(visible));
  slide?.();
  if (!peeking && !narrow.matches) host.rememberList(visible);
}
export function search() {
  if (!sideOpen()) setSide(true, true);
  $('search').focus();
  $('search').select();
}
export function step(delta) {
  const next = state.pages[state.pages.findIndex(page => page.id === currentId()) + delta];
  if (next) location.hash = next.id;
}

/* o que foi apagado continua ao alcance depois que o aviso some */
$('trash').onclick = guard(async event => {
  const rows = (await read('lixeira')).map(page =>
    make(
      'li',
      {},
      make('p', {}, page.title, make('small', {}, (page.project ? page.project + ' · ' : '') + age(page.updated).long)),
      make(
        'button',
        {
          onclick: guard(async () => {
            closeMenu();
            await act(page.id, 'recuperar');
            seen.set(page.id, page.live);
            await visit(page.id);
            toast(t('Página recuperada'));
          }),
        },
        t('Recuperar'),
      ),
    ),
  );
  openMenu(
    $('trash'),
    [rows.length ? make('ul', {}, ...rows) : make('p', { className: 'nothing' }, t('A lixeira está vazia'))],
    event,
    true,
  );
});

$('search').oninput = draw;
$('side').onkeydown = event => {
  const links = [...$('list').querySelectorAll('a')],
    place = links.indexOf(document.activeElement),
    searching = event.target === $('search');
  if (searching && event.key === 'Enter' && links[0]) {
    event.preventDefault();
    links[0].click();
    $('search').blur();
  }
  if (searching && event.key === 'Escape') {
    event.preventDefault();
    if ($('search').value) return clearSearch();
    $('search').blur();
    if (peeking) setSide(false);
  }
  if ((place < 0 && !searching) || !['ArrowDown', 'ArrowUp'].includes(event.key)) return;
  event.preventDefault();
  const to = place + (event.key === 'ArrowDown' ? 1 : -1);
  (to < 0 ? $('search') : links[to])?.focus();
};
addEventListener('pointerdown', event => {
  if (narrow.matches && sideOpen() && !event.target.closest('#side, #toggle, #menu')) setSide(false);
});
addEventListener('blur', () => {
  if (narrow.matches || peeking) setSide(false);
});
onRender(draw);
