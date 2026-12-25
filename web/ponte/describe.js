/* Um elemento contado para quem vai mexer no código dele. */
import { path, textOf } from './dom.js';

const MAX_HTML = 1500;
const KINDS = [
  ['button, [role=button], input[type=submit], input[type=button]', 'Botão'],
  ['a[href]', 'Link'],
  ['h1, h2, h3, h4, h5, h6', 'Título'],
  ['img, svg, picture, canvas, video', 'Imagem'],
  ['input, textarea, select', 'Campo'],
  ['table', 'Tabela'],
  ['ul, ol', 'Lista'],
  ['nav', 'Menu'],
  ['header', 'Cabeçalho'],
  ['footer', 'Rodapé'],
];
const BLOCKS = 'div, section, article, button, input, svg, img, p, li';
const HEADINGS = 'h1, h2, h3, h4';
const TABS = '[aria-current]:not([aria-current=false]), [role=tab][aria-selected=true]';
const PLAIN = /^(none|normal|auto|static|visible|start|0px|0px 0px|rgba\(0, 0, 0, 0\)|normal normal)$/;

export function kindOf(element) {
  const known = KINDS.find(([selector]) => element.matches(selector));
  if (known) return known[1];
  return textOf(element) && !element.querySelector(BLOCKS) ? 'Texto' : 'Área';
}
export function nameOf(element) {
  const text = textOf(element),
    title = element.querySelector(HEADINGS);
  return (element.getAttribute('aria-label') || (text.length <= 60 ? text : title ? textOf(title) : '')).slice(0, 80);
}
/* texto puro, sem outro elemento dentro: dá para trocar direto na tela */
export const editable = element => {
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
  return html.length > MAX_HTML ? html.slice(0, MAX_HTML - 20) + '… (cortado)' : html;
}
/* só o estilo que foge do padrão */
function looks(element) {
  const style = getComputedStyle(element),
    names = ['display', 'position', 'color', 'background-color', 'padding', 'margin', 'border-radius'];
  if (/flex|grid/.test(style.display)) names.push('gap', 'align-items', 'justify-content');
  if (style.borderTopWidth !== '0px') names.push('border-top');
  const font = [style.fontWeight, style.fontSize + '/' + style.lineHeight, style.fontFamily.split(',')[0]].join(' ');
  const rest = names
    .map(name => [name, style.getPropertyValue(name)])
    .filter(([, value]) => value && !PLAIN.test(value));
  return ['font: ' + font, ...rest.map(pair => pair.join(': '))].join('; ').slice(0, 500);
}
function measure(element) {
  const box = element.getBoundingClientRect(),
    [width, height, x, y] = [box.width, box.height, box.left + scrollX, box.top + scrollY].map(Math.round);
  return width + '×' + height + ' em x ' + x + ', y ' + y;
}
export const describe = element => ({
  seletor: path(element),
  trecho: textOf(element).slice(0, 300),
  html: markup(element),
  especie: kindOf(element),
  medida: measure(element),
  estilo: looks(element),
});

/* em que pé a página estava: aba aberta, título acima do elemento, tamanho da tela e rolagem */
export function context(element) {
  const tabs = [...document.querySelectorAll(TABS)]
    .map(item => textOf(item).slice(0, 40))
    .filter(Boolean)
    .slice(0, 3);
  const above = [...document.querySelectorAll(HEADINGS)]
    .filter(
      title =>
        title.offsetParent &&
        title !== element &&
        title.compareDocumentPosition(element) & Node.DOCUMENT_POSITION_FOLLOWING,
    )
    .at(-1);
  return [
    tabs.length && 'aba aberta: ' + tabs.join(', '),
    above && 'abaixo do título “' + textOf(above).slice(0, 60) + '”',
    'tela ' + innerWidth + '×' + innerHeight,
    scrollY > 0 && 'rolada ' + Math.round(scrollY) + 'px',
  ]
    .filter(Boolean)
    .join('; ');
}
