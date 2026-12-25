/* Os riscos e o menu de versões, ao lado do título. */
import { t } from './textos.js';
import { $, make, icon } from './dom.js';
import { age } from './time.js';
import { act } from './api.js';
import { toast, guard } from './notices.js';
import { state, current, currentId, render, pin, compare, onRender } from './state.js';
import { openMenu, closeMenu, menuOf, menuItem } from './menus.js';

const TICKS = 12; // as mais antigas ficam no menu
const go = number => (state.comparing === null ? pin(number) : compare(number));

function drawTicks(page) {
  const lit = [state.comparing, state.pinned ?? page.live];
  $('ticks').hidden = page.live < 2;
  $('ticks').classList.toggle('past', state.pinned !== null || state.comparing !== null);
  $('ticks').replaceChildren(
    ...page.versions.slice(-TICKS).map(({ n, note }) =>
      make('button', {
        tabIndex: -1,
        className: lit.includes(n) ? 'on' : '',
        title: 'v' + n + (note ? ': ' + note : ''),
        onclick: () => go(n),
      }),
    ),
  );
}

function versionMenu(page) {
  const chosen = state.comparing ?? state.pinned ?? page.live;
  const rows = page.versions.toReversed().map(version => {
    const item = menuItem('', () => go(version.n)),
      note = version.note || (version.n === 1 ? t('Primeira versão') : t('Sem descrição'));
    item.className = 'row';
    item.title = note;
    item.setAttribute('role', 'menuitemradio');
    item.setAttribute('aria-checked', String(version.n === chosen));
    item.append(
      make('b', {}, 'v' + version.n),
      make('span', {}, note),
      make('small', {}, version.n === page.live ? t('Atual') : age(version.created).long),
      icon('check'),
    );
    return item;
  });
  if (page.live > 1 && state.comparing === null) {
    const other = state.pinned ?? page.versions.at(-2).n;
    rows.unshift(
      Object.assign(
        menuItem(t('Comparar a v{n} com a atual', { n: other }), () => compare(other)),
        { id: 'compare' },
      ),
    );
  }
  return rows;
}

let drawn = '';
onRender(page => {
  if (!page) return;
  const duo = state.comparing !== null,
    old = state.pinned !== null;
  $('version-text').textContent = duo
    ? t('v{old} e v{live}', { old: state.comparing, live: page.live })
    : old
      ? t('v{old} de {live}', { old: state.pinned, live: page.live })
      : 'v' + page.live;
  $('version').classList.toggle('past', old || duo);
  $('past').hidden = !old && !duo;
  $('restore').hidden = duo;
  $('latest').textContent = duo ? t('Fechar comparação') : t('Voltar à atual');
  drawTicks(page);
  if (drawn !== page.id + page.live && menuOf($('version'))) closeMenu();
  drawn = page.id + page.live;
});

$('version').onclick = event => openMenu($('version'), versionMenu(current()), event);
$('latest').onclick = () => pin(current().live);
$('restore').onclick = guard(async () => {
  const number = state.pinned,
    id = currentId(),
    page = await act(id, 'restaurar', { versao: number });
  state.pages = [{ ...current(), ...page }, ...state.pages.filter(item => item.id !== id)];
  if (currentId() === id) state.pinned = null;
  render();
  toast(t('A v{old} voltou como v{live}', { old: number, live: page.live }));
});
