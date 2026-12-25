/* Onde a caixa do pedido abre: logo abaixo de um elemento pequeno, ao lado do clique numa área grande. */
import { $ } from '../dom.js';

const GAP = 10,
  GROWTH = 60; // folga para o texto crescer sem a caixa sair da tela
const FIRM = 6; // px até o arrasto valer
const number = value => Number(value) || 0;
const clamp = (value, low, high) => Math.max(low, Math.min(value, high));

function anchor(stage, box, point) {
  const small = box.right - box.left < stage.width * 0.6 && box.bottom - box.top < stage.height * 0.35;
  return small || !point
    ? { left: box.left, before: box.right, top: box.top, bottom: box.bottom }
    : { left: number(point.x) + GAP, before: number(point.x) - GAP, top: number(point.y), bottom: number(point.y) };
}

/* a pessoa tira a caixa da frente do que quer ver ou riscar. Só pela faixa do título, e só depois de um
   movimento decidido: clique tremido não arrasta */
export function movable(form, handle) {
  let grip = null;
  handle.onpointerdown = event => {
    if (event.button || event.target.closest('button')) return;
    const box = form.getBoundingClientRect();
    grip = { x: event.clientX - box.left, y: event.clientY - box.top, from: event, moving: false };
    handle.setPointerCapture(event.pointerId);
  };
  handle.onpointermove = event => {
    if (!grip) return;
    grip.moving ||= Math.hypot(event.clientX - grip.from.clientX, event.clientY - grip.from.clientY) > FIRM;
    if (!grip.moving) return;
    form.style.left = clamp(event.clientX - grip.x, GAP, innerWidth - form.offsetWidth - GAP) + 'px';
    form.style.top = clamp(event.clientY - grip.y, GAP, innerHeight - form.offsetHeight - GAP) + 'px';
  };
  handle.onpointerup = handle.onpointercancel = () => {
    grip = null;
  };
}

export function place(form, { caixa, ponto }) {
  const stage = $('stage').getBoundingClientRect(),
    wide = form.offsetWidth,
    tall = form.offsetHeight + GROWTH;
  let x = (stage.width - wide) / 2,
    y = stage.height - tall - 24,
    above = false;
  if (caixa) {
    const box = Object.fromEntries(['left', 'top', 'right', 'bottom'].map(side => [side, number(caixa[side])]));
    const from = anchor(stage, box, ponto);
    x = from.left + wide > stage.width - GAP ? from.before - wide : from.left;
    above = from.bottom + GAP + tall > stage.height - GAP;
    y = above ? from.top - GAP - form.offsetHeight : from.bottom + GAP;
  }
  form.style.left = stage.left + clamp(x, GAP, Math.max(GAP, stage.width - GAP - wide)) + 'px';
  form.style.top = stage.top + clamp(y, GAP, Math.max(GAP, stage.height - GAP - tall)) + 'px';
  form.style.transformOrigin = 'left ' + (above ? 'bottom' : 'top');
}
