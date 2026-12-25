/* Rolagem: guardar, devolver, andar junto na comparação e rolar por baixo do lápis. */
import { path, find } from './dom.js';
import { say, on } from './talk.js';

const inner = new Set(); // áreas de dentro que já rolaram
let together = false,
  quietUntil = 0,
  reporting = false;

const page = () => document.scrollingElement || document.documentElement;
const span = () => Math.max(1, page().scrollHeight - innerHeight);
const go = (target, left, top) => target.scrollTo({ left, top, behavior: 'instant' });

/* quanto o conteúdo já andou, somando a página e as áreas de dentro: o rabisco acompanha */
const report = () =>
  requestAnimationFrame(() => {
    const total = side => [...inner].reduce((sum, item) => sum + item[side], 0);
    say({ tipo: 'deslizou', x: scrollX + total('scrollLeft'), y: scrollY + total('scrollTop') });
  });
export const reportScroll = on => {
  reporting = on;
};

addEventListener(
  'scroll',
  event => {
    if (event.target !== document) inner.add(event.target);
    else if (together && performance.now() > quietUntil) say({ tipo: 'rolou', parte: page().scrollTop / span() });
    if (reporting) report();
  },
  true,
);

export const scrollState = () => ({
  x: scrollX,
  y: scrollY,
  rolados: [...inner]
    .filter(item => item.isConnected)
    .map(item => ({ onde: path(item), x: item.scrollLeft, y: item.scrollTop })),
});
export function restoreScroll({ x, y, rolados }) {
  const settle = () => {
    go(window, x, y);
    for (const item of rolados) {
      const area = find(item.onde);
      if (area) go(area, item.x, item.y);
    }
  };
  settle();
  if (Math.abs(scrollY - y) <= 2) return;
  setTimeout(settle, 200); // a página ainda pode estar crescendo
  addEventListener('load', settle, { once: true });
}

/* a área sob o ponto que ainda tem para onde rolar, ou a página */
function scrollerAt(x, y, down) {
  for (
    let item = document.elementFromPoint(x, y);
    item && item !== document.body && item !== document.documentElement;
    item = item.parentElement
  ) {
    const scrolls = /auto|scroll/.test(getComputedStyle(item).overflowY) && item.scrollHeight > item.clientHeight + 1;
    if (scrolls && (down ? item.scrollTop + item.clientHeight < item.scrollHeight - 1 : item.scrollTop > 0))
      return item;
  }
  return window;
}

on('sincronizar', data => {
  together = data.ligado;
});
on('rolar', data => {
  quietUntil = performance.now() + 150; // não devolve o próprio movimento
  go(window, scrollX, data.parte * span());
});
on('posicao?', () => {
  reporting = true; // há traço na tela: daqui em diante ele acompanha
  report();
});
on('rolar-por', ({ x, y, dx, dy }) => scrollerAt(x, y, dy > 0).scrollBy({ left: dx, top: dy, behavior: 'instant' }));
