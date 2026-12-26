/* Pedir mudança: apontar na página, escrever e enviar. */
import { t } from '../textos.js';
import { $, shorten } from '../dom.js';
import { host } from '../host.js';
import { toast, hideToast, guard } from '../notices.js';
import { state, current, currentId, render, compare, onRender, onLeave } from '../state.js';
import { tellPage, onMessage, onArrival } from '../frames.js';
import { addDraft, draftsOf, sendDrafts } from './requests.js';
import { clearInk, hasInk, keepInk, onInk, startDrawing } from './ink.js';
import { recipient, forgetRecipient, pickRecipient } from './recipient.js';
import { place, movable } from './placement.js';
import { keepScene, forgetScenes, photosFor } from './scenes.js';

const MAX_ELEMENTS = 20;
const ELEMENT_KEYS = ['seletor', 'trecho', 'html', 'especie', 'medida', 'estilo', 'tela', 'lugar'];
/* picking: escolhendo na página. target: o que foi escolhido, com a caixa aberta */
export const asking = { picking: false, target: null };
const ONLY_INK = t('Veja o desenho na foto'); // quem só riscou também pode enviar
/* quando há algo no lugar da página (as opções), o pedido é sobre isso: a função devolve { nome, contexto,
   opcao, apontavel } */
let subject = () => null;
export const askAbout = reader => {
  subject = reader;
};

/* o botão da barra liga e desliga: diz sempre o que o clique vai fazer */
export function drawAsk() {
  $('ask').querySelector('span').textContent = asking.picking ? t('Cancelar') : subject()?.botao || t('Pedir mudança');
  $('ask')
    .querySelector('use')
    .setAttribute('href', asking.picking ? '#i-close' : '#i-point');
}
function drawHint(total, screens = 1) {
  const saved = draftsOf(currentId()).length;
  $('hint').firstElementChild.textContent = total
    ? screens > 1
      ? t('{n} escolhidos em {screens} telas', { n: total, screens })
      : total > 1
        ? t('{n} escolhidos. Troque de tela e marque mais com Ctrl', { n: total })
        : t('1 escolhido. Troque de tela e marque mais com Ctrl')
    : saved
      ? t('Guardado. Clique em mais um, ou envie')
      : t('Clique no que quer mudar, ou arraste em volta. Ctrl marca vários');
  $('hint-done').hidden = !total;
  $('hint-all').hidden = Boolean(total);
}
function setPicking(on) {
  asking.picking = on;
  $('ask').setAttribute('aria-pressed', String(on));
  $('hint').hidden = !on;
  drawHint(0);
  drawAsk();
  if (on) hideToast();
}
const mark = () => document.body.classList.toggle('asking', asking.picking || Boolean(asking.target));

