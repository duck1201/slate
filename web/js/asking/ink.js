/* Rabisco: fica por cima da página, acompanha a rolagem e sai na foto do pedido. */
import { $ } from '../dom.js';
import { hideToast } from '../notices.js';
import { shown, tellFrame, tellPage, onMessage } from '../frames.js';

const NS = 'http://www.w3.org/2000/svg';
let stroke = null,
  zero = null,
  moved = { x: 0, y: 0 };

export const hasInk = () => $('ink').childElementCount > 0;
export const isDrawing = () => !$('pen').hidden;

export function clearInk() {
  zero = null;
  moved = { x: 0, y: 0 };
  $('ink').replaceChildren();
  $('ink').setAttribute('hidden', '');
  $('ink').classList.remove('done');
  $('pen').hidden = true;
  $('wish-draw').setAttribute('aria-pressed', 'false');
}

export function startDrawing() {
  $('composer').hidden = true;
  $('ink').classList.remove('done');
  $('ink').removeAttribute('hidden');
  $('pen').hidden = false;
  hideToast();
  tellPage({ tipo: 'posicao?' });
}

export function stopDrawing() {
  $('pen').hidden = true;
  $('ink').classList.add('done');
  if (!hasInk()) clearInk();
  $('wish-draw').setAttribute('aria-pressed', String(hasInk()));
  $('composer').hidden = false;
  $('wish').focus();
}

/* a página andou: os traços vão junto com o que marcaram */
onMessage('deslizou', (data, _, main) => {
  if (!main) return;
  const x = Number(data.x) || 0,
    y = Number(data.y) || 0;
  zero ??= { x, y };
  moved = { x: zero.x - x, y: zero.y - y };
  for (const path of $('ink').children)
    path.setAttribute('transform', 'translate(' + (moved.x - path.born.x) + ' ' + (moved.y - path.born.y) + ')');
});

$('ink').addEventListener(
  'wheel',
  event => {
    event.preventDefault();
    tellFrame(shown('slot'), {
      tipo: 'rolar-por',
      x: event.offsetX,
      y: event.offsetY,
      dx: event.deltaX,
      dy: event.deltaY,
    });
  },
  { passive: false },
);
$('ink').onpointerdown = event => {
  if (event.button) return;
  $('ink').setPointerCapture(event.pointerId);
  stroke = document.createElementNS(NS, 'path');
  stroke.born = moved; // onde a página estava quando o traço nasceu
  stroke.setAttribute('d', 'M' + event.offsetX + ' ' + event.offsetY + 'h.01');
  $('ink').append(stroke);
};
$('ink').onpointermove = event =>
  stroke?.setAttribute('d', stroke.getAttribute('d') + 'L' + event.offsetX + ' ' + event.offsetY);
$('ink').onpointerup = $('ink').onpointercancel = () => {
  stroke = null;
};
$('wish-draw').onclick = startDrawing;
$('pen-done').onclick = stopDrawing;
$('pen-undo').onclick = () => $('ink').lastElementChild?.remove();
