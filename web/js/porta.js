/* O que a janela GTK e os testes podem chamar ou ler por fora. O resto é interno dos módulos. */
import { host } from './host.js';
import { state, currentId, current, pin, compare } from './state.js';
import { closeMenu } from './menus.js';
import { shown, askFrame } from './frames.js';
import { setSide } from './sidebar.js';
import { refresh, visit } from './updates.js';
import { shortcut, setOnly } from './shortcuts.js';
import { asking, stopAsking } from './asking/composer.js';
import { startDrawing, stopDrawing } from './asking/ink.js';
import { guard } from './notices.js';

Object.assign(globalThis, {
  shortcut,
  setOnly,
  closeMenu,
  visit: guard(visit),
  photo: name => host.photographed(name),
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
