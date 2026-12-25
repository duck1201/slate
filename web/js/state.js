/* O que está aberto agora. Quem mostra algo se inscreve com onRender; quem muda algo chama render(). */
export const state = {
  pages: null, // null até a primeira leitura
  pinned: null, // versão antiga na tela, ou null para a atual
  comparing: null, // versão antiga ao lado da atual, ou null
  later: new Set(), // ofertas de opções que a pessoa deixou para depois
};
export const seen = new Map(); // id: última versão que a pessoa viu

export const currentId = () => decodeURIComponent(location.hash.slice(1));
export const find = id => state.pages?.find(page => page.id === id);
export const current = () => find(currentId());

/* as opções estão no lugar da página? */
export const offering = page =>
  Boolean(page?.options) && !state.later.has(page.options.token) && state.pinned === null && state.comparing === null;

const views = [],
  leavers = [];
/* view(page, keep): page é undefined quando não há nenhuma; keep diz o que preservar da página na tela */
export const onRender = view => views.push(view);
/* chamado antes de a tela mudar de assunto: quem estava no meio de algo encerra */
export const onLeave = leaver => leavers.push(leaver);
export const leave = () => leavers.forEach(leaver => leaver());

export function render(keep) {
  if (!current() && state.pages.length) {
    history.replaceState(null, '', '#' + state.pages[0].id);
    state.pinned = state.comparing = null;
  }
  const page = current();
  if (page) seen.set(page.id, page.live);
  for (const view of views) view(page, keep);
}

export function pin(number) {
  state.pinned = number === current().live ? null : number;
  state.comparing = null;
  render('rolagem');
}
export function compare(number) {
  leave();
  state.comparing = number === current().live ? null : number;
  state.pinned = null;
  render('rolagem');
}
