/* O que muda por fora: outra sessão publica, o programa é atualizado, a ligação cai. */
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
  else render();
}

/* com a pessoa em outra janela, o aviso daqui não é visto: o sistema repassa */
function tell(page, inside, outside, options) {
  toast(inside, options);
  if (!document.hasFocus()) host.notify(page, outside);
}
function announceVersion(page, before) {
  const solved = asked(page).filter(item => item.feito_em === page.live).length;
  const done = solved > 1 ? solved + ' pedidos feitos' : solved ? '1 pedido feito' : '';
  const outside = (done || 'Atualizada') + (done ? ' na v' : ' para a v') + page.live;
  if (state.pinned === null)
    tell(page, 'Atualizada para a v' + page.live + (done && ', ' + done), outside, {
      label: 'Ver a anterior',
      action: () => pin(before),
      page: page.id,
    });
  else
    tell(page, 'Saiu a v' + page.live + ' desta página', outside, {
      label: 'Ver',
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
  tell(fresh, isNew ? 'Página nova: ' + name : name + ' mudou', isNew ? 'Página nova' : 'Mudou para a v' + fresh.live, {
    label: 'Abrir',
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
      toast('Ligação refeita');
    }
    lost = false;
  };
  feed.onerror = () => {
    timer ??= setTimeout(() => {
      lost = true;
      toast('Sem ligação com o Slate. Tentando de novo', { bad: true, hold: true });
    }, 2500);
  };
  /* sem isto a pessoa usa a versão velha sem saber */
  feed.addEventListener('programa', () =>
    toast('O Slate foi atualizado', {
      hold: true,
      ...(host.canReopen && { label: 'Reabrir', action: () => host.reopen(currentId()) }),
    }),
  );
}
