/* Escolher elementos para um pedido. Quem escreve e envia é a janela: daqui só sai o que foi apontado.
   Clique simples escolhe um e termina. Com Ctrl se marcam vários, e o clique simples volta a ser da página:
   dá para trocar de tela, marcar mais e mandar tudo num pedido só. */
import { find, textOf } from './dom.js';
import { say, on } from './talk.js';
import { context, editable, sameScreen } from './describe.js';
import { note, infoOf, sceneNow, forget, onScreen } from './scenes.js';
import { isPlace, findGap, findRegion, switchedOff } from './places.js';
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
  if (!list.length) forget();
  chosen = list;
  hovered = null;
  outline(chosen);
}
function setPicking(on) {
  picking = on;
  drag = null;
  clearTimeout(settling);
  over = null;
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
/* no vazio, o assunto é o vão. O mesmo vão continua sendo ele enquanto o mouse anda lá dentro */
function subjectAt({ target, clientX: x, clientY: y }) {
  const element = subject(switchedOff(target, x, y) ?? target);
  const same = [hovered, ...chosen].find(
    item => isPlace(item) && item.element === element && holds(item, { clientX: x, clientY: y }),
  );
  return same ?? findGap(element, x, y) ?? element;
}
/* um elemento em volta que seja visivelmente maior; invólucros do mesmo tamanho não contam */
function outer(element) {
  if (isPlace(element)) return element.element;
  const box = element.getBoundingClientRect();
  for (let node = element.parentElement; node && node !== document.documentElement; node = node.parentElement) {
    const other = node.getBoundingClientRect();
    if (other.width > box.width + 6 || other.height > box.height + 6) return node;
  }
  return null;
}

/* já há algo marcado e o Ctrl está solto: o clique é da página */
const armed = event => event.ctrlKey || !chosen.length;
let waiting = null; // o último movimento ainda não visto: um por quadro basta
function hover(event) {
  if (!waiting) requestAnimationFrame(see);
  waiting = event;
}
function see() {
  const event = waiting;
  waiting = null;
  if (!picking) return;
  if (drag && drag.pulled(event)) return outline(chosen, (hovered = findRegion(drag.box(event))));
  const free = !armed(event);
  document.documentElement.style.cursor = free ? '' : 'crosshair';
  if (free) return rest(null);
  last = event;
  if (event.target === over && (!hovered || holds(hovered, event))) return; // continua nele, ou já esperando por ele
  over = event.target;
  clearTimeout(settling);
  settling = setTimeout(() => {
    if (waiting)
      over = null; // há movimento mais novo por ver: a espera recomeça nele
    else rest(picking ? subjectAt(last) : null);
  }, SETTLE);
  if (hovered && performance.now() - (leftAt ||= performance.now()) > LINGER) outline(chosen, (hovered = null));
}
/* passar por cima não acende nada: o contorno espera o mouse pousar, e o antigo não fica para trás. Só o contorno
   espera: o clique pega na hora o que está embaixo */
const SETTLE = 70,
  LINGER = 160;
let over = null, // onde o mouse está
  last = null, // o último movimento visto
  settling = 0,
  leftAt = 0;
function holds(item, { clientX: x, clientY: y }) {
  const box = item.getBoundingClientRect();
  return x >= box.left && x <= box.right && y >= box.top && y <= box.bottom;
}
function rest(element) {
  clearTimeout(settling);
  leftAt = 0;
  if (!element) over = null;
  if (element === hovered) return;
  hovered = element;
  outline(chosen, hovered);
}
/* arrastar cerca uma região. Menos que isto ainda é um clique */
const PULL = 8;
let drag = null;
const startDrag = ({ clientX: x, clientY: y }) => ({
  pulled: event => Math.hypot(event.clientX - x, event.clientY - y) > PULL,
  box: ({ clientX, clientY }) => ({
    left: Math.max(0, Math.min(x, clientX)),
    top: Math.max(0, Math.min(y, clientY)),
    right: Math.min(innerWidth, Math.max(x, clientX)),
    bottom: Math.min(innerHeight, Math.max(y, clientY)),
  }),
});
function pick(event) {
  const region = drag?.pulled(event) && findRegion(drag.box(event));
  drag = null;
  const element = region || subjectAt(event),
    had = chosen.includes(element);
  point = event.clientX || event.clientY ? { x: event.clientX, y: event.clientY } : null;
  inner = [];
  if (!event.ctrlKey) chosen = [...chosen.filter(item => item !== element), element];
  else if (!had) chosen = [...chosen, element].slice(-MAX_ELEMENTS);
  else if (picking || chosen.length > 1) chosen = chosen.filter(item => item !== element);
  if (chosen.includes(element)) note(element, chosen);
  if (!event.ctrlKey || !picking) return finish();
  outline(chosen, hovered);
  say({ tipo: 'parcial', total: chosen.length, cenas: scenes(), cena: sceneNow(chosen) });
}
const scenes = () => [...new Set(chosen.map(item => infoOf(item, chosen).cena))];
function finish() {
  if (!chosen.length) return;
  const last = chosen.at(-1),
    one = chosen.length === 1,
    { left, top, right, bottom } = last.getBoundingClientRect(),
    infos = chosen.map(item => infoOf(item, chosen));
  pickedAt = performance.now();
  setPicking(false);
  choose(chosen);
  say({
    tipo: 'escolhido',
    elementos: infos,
    especies: infos.map(info => info.especie),
    nomes: infos.map(info => info.nome),
    cenas: scenes(),
    cena: sceneNow(chosen),
    contexto: context(last),
    maior: one && Boolean(outer(last)),
    menor: one && inner.length > 0,
    editavel: one && editable(last),
    caixa: onScreen(last) ? { left, top, right, bottom } : null,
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
  const ours = picking ? armed(event) : asking && event.ctrlKey;
  if (!ours && !swallow) return;
  event.preventDefault();
  event.stopImmediatePropagation();
  if (event.type === 'pointerdown' && ours && !event.button) drag = startDrag(event);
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
/* escolhidos com Ctrl esperam: a caixa só abre quando a pessoa diz que terminou */
addEventListener(
  'keydown',
  event => {
    if (!picking || event.key !== 'Enter' || !chosen.length) return;
    event.preventDefault();
    event.stopImmediatePropagation();
    finish();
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
on('cena?', () => say({ tipo: 'cena', cena: sceneNow(chosen) }));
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
on('destacar', ({ seletores = [], telas = [], contexto, rolar, caixa }) => {
  const elements = seletores
    .map(find)
    .filter((element, place) => element && sameScreen(element, telas[place], contexto));
  if (rolar) elements[0]?.scrollIntoView({ block: 'center', behavior: 'instant' });
  setAsking(Boolean(caixa)); // só com a caixa aberta o Ctrl+clique é nosso
  choose(elements);
});
