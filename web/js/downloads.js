/* Salva o arquivo que uma página criou: o servidor grava em Downloads, e a pessoa fica sabendo onde. */
import { t } from './textos.js';
import { act, post } from './api.js';
import { onMessage } from './frames.js';
import { shorten } from './dom.js';
import { toast, guard } from './notices.js';
import { clickedInPage } from './gesture.js';

const keep = guard(async (page, name, content) => {
  const { arquivo, pasta } = await post('baixar?nome=' + encodeURIComponent(name), content);
  const last = path => path.split(/[\\/]/).at(-1);
  toast(t('{name} salvo em {pasta}', { name: shorten(last(arquivo), 40), pasta: last(pasta) }), {
    label: t('Abrir a pasta'),
    action: guard(() => act(page, 'mostrar', { arquivo: pasta })),
  });
});

onMessage('baixar', ({ nome, conteudo }, frame, main) => {
  if (!main || !(conteudo instanceof Blob)) return;
  const page = frame.dataset.page,
    name = String(nome || 'download');
  if (clickedInPage()) return keep(page, name, conteudo);
  toast(t('A página quer salvar “{name}”', { name: shorten(name, 40) }), {
    page,
    label: t('Salvar'),
    action: () => keep(page, name, conteudo),
  });
});
