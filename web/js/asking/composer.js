/* Pedir mudança: apontar na página, escrever e enviar. */
import { $ } from '../dom.js';
import { host } from '../host.js';
import { toast, hideToast, guard } from '../notices.js';
import { state, current, currentId, render, compare, onRender, onLeave } from '../state.js';
import { tellPage, onMessage, onArrival } from '../frames.js';
import { addDraft, sendDrafts } from './requests.js';
import { clearInk, hasInk } from './ink.js';
import { place } from './placement.js';

const MAX_ELEMENTS = 20;
const ELEMENT_KEYS = ['seletor', 'trecho', 'html', 'especie', 'medida', 'estilo'];
/* picking: escolhendo na página. target: o que foi escolhido, com a caixa aberta */
export const asking = { picking: false, target: null };
/* quando há algo no lugar da página (as opções), o pedido é sobre isso: a função devolve o contexto */
let subject = () => '';
export const askAbout = reader => {
  subject = reader;
};

function drawHint(total) {
  $('hint').firstElementChild.textContent = !total
    ? 'Clique no que quer mudar. Ctrl escolhe vários'
    : total + (total > 1 ? ' escolhidos' : ' escolhido') + '. Solte o Ctrl para escrever';
}
function setPicking(on) {
  asking.picking = on;
  $('ask').setAttribute('aria-pressed', String(on));
  $('hint').hidden = !on;
  drawHint(0);
  if (on) hideToast();
}
const mark = () => document.body.classList.toggle('asking', asking.picking || Boolean(asking.target));

function reset() {
  asking.target = null;
  $('composer').hidden = true;
  $('wish').value = '';
  clearInk();
}
export function stopAsking() {
  if (!asking.picking && !asking.target) return;
  setPicking(false);
  reset();
  mark();
  tellPage({ tipo: 'escolher', ligado: false });
}
export function startAsking() {
  if (state.comparing !== null) compare(current().live);
  reset();
  const contexto = subject();
  if (contexto) return compose([], { contexto });
  setPicking(true);
  mark();
  tellPage({ tipo: 'escolher', ligado: true });
}
/* fechar a caixa com texto escrito não joga o texto fora */
export function cancelAsking() {
  const text = $('wish').value,
    wish = asking.target;
  stopAsking();
  if (!wish || !text.trim()) return;
  toast('Pedido fechado sem enviar', {
    page: currentId(),
    label: 'Voltar a ele',
    action: () => {
      asking.target = wish;
      $('wish').value = text;
      showComposer();
      outline();
    },
  });
}
export const toggleAsking = () => (asking.picking || asking.target ? cancelAsking() : startAsking());

const outline = () =>
  tellPage({ tipo: 'destacar', caixa: true, seletores: asking.target.elementos.map(item => item.seletor) });
function showComposer() {
  $('composer').hidden = false;
  mark();
  drawStatus();
  $('wish').focus();
}
/* antes de enviar: há alguém do outro lado, e há o que enviar? */
function drawStatus() {
  const on = Boolean(current()?.ouvindo);
  $('wish-status').classList.toggle('on', on);
  $('wish-status').textContent = on ? 'O Claude está esperando' : 'Nenhuma sessão esperando. O pedido fica guardado';
  $('composer').classList.toggle('empty', !$('wish').value.trim());
}

function describe(elementos, seen) {
  if (!elementos.length) return ['A página toda', ''];
  const names = elementos.map((_, place) => ({
    kind: String(seen.especies?.[place] || 'Elemento').slice(0, 20),
    name: String(seen.nomes?.[place] || ''),
  }));
  return elementos.length > 1
    ? [elementos.length + ' elementos', names.map(item => item.name || item.kind).join(', ')]
    : [names[0].kind, names[0].name && '“' + names[0].name + '”'];
}
function compose(elementos, seen = {}) {
  const stay = !$('composer').hidden,
    one = elementos.length === 1; // mudar a seleção não tira a caixa do lugar
  if (!elementos.length) tellPage({ tipo: 'escolher', ligado: false });
  setPicking(false);
  asking.target = {
    elementos,
    versao: state.pinned ?? current().live,
    contexto: String(seen.contexto || ''),
    editavel: Boolean(seen.editavel) && state.pinned === null,
    trecho: one ? elementos[0].trecho : '',
  };
  const [kind, name] = describe(elementos, seen);
  $('wish-kind').textContent = kind;
  $('composer').querySelector('label').textContent = name;
  $('wish-less').hidden = $('wish-wide').hidden = !one;
  $('wish-less').disabled = !seen.menor;
  $('wish-wide').disabled = !seen.maior;
  $('wish-text').hidden = !asking.target.editavel;
  $('wish-draw').hidden = !host.canPhotograph;
  showComposer();
  if (!stay) place($('composer'), seen);
}

/* o escrito vira rascunho, com a foto do que está na tela. Devolve se ainda estamos na mesma página */
async function keepWish() {
  const pedido = $('wish').value.trim(),
    id = currentId(),
    wish = asking.target;
  if (!wish || $('composer').hidden) return false;
  if (!pedido) {
    $('wish').focus();
    return false;
  }
  $('composer').classList.add('now'); // sai da frente na hora, senão aparece na foto
  $('composer').hidden = true;
  const drawn = hasInk(),
    foto = await host.photograph($('stage').getBoundingClientRect());
  $('composer').classList.remove('now');
  addDraft(id, { ...wish, pedido, foto, rabisco: drawn && Boolean(foto) });
  return id === currentId();
}
const send = guard(async () => {
  if (!(await keepWish())) return;
  stopAsking();
  await sendDrafts();
});
const another = guard(async () => {
  if (await keepWish()) {
    startAsking();
    render();
  }
});

/* a página só é ouvida sobre escolhas enquanto a pessoa está escolhendo */
const whileAsking = handler => (data, _, main) => {
  if (main && (asking.picking || asking.target?.elementos.length)) handler(data);
};
onMessage('sair', whileAsking(cancelAsking));
onMessage(
  'parcial',
  whileAsking(data => drawHint(Number(data.total) || 0)),
);
onMessage(
  'escolhido',
  whileAsking(data => {
    if (!Array.isArray(data.elementos) || !data.elementos.length) return;
    compose(
      data.elementos
        .slice(0, MAX_ELEMENTS)
        .map(item => Object.fromEntries(ELEMENT_KEYS.map(key => [key, String(item?.[key] ?? '')]))),
      data,
    );
  }),
);
onArrival(() => {
  if (asking.picking) tellPage({ tipo: 'escolher', ligado: true });
  if (asking.target) outline();
});
onRender(page => {
  if (!page) return stopAsking();
  if (!$('composer').hidden) drawStatus();
});
onLeave(stopAsking);

$('hint-out').onclick = $('wish-cancel').onclick = cancelAsking;
$('hint-all').onclick = () => compose([]);
$('wish').oninput = drawStatus;
$('wish').onkeydown = event => {
  if (event.key === 'Enter' && !event.shiftKey && !event.isComposing) {
    event.preventDefault();
    $('composer').requestSubmit();
  }
};
$('wish-wide').onclick = () => tellPage({ tipo: 'ajustar', maior: true });
$('wish-less').onclick = () => tellPage({ tipo: 'ajustar', maior: false });
$('wish-more').onclick = another;
$('composer').onsubmit = event => {
  event.preventDefault();
  send();
};
addEventListener('keyup', event => {
  if (event.key === 'Control' && asking.picking) tellPage({ tipo: 'concluir' });
});
