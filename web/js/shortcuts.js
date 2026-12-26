/* Atalhos. A janela chama shortcut() direto, para valerem mesmo com o foco dentro da página. */
import { t, language } from './textos.js';
import { $, closable } from './dom.js';
import { host } from './host.js';
import { post } from './api.js';
import { toast, guard } from './notices.js';
import { state } from './state.js';
import { closeMenu } from './menus.js';
import { reload } from './frames.js';
import { sideOpen, setSide, search, step } from './sidebar.js';
import { toggleAsking, asking, cancelAsking } from './asking/composer.js';
import { isDrawing, stopDrawing } from './asking/ink.js';
import { stepOption } from './options.js';
import { foldQuestion } from './asking/question.js';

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

const ARROWS = { ArrowLeft: -1, ArrowRight: 1 };
const bare = event => !event.ctrlKey && !event.altKey && !event.shiftKey && !event.metaKey;

export function shortcut(name) {
  closeMenu();
  if (state.pages?.length || name === 'ajuda') guard(async () => actions[name]())();
}
export function setOnly(on) {
  if (on === document.body.classList.contains('only')) return;
  document.body.classList.toggle('only', on);
  if (on) toast(t('F11 ou Esc para sair da tela cheia'));
}

addEventListener('keydown', event => {
  const covered = document.querySelector('dialog[open]');
  if (event.key === 'Escape' && !covered) {
    if (isDrawing()) stopDrawing();
    else if (asking.picking || asking.target) cancelAsking();
    else foldQuestion();
    return;
  }
  if (ARROWS[event.key] && bare(event) && !covered && !event.target.closest?.('input, textarea')) {
    if (stepOption(ARROWS[event.key])) event.preventDefault();
    return;
  }
  const name = KEYS[(event.ctrlKey ? 'ctrl+' : '') + event.key.toLowerCase()];
  if (!name || event.altKey || event.shiftKey || event.metaKey) return;
  event.preventDefault();
  shortcut(name);
});
/* quem anda pelo teclado precisa ver onde está; quem usa o mouse, não */
const WALKS = /^(Tab|Arrow|Home|End|Page)/;
const walking = on => document.documentElement.classList.toggle('keys', on);
addEventListener('keydown', event => !event.ctrlKey && WALKS.test(event.key) && walking(true), true);
addEventListener('pointerdown', () => walking(false), true);

document.addEventListener('fullscreenchange', () => setOnly(Boolean(document.fullscreenElement)));
for (const button of $('language').children) button.setAttribute('aria-pressed', String(button.value === language));
$('language').onclick = guard(async event => {
  const idioma = event.target.value;
  if (!idioma || idioma === language) return;
  await post('idioma', { idioma });
  location.reload();
});
closable(help, $('help-close'));
