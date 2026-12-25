/* O que muda por fora: outra sessão publica, o programa é atualizado, a ligação cai. */
import { t } from './textos.js';
import { shorten } from './dom.js';
import { host } from './host.js';
import { read } from './api.js';
import { toast, hideToast, guard } from './notices.js';
import { state, seen, current, currentId, find, render, pin } from './state.js';
import { asked, loadDrafts } from './asking/requests.js';

const announced = new Map();
let reads = 0;

export async function refresh() {
  const turn = ++reads,
    fresh = await read('paginas');
  if (turn !== reads) return; // uma leitura mais nova já saiu: a dela vale
  const before = state.pages && current(),
    first = !state.pages;
  state.pages = fresh;
  if (first) {
    for (const page of fresh) seen.set(page.id, page.live);
    loadDrafts(fresh);
  }
  const page = before && find(before.id),
    grew = page && page.live > before.live;
  render(grew ? 'tudo' : undefined);
  if (grew) announceVersion(page, before.live);
  else announceOther(first);
}

/* vai para uma página que pode ter sido publicada agora, antes de a lista saber dela */
export async function visit(id) {
  if (state.pages && !find(id)) {
    const fresh = await read('paginas');
    if (fresh.some(page => page.id === id)) {
      reads++;
      state.pages = fresh;
    }
  }
  if (id !== currentId()) location.hash = id;
  else if (state.pages) render(); // senão a primeira leitura ainda vem, e desenha
}

/* com a pessoa em outra janela, o aviso daqui não é visto: o sistema repassa */
function tell(page, inside, outside, options) {
  toast(inside, options);
  if (!document.hasFocus()) host.notify(page, outside);
}
function announceVersion(page, before) {
  const solved = asked(page).filter(item => item.feito_em === page.live).length;
  const live = page.live,
    done = solved > 1 ? t('{n} pedidos feitos', { n: solved }) : solved ? t('1 pedido feito') : '';
  const outside = done ? t('{done} na v{live}', { done, live }) : t('Atualizada para a v{live}', { live });
  if (state.pinned === null)
    tell(page, t('Atualizada para a v{live}', { live }) + (done && ', ' + done), outside, {
      label: t('Ver a anterior'),
      action: () => pin(before),
      page: page.id,
    });
  else
    tell(page, t('Saiu a v{live} desta página', { live }), outside, {
      label: t('Ver'),
      action: () => pin(page.live),
      page: page.id,
    });
}
/* outra página mudou: avisa, mas não troca o que está na tela */
function announceOther(first) {
  const fresh = state.pages.find(
    page => page.id !== currentId() && seen.get(page.id) !== page.live && announced.get(page.id) !== page.live,
  );
  for (const page of state.pages) announced.set(page.id, page.live);
  if (first || !fresh || document.body.classList.contains('asking')) return;
  const isNew = fresh.live === 1,
    name = shorten(fresh.title, 40);
  const inside = isNew ? t('Página nova: {name}', { name }) : t('{name} mudou', { name }),
    outside = isNew ? t('Página nova') : t('Mudou para a v{live}', { live: fresh.live });
  tell(fresh, inside, outside, {
    label: t('Abrir'),
    action: guard(() => visit(fresh.id)),
  });
}

export function listen() {
  const feed = new EventSource('/api/eventos');
  let timer,
    lost = false;
  feed.onmessage = guard(refresh);
  feed.onopen = () => {
    clearTimeout(timer);
    timer = undefined;
    if (lost) {
      hideToast();
      toast(t('Ligação refeita'));
    }
    lost = false;
  };
  feed.onerror = () => {
    timer ??= setTimeout(() => {
      lost = true;
      toast(t('Sem ligação com o Slate. Tentando de novo'), { bad: true, hold: true });
    }, 2500);
  };
  /* sem isto a pessoa usa a versão velha sem saber */
  feed.addEventListener('programa', () =>
    toast(t('O Slate foi atualizado'), {
      hold: true,
      ...(host.canReopen && { label: t('Reabrir'), action: () => host.reopen(currentId()) }),
    }),
  );
}
