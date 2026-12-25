/* Atalhos. A janela GTK chama shortcut() direto, para valerem mesmo com o foco dentro da página. */
import { $ } from './dom.js';
import { host } from './host.js';
import { toast, guard } from './notices.js';
import { state } from './state.js';
import { closeMenu } from './menus.js';
import { reload } from './frames.js';
import { sideOpen, setSide, search, step } from './sidebar.js';
import { toggleAsking, asking, cancelAsking } from './asking/composer.js';
import { isDrawing, stopDrawing } from './asking/ink.js';

const help = $('help');
const actions = {
  buscar: search,
  lista: () => setSide(!sideOpen()),
  recarregar: () => reload(),
  pedir: toggleAsking,
  proxima: () => step(1),
  anterior: () => step(-1),
  cheia: () => host.toggleFullscreen(),
  ajuda: () => (help.open ? help.close() : help.showModal()),
};
const KEYS = {
  'ctrl+k': 'buscar',
  'ctrl+b': 'lista',
  'ctrl+r': 'recarregar',
  f5: 'recarregar',
  'ctrl+e': 'pedir',
  'ctrl+pagedown': 'proxima',
  'ctrl+pageup': 'anterior',
  f11: 'cheia',
  f1: 'ajuda',
};

export function shortcut(name) {
  closeMenu();
  if (state.pages?.length || name === 'ajuda') guard(async () => actions[name]())();
}
export function setOnly(on) {
  if (on === document.body.classList.contains('only')) return;
  document.body.classList.toggle('only', on);
  if (on) toast('F11 ou Esc para sair da tela cheia');
}

addEventListener('keydown', event => {
  if (event.key === 'Escape' && !help.open) {
    if (isDrawing()) stopDrawing();
    else if (asking.picking || asking.target) cancelAsking();
    return;
  }
  const name = KEYS[(event.ctrlKey ? 'ctrl+' : '') + event.key.toLowerCase()];
  if (!name || event.altKey || event.shiftKey || event.metaKey) return;
  event.preventDefault();
  shortcut(name);
});
document.addEventListener('fullscreenchange', () => setOnly(Boolean(document.fullscreenElement)));
$('help-close').onclick = () => help.close();
help.onclick = event => {
  if (event.target === help) help.close();
};
