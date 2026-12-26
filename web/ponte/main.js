/* Ponte entre a página publicada e a janela. Só vai na cópia servida à janela; o arquivo publicado não muda. */
import './pace.js';
import { say, on } from './talk.js';
import { scrollState, restoreScroll } from './scroll.js';
import { fieldState, fill } from './fields.js';
import { remembered } from './memory.js';
import './picker.js';
import './editing.js';
import './keys.js';
import './question.js';
import './downloads.js';
import './portrait.js';

on('estado?', () => say({ tipo: 'estado', ...scrollState(), campos: fieldState() }));
on('restaurar', data => {
  fill(data.campos);
  restoreScroll(data);
  say({ tipo: 'restaurado' });
});

/* a cor de fundo da página, para a janela não mostrar branco enquanto ela é desenhada. Só vale cor cheia */
const ground = () =>
  [document.documentElement, document.body]
    .map(node => node && getComputedStyle(node).backgroundColor)
    .find(color => color?.startsWith('rgb('));

/* pronta para aparecer: o conteúdo já foi montado, mesmo que imagens grandes ainda estejam vindo */
const frame = () => new Promise(requestAnimationFrame);
const settled = Promise.all([
  remembered,
  frame()
    .then(frame)
    .then(() => document.fonts.ready),
]); // fonte trocando depois faz o texto pular
Promise.race([
  settled,
  new Promise(resolve => {
    setTimeout(resolve, 450);
  }),
]).then(() => say({ tipo: 'pronto', fundo: ground() }));
