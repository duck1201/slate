/* Pergunta do Claude: mostrar de que lugar ela fala, e como fica cada resposta antes de escolher. */
import { find } from './dom.js';
import { say, on } from './talk.js';
import { outline } from './outline.js';

const trial = document.createElement('style');
let spot = null; // de que ela fala

on('localizar', ({ seletor }) => {
  const element = seletor && find(seletor);
  spot = element || null;
  if (!element) return say({ tipo: 'lugar', caixa: null });
  element.scrollIntoView({ block: 'nearest', behavior: 'instant' });
  outline([element]);
  const { left, top, right, bottom } = element.getBoundingClientRect();
  say({ tipo: 'lugar', caixa: { left, top, right, bottom } });
});
on('provar', ({ css, olhando }) => {
  if (spot) outline(olhando ? [] : [spot]); // sem o contorno por cima dá para julgar
  trial.textContent = css || '';
  if (css)
    document.documentElement.append(trial); // por último, para valer sobre o estilo da página
  else trial.remove();
});