let drawAfter = false; // pediu o lápis com elementos marcados: a caixa abre com eles e já riscando
function reset() {
  asking.target = null;
  forgetScenes();
  forgetRecipient();
  drawAfter = false;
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
function pickOnPage() {
  setPicking(true);
  mark();
  tellPage({ tipo: 'escolher', ligado: true });
}
export function startAsking() {
  if (state.comparing !== null) compare(current().live);
  reset();
  if (subject()?.apontavel === false) return compose([]);
  pickOnPage();
}
/* clicou no lugar errado: volta a escolher, e o que já foi escrito ou riscado continua */
function pickAgain() {
  asking.target = null;
  $('composer').hidden = true;
  pickOnPage();
}
/* fechar a caixa com texto ou desenho não joga nada fora */
export function cancelAsking() {
  const text = $('wish').value,
    wish = asking.target,
    drawn = hasInk(),
    restoreInk = keepInk();
  stopAsking();
  if (!wish || (!text.trim() && !drawn)) return;
  toast(t('Pedido fechado sem enviar'), {
    page: currentId(),
    label: t('Voltar a ele'),
    action: () => {
      asking.target = wish;
      $('wish').value = text;
      showComposer();
      outline();
      if (drawn) restoreInk();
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
  const to = recipient(),
    on = Boolean((to || current())?.ouvindo);
  $('wish').placeholder = to ? t('Comentário, se quiser') : t('O que você quer mudar aqui?');
  $('wish-status').classList.toggle('on', on);
  $('wish-status').textContent = to
    ? on
      ? t('Para “{title}”', { title: shorten(to.title, 28) })
      : t('Para “{title}”, que não está esperando', { title: shorten(to.title, 28) })
    : on
      ? t('O Claude está esperando')
      : t('Nenhuma sessão esperando');
  const waiting = draftsOf(currentId()).length;
  $('composer').querySelector('.main').textContent = waiting ? t('Enviar {n}', { n: waiting + 1 }) : t('Enviar');
  $('composer').classList.toggle('empty', !$('wish').value.trim() && !hasInk() && !recipient());
}

function describe(elementos, seen) {
  if (!elementos.length) return [subject()?.nome || t('A página toda'), ''];
  const names = elementos.map((_, place) => ({
    kind: String(seen.especies?.[place] || t('Elemento')).slice(0, 20),
    name: String(seen.nomes?.[place] || ''),
  }));
  return elementos.length > 1
    ? [t('{n} elementos', { n: elementos.length }), names.map(item => item.name || item.kind).join(', ')]
    : [names[0].kind, names[0].name && (/“/.test(names[0].name) ? names[0].name : '“' + names[0].name + '”')];
}
function compose(elementos, seen = {}) {
  const stay = !$('composer').hidden, // mudar a seleção não tira a caixa do lugar
    one = elementos.length === 1,
    about = subject();
  if (!elementos.length) tellPage({ tipo: 'escolher', ligado: false });
  setPicking(false);
  asking.target = {
    elementos,
    versao: state.pinned ?? current().live,
    contexto: [about?.contexto, seen.contexto].filter(Boolean).join('; '),
    cenas: seen.cenas || [],
    opcao: about?.opcao || '',
    editavel: Boolean(seen.editavel) && state.pinned === null && !about,
    trecho: one ? elementos[0].trecho : '',
  };
  const [kind, name] = describe(elementos, seen);
  $('wish-kind').textContent = kind;
  $('composer').querySelector('label').textContent = name;
  $('wish-again').hidden = about?.apontavel === false;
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
  const pedido = $('wish').value.trim() || (hasInk() ? ONLY_INK : ''),
    id = currentId(),
    wish = asking.target;
  if (!wish || $('composer').hidden) return false;
  if (!pedido && !recipient()) {
    $('wish').focus();
    return false;
  }
  $('composer').classList.add('now'); // sai da frente na hora, senão aparece na foto
  $('composer').hidden = true;
  const drawn = hasInk(),
    para = recipient()?.id || '', // se a pessoa sair da página durante a foto, o destino já teria sido esquecido
    { cenas, ...rest } = wish,
    [foto = '', ...fotos] = await photosFor(cenas, drawn);
  $('composer').classList.remove('now');
  addDraft(id, { ...rest, para, pedido, foto, fotos, rabisco: drawn && Boolean(foto) });
  return id === currentId();
}
const send = guard(async () => {
  if (!(await keepWish())) return;
  stopAsking();
  await sendDrafts();
});
const sendSaved = guard(async () => {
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
const scenesOf = data => (Array.isArray(data.cenas) ? data.cenas.filter(Number.isInteger) : []);
onMessage(
  'parcial',
  whileAsking(data => {
    const cenas = scenesOf(data);
    drawHint(Number(data.total) || 0, cenas.length);
    keepScene(data.cena);
  }),
);
onMessage(
  'escolhido',
  whileAsking(data => {
    if (!Array.isArray(data.elementos) || !data.elementos.length) return;
    compose(
      data.elementos
        .slice(0, MAX_ELEMENTS)
        .map(item => Object.fromEntries(ELEMENT_KEYS.map(key => [key, String(item?.[key] ?? '')]))),
      { ...data, cenas: scenesOf(data) },
    );
    if (scenesOf(data).length > 1) keepScene(data.cena);
    if (drawAfter) startDrawing();
    drawAfter = false;
  }),
);
onArrival(() => {
  if (asking.picking) pickOnPage();
  if (asking.target) outline();
});
onRender(page => {
  if (!page) return stopAsking();
  drawAsk();
  if (!$('composer').hidden) drawStatus();
});
onLeave(stopAsking);

$('wish-cancel').onclick = cancelAsking;
$('wish-again').onclick = pickAgain;
$('hint-done').onclick = () => tellPage({ tipo: 'concluir' });
$('send').onclick = sendSaved;
$('hint-all').onclick = () => compose([]);
/* desenhar não pede um elemento antes: abre a caixa e já entrega o lápis */
$('hint-draw').onclick = () => {
  if (!$('hint-done').hidden) {
    drawAfter = true;
    return tellPage({ tipo: 'concluir' });
  }
  compose([]);
  startDrawing();
};
$('hint-draw').hidden = !host.canPhotograph;
movable($('composer'), $('composer').querySelector('.top'));
onInk(drawStatus);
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
$('wish-to').onclick = event =>
  pickRecipient($('wish-to'), event, () => {
    drawStatus();
    $('wish').focus();
  });
$('composer').onsubmit = event => {
  event.preventDefault();
  send();
};
addEventListener('keydown', event => {
  if (event.key === 'Enter' && asking.picking && !event.target.closest?.('button, input'))
    tellPage({ tipo: 'concluir' });
});
