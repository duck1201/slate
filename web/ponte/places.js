/* Lugares que não são um elemento só: o vão em que se clicou e a região que se cercou arrastando. */
import { t } from './textos.js';
import { path, textOf } from './dom.js';

const SMALL = 12, // px: menor que isso é folga normal, não um vão
  LARGE = 0.4, // parte da tela a partir da qual um bloco pintado deixa de ser "um cartão"
  MAX_BOXES = 4000,
  MAX_HELD = 10;
const VISIBLE = { visibilityProperty: true, opacityProperty: true };
const THINGS = 'img, svg, canvas, video, button, input, select, textarea, a[href], [role=button]';

/* responde como um elemento no que a escolha usa, mas o lugar é só o vão */
class Place {
  constructor(kind, element, box, words) {
    const from = element.getBoundingClientRect();
    Object.assign(this, { kind, element, words, x: box.left - from.left, y: box.top - from.top });
    this.size = [box.right - box.left, box.bottom - box.top];
  }
  getBoundingClientRect() {
    const from = this.element.getBoundingClientRect();
    return new DOMRect(from.left + this.x, from.top + this.y, ...this.size);
  }
  checkVisibility(options) {
    return this.element.checkVisibility(options);
  }
}
export const isPlace = item => item instanceof Place;
export const nodeOf = item => (isPlace(item) ? item.element : item);

const ownText = element => [...element.childNodes].some(node => node.nodeType === Node.TEXT_NODE && node.data.trim());
function painted(element) {
  const style = getComputedStyle(element);
  return (
    !/^(transparent|rgba\(.*, 0\))$/.test(style.backgroundColor) ||
    style.backgroundImage !== 'none' ||
    ['Top', 'Right', 'Bottom', 'Left'].some(side => parseFloat(style['border' + side + 'Width']) > 0)
  );
}
/* onde a coisa é vista: o parágrafo ocupa a linha inteira, mas o texto dele não */
function seenBox(element) {
  if (element.matches(THINGS) || painted(element)) return element.getBoundingClientRect();
  if (!ownText(element)) return null;
  const range = document.createRange();
  range.selectNodeContents(element);
  return range.getBoundingClientRect();
}
/* sem nada dentro do bloco, vale o que está logo depois da beira dele */
const beyond = (x, y) => {
  const found = document.elementFromPoint(x, y);
  if (!found || !textOf(found)) return null;
  const box = found.getBoundingClientRect();
  return box.width * box.height < innerWidth * innerHeight * LARGE ? found : null; // um bloco enorme não situa ninguém
};
const label = found => {
  if (!found) return t('a borda');
  const text = textOf(found) || found.getAttribute('aria-label') || '';
  return text ? '“' + (text.length > 30 ? text.slice(0, 29) + '…' : text) + '”' : found.localName;
};

/* anda do ponto para os quatro lados até bater em algo que se vê */
export function findGap(element, x, y) {
  if (document.elementFromPoint(x, y) !== element || !element.children.length) return null;
  if (element.matches(THINGS) || ownText(element)) return null;
  const own = element.getBoundingClientRect();
  if (painted(element) && own.width * own.height < innerWidth * innerHeight * LARGE) return null;
  const box = {
    left: Math.max(0, own.left),
    top: Math.max(0, own.top),
    right: Math.min(innerWidth, own.right),
    bottom: Math.min(innerHeight, own.bottom),
  };
  const near = {};
  const stop = (side, edge, found, closer) => {
    if (closer) [box[side], near[side]] = [edge, found];
  };
  for (const item of [...element.querySelectorAll('*')].slice(0, MAX_BOXES)) {
    if (item.ownerSVGElement || !item.checkVisibility(VISIBLE)) continue;
    const seen = seenBox(item);
    if (!seen?.width || !seen.height) continue;
    if (seen.top <= y && seen.bottom >= y) {
      stop('left', seen.right, item, seen.right <= x && seen.right > box.left);
      stop('right', seen.left, item, seen.left >= x && seen.left < box.right);
    }
    if (seen.left <= x && seen.right >= x) {
      stop('top', seen.bottom, item, seen.bottom <= y && seen.bottom > box.top);
      stop('bottom', seen.top, item, seen.top >= y && seen.top < box.bottom);
    }
  }
  const wide = Math.round(box.right - box.left),
    tall = Math.round(box.bottom - box.top);
  if (wide < SMALL || tall < SMALL) return null;
  near.left ??= beyond(box.left - 4, y);
  near.right ??= beyond(box.right + 4, y);
  near.top ??= beyond(x, box.top - 4);
  near.bottom ??= beyond(x, box.bottom + 4);
  const around = Object.fromEntries(['left', 'right', 'top', 'bottom'].map(side => [side, label(near[side])]));
  return new Place(t('Espaço vazio'), element, box, {
    name: t('entre {left} e {right}', around),
    detail: t(
      'o vão: {wide} px de largura, entre {left} à esquerda e {right} à direita; {tall} px de altura, entre {top} acima e {bottom} abaixo',
      { wide, tall, ...around },
    ),
  });
}

const inside = (seen, box) => {
  const wide = Math.min(seen.right, box.right) - Math.max(seen.left, box.left),
    tall = Math.min(seen.bottom, box.bottom) - Math.max(seen.top, box.top);
  return wide > 0 && tall > 0 && wide * tall >= seen.width * seen.height * 0.6;
};
/* o que a pessoa cercou: os blocos mais de fora que cabem no retângulo, e o bloco em comum que os contém */
export function findRegion(box) {
  const held = [];
  for (const item of [...document.body.querySelectorAll('*')].slice(0, MAX_BOXES)) {
    if (item.ownerSVGElement || held.some(outer => outer.contains(item)) || !item.checkVisibility(VISIBLE)) continue;
    const seen = item.getBoundingClientRect();
    if (seen.width && seen.height && inside(seen, box) && (textOf(item) || item.matches(THINGS))) held.push(item);
  }
  let common = held[0]?.parentElement ?? document.body;
  while (common !== document.body && !held.every(item => common.contains(item))) common = common.parentElement;
  const list = held.slice(0, MAX_HELD).map(item => label(item) + ' (' + path(item) + ')');
  const rest = held.length > MAX_HELD ? t(' e mais {n}', { n: held.length - MAX_HELD }) : '';
  return new Place(t('Região'), common, box, {
    name: held.slice(0, 3).map(label).join(', '),
    detail: held.length ? t('contém: {list}', { list: list.join('; ') + rest }) : t('nada dentro: é um espaço vazio'),
  });
}

/* a página desligou (inert, pointer-events: none), mas a pessoa vê e quer falar daquilo */
export function switchedOff(target, x, y) {
  let best = null,
    least = Infinity;
  for (const item of [...target.querySelectorAll('*')].slice(0, MAX_BOXES)) {
    const box = item.getBoundingClientRect(),
      area = box.width * box.height;
    if (area > least || x < box.left || x > box.right || y < box.top || y > box.bottom) continue;
    const off = item.closest('[inert]') || getComputedStyle(item).pointerEvents === 'none';
    if (!off || !(ownText(item) || item.matches(THINGS)) || !item.checkVisibility(VISIBLE)) continue;
    [best, least] = [item, area];
  }
  return best;
}
