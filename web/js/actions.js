/* O que dá para fazer com uma página, no menu de três pontos da barra e da lista. */
import { t } from './textos.js';
import { shorten } from './dom.js';
import { act } from './api.js';
import { toast, guard } from './notices.js';
import { state, seen, currentId, render, leave } from './state.js';
import { menuItem } from './menus.js';
import { refresh, visit } from './updates.js';
import { handOver } from './asking/recipient.js';

const saveAs = (page, formato) =>
  guard(async () => {
    toast(formato === 'pdf' ? t('Gerando PDF…') : t('Gerando imagem…'), { hold: true });
    const numero = page.id === currentId() ? (state.pinned ?? page.live) : page.live;
    const { arquivo } = await act(page.id, 'exportar', { formato, numero });
    const pasta = arquivo.split(/[\\/]/).at(-2);
    toast(formato === 'pdf' ? t('PDF salvo em {pasta}', { pasta }) : t('Imagem salva em {pasta}', { pasta }), {
      label: t('Abrir'),
      action: guard(() => act(page.id, 'mostrar', { arquivo })),
    });
  });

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
  menuItem(t('Salvar como PDF'), saveAs(page, 'pdf')),
  menuItem(t('Salvar como imagem'), saveAs(page, 'png')),
  menuItem(
    t('Abrir a pasta dos arquivos'),
    guard(() => act(page.id, 'pasta')),
  ),
  menuItem(t('Apagar'), remove(page), true),
];
