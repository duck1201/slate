/* Salva o arquivo que uma página criou: o servidor grava em Downloads, e a pessoa fica sabendo onde. */
import { t } from './textos.js';
import { act, post } from './api.js';
import { onMessage } from './frames.js';
import { toast, guard } from './notices.js';

const keep = guard(async (page, name, content) => {
  const { arquivo } = await post('baixar?nome=' + encodeURIComponent(name), content);
  const [pasta, nome] = arquivo.split(/[\\/]/).slice(-2);
  toast(t('{name} salvo em {pasta}', { name: nome, pasta }), {
    label: t('Abrir'),
    action: guard(() => act(page, 'mostrar', { arquivo })),
  });
});
onMessage('baixar', ({ nome, conteudo }, frame, main) => {
  if (main && conteudo instanceof Blob && navigator.userActivation.isActive)
    keep(frame.dataset.page, String(nome || ''), conteudo);
});
