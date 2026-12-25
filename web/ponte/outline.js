/* O contorno dourado em volta do que está escolhido e do que está sob o mouse. */
import { kindOf } from './describe.js';

const GOLD = '#e9c383',
  MARGIN = 4,
  TAG_ROOM = 26;
const host = document.createElement('div'),
  shade = host.attachShadow({ mode: 'closed' }),
  tag = document.createElement('div');
host.style.cssText = 'all:initial;position:fixed;inset:0;pointer-events:none;z-index:2147483647';
tag.style.cssText =
  'position:fixed;padding:2px 7px;border-radius:5px;background:' +
  GOLD +
  ';color:#1a1408;font:600 12px/16px "DM Sans",system-ui,sans-serif;white-space:nowrap';
let shown = { chosen: [], hovered: null },
  drawn = '',
  watching = 0;

/* o que está noutra tela não tem onde ser contornado, mas volta a ter quando ela volta */
const elements = () => [...new Set([...shown.chosen, shown.hovered])].filter(item => item?.checkVisibility());
const places = list =>
  list
    .map(item => {
      const { x, y, width, height } = item.getBoundingClientRect();
      return [x, y, width, height];
    })
    .join();

/* área maior que a tela encosta nas bordas, para os quatro lados aparecerem */
function visibleBox(element) {
  const box = element.getBoundingClientRect();
  const left = Math.max(1, box.left - MARGIN),
    right = Math.min(document.documentElement.clientWidth - 1, box.right + MARGIN);
  const top = box.bottom > 0 ? Math.max(1, box.top - MARGIN) : box.top;
  const bottom = box.top < innerHeight ? Math.min(innerHeight - 1, box.bottom + MARGIN) : box.bottom;
  return { left, top, width: Math.max(0, right - left), height: Math.max(0, bottom - top) };
}
const pixels = sizes => Object.fromEntries(Object.entries(sizes).map(([key, value]) => [key, value + 'px']));

function frameOf(element) {
  const box = visibleBox(element),
    frame = document.createElement('div');
  const solid = shown.chosen.includes(element) || !shown.chosen.length;
  frame.style.cssText =
    'position:fixed;box-sizing:border-box;border-radius:5px;border:2px ' + (solid ? 'solid ' : 'dashed ') + GOLD;
  /* área grande não ganha fundo, para não tingir a página inteira */
  const small = box.width * box.height < innerWidth * innerHeight * 0.2;
  Object.assign(frame.style, pixels(box), { background: small ? GOLD + '1f' : 'none' });
  return frame;
}
function placeTag(element) {
  const { left, top } = visibleBox(element),
    outside = top > TAG_ROOM;
  tag.textContent = kindOf(element);
  Object.assign(tag.style, pixels({ left: outside ? left : left + 6, top: outside ? top - 24 : top + 6 }));
}

function draw() {
  const list = elements();
  drawn = places(list);
  if (!shown.chosen.length && !shown.hovered) return host.remove();
  if (!host.isConnected) document.documentElement.append(host);
  shade.replaceChildren(...list.map(frameOf));
  if (list.includes(shown.hovered)) {
    placeTag(shown.hovered);
    shade.append(tag);
  }
  watching ||= requestAnimationFrame(follow);
}
/* o elemento pode animar, crescer ou sumir com o contorno na tela: acompanha enquanto houver contorno */
function follow() {
  watching = 0;
  if (!host.isConnected) return;
  if (places(elements()) !== drawn) draw();
  else watching = requestAnimationFrame(follow);
}

export function outline(chosen, hovered = null) {
  shown = { chosen, hovered };
  draw();
}
