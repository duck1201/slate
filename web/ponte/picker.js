/* Escolher elementos para um pedido. Quem escreve e envia é a janela: daqui só sai o que foi apontado. */
import { find, textOf } from './dom.js';
import { say, on } from './talk.js';
import { describe, context, kindOf, nameOf, editable } from './describe.js';
import { outline } from './outline.js';
import { reportScroll } from './scroll.js';

const MAX_ELEMENTS = 20,
  DOUBLE_CLICK = 420;
let picking = false; // o próximo clique escolhe
let asking = false; // a caixa do pedido está aberta: Ctrl ainda soma
let chosen = [],
  hovered = null;
let inner = []; // por onde "maior" passou, para "menor" voltar
let point = null,
  pickedAt = -Infinity,
  swallow = false;

function setAsking(on) {
  asking = on;
  reportScroll(on);
}
function choose(list) {
  chosen = list;
  hovered = null;
  outline(chosen);
}
function setPicking(on) {
  picking = on;
  if (on) setAsking(true);
  document.documentElement.style.cursor = on ? 'crosshair' : '';
  (on ? addEventListener : removeEventListener)('pointermove', hover, true);
}

/* ícone dentro de botão ou link é o botão; desenho solto é a imagem inteira, não um traço dela */
function subject(element) {
  const drawing = element.closest?.('svg'),
    control = drawing?.parentElement?.closest('button, a, [role=button]');
  return control && textOf(control).length <= 80 ? control : drawing || element;
}
/* um elemento em volta que seja visivelmente maior; invólucros do mesmo tamanho não contam */
function outer(element) {
  const box = element.getBoundingClientRect();
  for (let node = element.parentElement; node && node !== document.documentElement; node = node.parentElement) {
    const other = node.getBoundingClientRect();
    if (other.width > box.width + 6 || other.height > box.height + 6) return node;
  }
  return null;
}

function hover(event) {
  if (chosen.length && !event.ctrlKey) return finish(); // soltou o Ctrl sem a página perceber
  const element = subject(event.target);
  if (element === hovered) return;
  hovered = element;
  outline(chosen, hovered);
}
function pick(event) {
  const element = subject(event.target),
    had = chosen.includes(element);
  point = event.clientX || event.clientY ? { x: event.clientX, y: event.clientY } : null;
  inner = [];
  if (!event.ctrlKey) chosen = [...chosen.filter(item => item !== element), element];
  else if (!had) chosen = [...chosen, element].slice(-MAX_ELEMENTS);
  else if (picking || chosen.length > 1) chosen = chosen.filter(item => item !== element);
  if (!event.ctrlKey || !picking) return finish();
  outline(chosen, hovered);
  say({ tipo: 'parcial', total: chosen.length });
}
function finish() {
  if (!chosen.length) return;
  const last = chosen.at(-1),
    one = chosen.length === 1,
    { left, top, right, bottom } = last.getBoundingClientRect();
  pickedAt = performance.now();
  setPicking(false);
  choose(chosen);
  say({
    tipo: 'escolhido',
    elementos: chosen.map(describe),
    especies: chosen.map(kindOf),
    nomes: chosen.map(nameOf),
    contexto: context(last),
    maior: one && Boolean(outer(last)),
    menor: one && inner.length > 0,
    editavel: one && editable(last),
    caixa: { left, top, right, bottom },
    ponto: point,
  });
}

/* botão desativado não recebe clique, só eventos de ponteiro: a escolha acontece no pointerup, e o
   clique que vem depois é engolido. Clique sem ponteiro (teclado) também vale */
function intercept(event) {
  if (event.type === 'pointerdown') {
    const again = !picking && !event.ctrlKey && chosen.length === 1 && performance.now() - pickedAt < DOUBLE_CLICK;
    swallow = again;
    if (again) say({ tipo: 'dois-cliques' }); // a caixa já abriu, e ele quer editar o texto
  }
  const ours = picking || (asking && event.ctrlKey);
  if (!ours && !swallow) return;
  event.preventDefault();
  event.stopImmediatePropagation();
  if (event.type === 'pointerup' && ours && !event.button) {
    swallow = true;
    pick(event);
  } else if (event.type === 'click') {
    if (!swallow) pick(event);
    swallow = false;
  }
}
for (const name of ['pointerdown', 'pointerup', 'mousedown', 'mouseup', 'dblclick', 'click'])
  addEventListener(name, intercept, true);
addEventListener(
  'keyup',
  event => {
    if (picking && event.key === 'Control') finish();
  },
  true,
);
addEventListener(
  'keydown',
  event => {
    if (!asking || event.key !== 'Escape') return;
    event.preventDefault();
    event.stopImmediatePropagation();
    say({ tipo: 'sair' });
  },
  true,
);

on('escolher', ({ ligado }) => {
  setAsking(ligado);
  setPicking(ligado);
  choose([]);
});
on('concluir', () => {
  if (picking) finish();
});
on('ajustar', ({ maior }) => {
  if (chosen.length !== 1) return;
  const next = maior ? outer(chosen[0]) : inner.pop();
  if (!next) return;
  if (maior) inner.push(chosen[0]);
  chosen = [next];
  finish();
});
on('destacar', ({ seletores = [], rolar, caixa }) => {
  const elements = seletores.map(find).filter(Boolean);
  if (rolar) elements[0]?.scrollIntoView({ block: 'center', behavior: 'instant' });
  setAsking(Boolean(caixa)); // só com a caixa aberta o Ctrl+clique é nosso
  choose(elements);
});
