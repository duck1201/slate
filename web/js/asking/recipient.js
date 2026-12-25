/* Para quem vai o pedido: a sessão desta página, ou a de outra, que recebe isto como material. */
import { t } from '../textos.js';
import { $, make, shorten } from '../dom.js';
import { state, currentId, find } from '../state.js';
import { openMenu, closeMenu, menuItem } from '../menus.js';
import { act } from '../api.js';
import { toast, guard } from '../notices.js';

const MOST = 8;
let chosen = ''; // id da outra página, ou vazio para esta

export const recipient = () => (chosen && find(chosen)) || null;
export const forgetRecipient = () => {
  chosen = '';
};
export function pickRecipient(button, event, done) {
  const choose = id => () => {
    chosen = id;
    done();
  };
  openMenu(
    button,
    [menuItem(t('Esta página'), choose('')), ...othersMenu(currentId(), page => choose(page.id)())],
    event,
  );
}
/* quem está esperando recebe na hora, então vem primeiro */
const othersMenu = (id, pick) =>
  state.pages
    .filter(page => page.id !== id)
    .sort((a, b) => Number(b.ouvindo) - Number(a.ouvindo))
    .slice(0, MOST)
    .map(page => menuItem(shorten(page.title, 34), () => pick(page), false, page.ouvindo ? t('Esperando') : ''));

/* a página inteira, pelo menu dela, sem precisar abrir: escolhe a sessão e, se quiser, comenta */
export function handOver(page, button) {
  const click = { type: 'click', detail: 1 };
  openMenu(
    button,
    othersMenu(page.id, target => openMenu(button, note(page, target), click, true)),
    click,
  );
  $('menu').prepend(make('p', { className: 'nothing' }, t('Mandar para a sessão de')));
}
function note(page, target) {
  const field = make('textarea', { rows: 2, maxLength: 4000, placeholder: t('Comentário, se quiser') });
  field.setAttribute('aria-label', t('Comentário'));
  const send = guard(async () => {
    const pedidos = [{ pedido: field.value }];
    closeMenu();
    const { ouvindo } = await act(page.id, 'pedir', { numero: page.live, pedidos, para: target.id });
    const name = '“' + shorten(target.title, 30) + '”';
    toast(
      ouvindo
        ? t('Enviada para a sessão de {name}', { name })
        : t('Guardada em {name}. Nenhuma sessão está esperando lá', { name }),
    );
  });
  field.onkeydown = event => {
    if (event.key !== 'Enter' || event.shiftKey || event.isComposing) return;
    event.preventDefault();
    send();
  };
  setTimeout(() => field.focus());
  return [
    make('p', { className: 'nothing' }, t('Para “{title}”', { title: shorten(target.title, 40) })),
    field,
    make('button', { onclick: send }, t('Enviar')),
  ];
}
