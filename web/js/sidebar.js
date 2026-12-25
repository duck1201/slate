/* A lista de páginas, a busca e a lixeira. */
import { $, make, icon, plain, move, narrow } from './dom.js';
import { age } from './time.js';
import { host } from './host.js';
import { read, act } from './api.js';
import { toast, guard } from './notices.js';
import { state, seen, current, currentId, pin, onRender } from './state.js';
import { openMenu, closeMenu, menuInside } from './menus.js';
import { pageMenu } from './actions.js';
import { visit } from './updates.js';

const LIMIT = 80;
let drawn = '',
  whole = false,
  peeking = false;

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
    make('span', {}, page.title),
    make('small', {}, ...info),
  );
  if (isCurrent) link.setAttribute('aria-current', 'page');
  if (isNew) link.setAttribute('aria-label', page.title + ', novidade');
  link.onclick = event => {
    event.preventDefault();
    choose(page.id);
  };
  const more = make(
    'button',
    { className: 'icon', onclick: event => openMenu(more, pageMenu(page), event) },
    icon('more'),
  );
  more.setAttribute('aria-label', 'Ações de ' + page.title);
  more.setAttribute('aria-haspopup', 'menu');
  return make(
    'li',
    {
      oncontextmenu: event => {
        closeMenu();
        openMenu(more, pageMenu(page), event);
      },
    },
    link,
    more,
  );
};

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
    visible.map(page => [page.id, page.live, page.title, page.project, page.updated, seen.get(page.id) === page.live]),
  ]);
  if (key === drawn) return;
  drawn = key;
  const focused = document.activeElement?.closest?.('#list a')?.getAttribute('href');
  if (menuInside('#list')) closeMenu();
  const groups = Object.groupBy(visible, page => age(page.updated).group);
  $('list').replaceChildren(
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
        'Mostrar mais ' + (found.length - visible.length),
      ),
    );
  $('list').hidden = !found.length;
  $('none').hidden = !state.pages.length || found.length > 0;
  $('none').textContent = 'Nada com “' + query + '”.';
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
/* peek: aberta só para uma busca, some depois da escolha */
export function setSide(visible, peek = false) {
  const changed = sideOpen() !== visible;
  peeking = visible && peek;
  document.body.classList.toggle('closed', !visible);
  $('toggle').setAttribute('aria-expanded', String(visible));
  if (changed && state.pages && !narrow.matches)
    for (const id of ['stage', 'head'])
      move($(id), { transform: 'translateX(' + (visible ? -256 : 256) + 'px)', opacity: 1 }, 240);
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
            toast('Página recuperada');
          }),
        },
        'Recuperar',
      ),
    ),
  );
  openMenu(
    $('trash'),
    [rows.length ? make('ul', {}, ...rows) : make('p', { className: 'nothing' }, 'A lixeira está vazia')],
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
