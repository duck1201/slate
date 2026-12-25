/* O que a janela e os testes podem chamar ou ler por fora. O resto é interno dos módulos. */
import { host } from './host.js';
import { fromWindow } from './gesture.js';
import { state, currentId, current, pin, compare } from './state.js';
import { closeMenu } from './menus.js';
import { shown, askFrame } from './frames.js';
import { setSide } from './sidebar.js';
import { refresh, visit } from './updates.js';
import { shortcut, setOnly } from './shortcuts.js';
import { asking, stopAsking } from './asking/composer.js';
import { startDrawing, stopDrawing } from './asking/ink.js';
import { t } from './textos.js';
import { shorten } from './dom.js';
import { toast, guard } from './notices.js';

Object.assign(globalThis, {
  shortcut: fromWindow(shortcut),
  setOnly: fromWindow(setOnly),
  closeMenu,
  visit: fromWindow(guard(visit)),
  /* nem todo sistema diz se foi a pessoa que clicou no link: aí ela confirma */
  askLink: fromWindow(url =>
    toast(t('Abrir {url} no navegador?', { url: shorten(url, 60) }), {
      label: t('Abrir'),
      action: () => host.openLink(url),
    }),
  ),
  shown,
  askFrame,
  currentId,
  current,
  pin,
  compare,
  setSide,
  refresh,
  stopAsking,
  startDrawing,
  stopDrawing,
});
Object.defineProperties(globalThis, {
  pages: { get: () => state.pages },
  picking: { get: () => asking.picking },
  target: { get: () => asking.target },
});
