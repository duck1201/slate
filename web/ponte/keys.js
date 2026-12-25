/* Teclas que a página não usou e a janela aproveita: passar pelas opções. */
import { say } from './talk.js';

const KEYS = ['ArrowLeft', 'ArrowRight'];
const TYPING = 'input, textarea, select, [contenteditable]';

addEventListener('keydown', event => {
  const plain = !event.ctrlKey && !event.altKey && !event.shiftKey && !event.metaKey;
  if (plain && KEYS.includes(event.key) && !event.defaultPrevented && !event.target.closest?.(TYPING))
    say({ tipo: 'tecla', tecla: event.key });
});
