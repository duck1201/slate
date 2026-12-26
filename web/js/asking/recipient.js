/* Para quem vai o pedido: a sessão desta página, ou a de outra, que recebe isto como material. */
import { t } from '../textos.js';
import { $, make, shorten } from '../dom.js';
import { host } from '../host.js';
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

/* "Usa esse layout" fala da tela que a pessoa está vendo. O menu leva 130 ms para sair da frente */
async function viewNow() {
  if (!host.canPhotograph) return '';
  await new Promise(resolve => setTimeout(resolve, 180));
  return host.photograph($('stage').getBoundingClientRect());
}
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
    const open = page.id === currentId(),
      numero = open ? (state.pinned ?? page.live) : page.live,
      pedido = field.value;
    closeMenu();
    const foto = open ? await viewNow() : '';
    const { ouvindo } = await act(page.id, 'pedir', { numero, pedidos: [{ pedido, foto }], para: target.id });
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
