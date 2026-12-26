/* Um elemento contado para quem vai mexer no código dele. */
import { t } from './textos.js';
import { path, textOf } from './dom.js';
import { isPlace, nodeOf } from './places.js';

const MAX_HTML = 1500;
const KINDS = [
  ['button, [role=button], input[type=submit], input[type=button]', t('Botão')],
  ['a[href]', t('Link')],
  ['h1, h2, h3, h4, h5, h6', t('Título')],
  ['img, svg, picture, canvas, video', t('Imagem')],
  ['input, textarea, select', t('Campo')],
  ['table', t('Tabela')],
  ['ul, ol', t('Lista')],
  ['nav', t('Menu')],
  ['header', t('Cabeçalho')],
  ['footer', t('Rodapé')],
];
const BLOCKS = 'div, section, article, button, input, svg, img, p, li';
const HEADINGS = 'h1, h2, h3, h4';
const TABS = '[aria-current]:not([aria-current=false], [aria-current=step]), [role=tab][aria-selected=true]';
const PRESSED = '[aria-pressed=true], [role=radio][aria-checked=true]';
const PLAIN = /^(none|normal|auto|static|visible|start|0px|0px 0px|rgba\(0, 0, 0, 0\)|normal normal)$/;

export function kindOf(element) {
  if (isPlace(element)) return element.kind;
  const known = KINDS.find(([selector]) => element.matches(selector));
  if (known) return known[1];
  return textOf(element) && !element.querySelector(BLOCKS) ? t('Texto') : t('Área');
}
export function nameOf(element) {
  if (isPlace(element)) return element.words.name;
  const text = textOf(element),
    title = element.querySelector(HEADINGS);
  return (element.getAttribute('aria-label') || (text.length <= 60 ? text : title ? textOf(title) : '')).slice(0, 80);
}
/* texto puro, sem outro elemento dentro: dá para trocar direto na tela */
export const editable = element => {
  if (isPlace(element)) return false;
  const text = textOf(element);
  return (
    Boolean(text) &&
    text.length <= 500 &&
    !element.matches('textarea, option, script, style') &&
    [...element.childNodes].every(node => node.nodeType === Node.TEXT_NODE)
  );
};

/* HTML sem miolo de SVG, script ou dado embutido */
function markup(element) {
  const copy = element.cloneNode(true);
  for (const svg of copy.querySelectorAll('svg')) svg.replaceChildren();
  for (const code of copy.querySelectorAll('script, style')) code.remove();
  if (copy.localName === 'svg' && copy.outerHTML.length > MAX_HTML) copy.replaceChildren();
  const html = copy.outerHTML.replace(/\s+/g, ' ').replace(/(src|href)="data:[^"]{80,}"/g, '$1="data:…"');
  return html.length > MAX_HTML ? html.slice(0, MAX_HTML - 20) + t('… (cortado)') : html;
}
const tidy = value =>
  value
    .replace(/\d+\.\d+px/g, size => Math.round(parseFloat(size) * 10) / 10 + 'px')
    .replace(
      /rgb\((\d+), (\d+), (\d+)\)/g,
      (_, r, g, b) => '#' + [r, g, b].map(n => (+n).toString(16).padStart(2, '0')).join(''),
    );
/* só o estilo que foge do padrão */
function looks(element) {
  const style = getComputedStyle(element),
    names = ['display', 'position', 'color', 'background-color', 'padding', 'margin', 'border-radius'];
  if (/flex|grid/.test(style.display)) names.push('gap', 'align-items', 'justify-content');
  if (style.borderTopWidth !== '0px') names.push('border-top');
  const font = [style.fontWeight, style.fontSize + '/' + style.lineHeight, style.fontFamily.split(',')[0]].join(' ');
  const rest = names
    .map(name => [name, style.getPropertyValue(name)])
    .filter(([, value]) => value && !PLAIN.test(value))
    .map(([name, value]) => [name, tidy(value)]);
  return ['font: ' + font, ...rest.map(pair => pair.join(': '))].join('; ').slice(0, 500);
}
function measure(element) {
  const box = element.getBoundingClientRect(),
    [width, height, x, y] = [box.width, box.height, box.left + scrollX, box.top + scrollY].map(Math.round);
  return t('{width}×{height} em x {x}, y {y}', { width, height, x, y });
}
export function describe(item) {
  const element = nodeOf(item),
    place = isPlace(item);
  return {
    seletor: path(element),
    trecho: place ? '' : textOf(element).slice(0, 300),
    html: place ? element.cloneNode(false).outerHTML.slice(0, MAX_HTML) : markup(element),
    especie: kindOf(item),
    medida: measure(item),
    estilo: looks(element),
    lugar: place ? item.words.detail : '',
  };
}

/* há outra coisa por cima dele: a pessoa não está vendo */
function covered(element) {
  const box = element.getBoundingClientRect(),
    top = document.elementFromPoint(box.left + box.width / 2, box.top + box.height / 2);
  return Boolean(top) && !top.contains(element) && !element.contains(top);
}
const seenNames = (selector, size, most) =>
  [...document.querySelectorAll(selector)]
    .filter(item => item.checkVisibility() && !covered(item))
    .map(item => textOf(item).slice(0, size))
    .filter(Boolean)
    .slice(0, most)
    .join(', ');
export const tabs = () => seenNames(TABS, 40, 3);

/* onde se está: a aba aberta e o título logo acima do elemento */
function landmarks(element) {
  const open = tabs();
  const above = [...document.querySelectorAll(HEADINGS)]
    .filter(
      title =>
        title.checkVisibility() &&
        !covered(title) &&
        title !== element &&
        title.compareDocumentPosition(element) & Node.DOCUMENT_POSITION_FOLLOWING,
    )
    .at(-1);
  return [
    open && t('aba aberta: {open}', { open }),
    above && t('abaixo do título “{title}”', { title: textOf(above).slice(0, 60) }),
  ];
}
/* o mesmo endereço pode cair noutra coisa quando a página está em outra tela */
export const sameScreen = (element, tela, contexto) =>
  (!tela || tela === tabs()) && (!contexto || landmarks(element).every(mark => !mark || contexto.includes(mark)));

/* em que pé a página estava: aba aberta, título acima do elemento, tamanho da tela e rolagem */
export function context(item) {
  const [open, above] = landmarks(nodeOf(item)),
    pressed = seenNames(PRESSED, 30, 6);
  return [
    open,
    pressed && t('ligado: {pressed}', { pressed }),
    above,
    t('tela {width}×{height}', { width: innerWidth, height: innerHeight }),
    scrollY > 0 && t('rolada {y}px', { y: Math.round(scrollY) }),
  ]
    .filter(Boolean)
    .join('; ');
}
