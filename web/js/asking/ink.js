/* Rabisco: fica por cima da página, acompanha a rolagem e sai na foto do pedido.
   A caixa do pedido continua aberta: a pessoa risca e escreve no mesmo pedido. */
import { $ } from '../dom.js';
import { hideToast } from '../notices.js';
import { mainFrame, frameAt, rollUnder, tellPage, onMessage } from '../frames.js';

const NS = 'http://www.w3.org/2000/svg';
const watchers = [];
let stroke = null,
  zero = null,
  moved = { x: 0, y: 0 };

export const hasInk = () => $('ink').childElementCount > 0;
export const isDrawing = () => !$('ink').hasAttribute('hidden') && !$('ink').classList.contains('done');
/* chamado quando há traço novo ou a menos */
export const onInk = watcher => watchers.push(watcher);

function changed() {
  $('wish-undo').hidden = !hasInk();
  watchers.forEach(watcher => watcher());
}
function setDrawing(on) {
  $('ink').classList.toggle('done', !on);
  $('ink').toggleAttribute('hidden', !on && !hasInk());
  $('wish-draw').setAttribute('aria-pressed', String(on));
}

export function clearInk() {
  zero = null;
  moved = { x: 0, y: 0 };
  $('ink').replaceChildren();
  setDrawing(false);
  changed();
}
/* guarda os traços e devolve a função que os põe de volta */
export function keepInk() {
  const kept = [...$('ink').children],
    where = { zero, moved };
  return () => {
    ({ zero, moved } = where);
    $('ink').replaceChildren(...kept);
    setDrawing(false);
    changed();
    tellPage({ tipo: 'posicao?' });
  };
}

export function startDrawing() {
  setDrawing(true);
  hideToast();
  tellPage({ tipo: 'posicao?' });
}
export function stopDrawing() {
  setDrawing(false);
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

const ink = $('ink');
ink.addEventListener(
  'wheel',
  event => {
    /* com várias opções na tela o traço não teria a quem acompanhar: riscado, fica tudo parado */
    if (hasInk() && frameAt(event) !== mainFrame()) event.preventDefault();
    else rollUnder(event);
  },
  { passive: false },
);
ink.onmousedown = event => event.preventDefault(); // o cursor continua no texto: dá para riscar e seguir escrevendo
ink.onpointerdown = event => {
  if (event.button) return;
  stroke = document.createElementNS(NS, 'path');
  stroke.born = moved; // onde a página estava quando o traço nasceu
  stroke.setAttribute('d', 'M' + event.offsetX + ' ' + event.offsetY + 'h.01');
  ink.append(stroke);
  document.body.classList.add('stroking'); // a caixa sai da frente enquanto o traço passa
  changed();
  ink.setPointerCapture(event.pointerId);
};
ink.onpointermove = event =>
  stroke?.setAttribute('d', stroke.getAttribute('d') + 'L' + event.offsetX + ' ' + event.offsetY);
ink.onpointerup = ink.onpointercancel = () => {
  stroke = null;
  document.body.classList.remove('stroking');
};
$('wish-draw').onclick = () => (isDrawing() ? stopDrawing() : startDrawing());
$('wish-undo').onclick = () => {
  ink.lastElementChild?.remove();
  changed();
};
