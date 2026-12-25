/* Trocar um texto no próprio lugar. Daqui sai só o antes e o depois; quem grava é a janela. */
import { find } from './dom.js';
import { say, on } from './talk.js';
import { editable } from './describe.js';

function edit(element) {
  const before = element.textContent,
    listening = new AbortController();
  const end = keep => {
    if (listening.signal.aborted) return;
    listening.abort();
    const after = element.textContent,
      changed = keep && after.trim() && after.trim() !== before.trim();
    element.removeAttribute('contenteditable');
    if (!changed) element.textContent = before;
    say(changed ? { tipo: 'texto', antes: before, depois: after } : { tipo: 'texto-desistiu' });
  };
  const options = { capture: true, signal: listening.signal };
  element.addEventListener('blur', () => end(true), options);
  element.addEventListener(
    'keydown',
    event => {
      event.stopImmediatePropagation(); // os atalhos da página não valem enquanto se digita
      if (event.isComposing || !['Enter', 'Escape'].includes(event.key)) return;
      event.preventDefault();
      end(event.key === 'Enter');
    },
    options,
  );
  element.setAttribute('contenteditable', 'plaintext-only');
  element.focus();
  getSelection().selectAllChildren(element);
}

on('editar', ({ seletores }) => {
  const element = find(seletores?.[0]);
  if (element && editable(element)) edit(element);
});
