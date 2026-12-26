/* O que dá para fazer com uma página, no menu de três pontos da barra e da lista. */
import { t } from './textos.js';
import { shorten } from './dom.js';
import { act } from './api.js';
import { toast, guard } from './notices.js';
import { state, seen, currentId, render, leave } from './state.js';
import { menuItem } from './menus.js';
import { refresh, visit } from './updates.js';
import { handOver } from './asking/recipient.js';
import { saveAs } from './save.js';

const remove = page =>
  guard(async () => {
    const place = state.pages.findIndex(item => item.id === page.id),
      wasOpen = page.id === currentId();
    await act(page.id, 'apagar');
    state.pages = state.pages.filter(item => item.id !== page.id);
    if (wasOpen) {
      leave();
      state.pinned = state.comparing = null;
      const next = state.pages[Math.min(place, state.pages.length - 1)];
      history.replaceState(null, '', '#' + (next ? next.id : ''));
    }
    render();
    toast(t('“{title}” apagada', { title: shorten(page.title, 40) }), {
      label: t('Desfazer'),
      action: guard(async () => {
        await act(page.id, 'recuperar');
        seen.set(page.id, page.live);
        await refresh();
        if (wasOpen) await visit(page.id);
      }),
    });
  });

/* owner: o botão que abriu o menu, onde abre também a escolha da sessão */
export const pageMenu = (page, owner) => [
  ...(state.pages.length > 1 ? [menuItem(t('Mandar para outra sessão'), () => handOver(page, owner))] : []),
  menuItem(t('Salvar em arquivo'), saveAs(page)),
  menuItem(
    t('Abrir a pasta dos arquivos'),
    guard(() => act(page.id, 'pasta')),
  ),
  menuItem(t('Apagar'), remove(page), true),
];
