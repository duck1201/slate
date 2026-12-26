/* Peças de DOM, texto e movimento. Não conhece o Slate. */
export const $ = id => document.getElementById(id);
export const icon = name => {
  const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
  const use = document.createElementNS('http://www.w3.org/2000/svg', 'use');
  use.setAttribute('href', '#i-' + name);
  svg.append(use);
  return svg;
};
export function make(tag, props, ...children) {
  const node = Object.assign(document.createElement(tag), props);
  node.append(...children);
  return node;
}
/* Imagem que o programa acabou de desenhar. Se não vier, tenta de novo; até lá fica escondida, nunca quebrada */
export function picture(src, arrived) {
  const image = make('img', { src, alt: '', hidden: true });
  let tries = 0;
  image.onload = () => {
    image.hidden = false;
    arrived?.(image);
  };
  image.onerror = () => {
    if (tries++ < 5) setTimeout(() => (image.src = src + '?' + tries), 400 * tries);
  };
  return image;
}
export const plain = text => text.normalize('NFD').replace(/\p{M}/gu, '').toLowerCase();
export const capital = text => text.charAt(0).toUpperCase() + text.slice(1);
export const shorten = (text, size) => (text.length > size ? text.slice(0, size - 1) + '…' : text);

/* caixa que fecha no X e no clique fora dela */
export function closable(box, button) {
  button.onclick = () => box.close();
  box.addEventListener('click', event => {
    if (event.target === box) box.close();
  });
}

export const narrow = matchMedia('(max-width: 720px)');
export const calm = matchMedia('(prefers-reduced-motion: reduce)');
export const EASE = 'cubic-bezier(.23, 1, .32, 1)';
/* uma volta só de layout: o elemento já está no lugar final e o movimento é só transform e opacity */
export const move = (node, from, ms = 200, easing = EASE) =>
  calm.matches ? null : node.animate([from, { transform: 'none', opacity: 1 }], { duration: ms, easing });
