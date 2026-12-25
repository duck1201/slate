/* Pergunta do Claude sobre a página aberta. Não prende ninguém: dá para guardar e responder depois, ou nem aqui. */
import { t } from '../textos.js';
import { $, make, shorten } from '../dom.js';
import { act } from '../api.js';
import { host } from '../host.js';
import { toast, guard } from '../notices.js';
import { state, current, currentId, render, onRender, onLeave } from '../state.js';
import { mainFrame, askFrame, tellPage, onArrival } from '../frames.js';
import { refresh, visit } from '../updates.js';
import { place, movable } from './placement.js';

const folded = new Set(), // guardadas para depois
  known = new Set(); // já anunciadas
let drawn = '', // a pergunta que está montada na caixa
  chosen = '', // o estilo da resposta que está sendo enviada
  started = false;

const pending = page => (state.pinned === null && state.comparing === null && page?.question) || null;
const show = (css, olhando = false) => tellPage({ tipo: 'provar', css, olhando });

function answerRow(question, { text, css }, place) {
  const row = make('button', { type: 'button', onclick: () => reply(question, { escolha: place }, css) }, text);
  if (css !== undefined && question.answers.some(item => item.css)) {
    row.onpointerenter = row.onfocus = () => show(css, true);
    row.onpointerleave = row.onblur = () => show('');
  }
  return row;
}
const reply = guard(async (question, answer, css = '') => {
  const id = currentId();
  for (const button of $('question').querySelectorAll('button')) button.disabled = true;
  chosen = css; // a notícia de que ela foi respondida pode chegar antes da confirmação
  try {
    const { ouvindo } = await act(id, 'responder', { token: question.token, ...answer });
    toast(ouvindo ? t('Resposta enviada ao Claude') : t('Resposta guardada. Nenhuma sessão está esperando'));
    close(css); // fica como a pessoa escolheu até a versão nova chegar
  } catch (error) {
    close();
    throw error;
  } finally {
    chosen = '';
    await refresh();
  }
});

function build(question) {
  drawn = question.token;
  $('question-text').textContent = question.text;
  $('question-answers').replaceChildren(...question.answers.map((item, place) => answerRow(question, item, place)));
  $('question-try').hidden = !question.answers.some(item => item.css);
  $('question-own').value = '';
  $('question-any').disabled = $('question-close').disabled = $('question-send').disabled = false;
  $('question-any').onclick = () => reply(question, {});
  $('question').onsubmit = event => {
    event.preventDefault();
    const texto = $('question-own').value.trim();
    if (texto) reply(question, { texto });
    else $('question-own').focus();
  };
}
/* perto do lugar de que ela fala, quando a página já está de pé para dizer onde é */
async function open(page, question) {
  if (!mainFrame()?.src.endsWith('/a/' + page.id + '/' + page.live + '/')) return; // ainda está chegando: onArrival volta aqui
  build(question);
  const spot = await askFrame(mainFrame(), { tipo: 'localizar', seletor: question.where }, 'lugar');
  if (drawn !== question.token || folded.has(question.token)) return;
  $('question').hidden = false;
  place($('question'), { caixa: spot?.caixa });
}
function close(css = '') {
  if (!drawn) return;
  drawn = '';
  $('question').hidden = true;
  show(css);
  tellPage({ tipo: 'destacar' });
}
/* devolve se havia o que guardar */
export function foldQuestion() {
  if (!drawn) return false;
  folded.add(drawn);
  close();
  render();
  return true;
}

function draw(page) {
  const question = pending(page);
  if (drawn && drawn !== question?.token) close(chosen);
  $('asked').hidden = !question || !folded.has(question.token);
  if (question && !drawn && !folded.has(question.token)) guard(open)(page, question);
}
/* a de outra página só avisa; com a pessoa em outra janela, quem avisa é o sistema */
function announce() {
  const first = !started; // o que já estava lá quando a janela abriu não é novidade
  started = true;
  for (const page of state.pages) {
    const { token, text } = page.question || {};
    if (!token || known.has(token)) continue;
    known.add(token);
    if (page.id !== currentId() && !first)
      toast(t('Pergunta em {title}', { title: shorten(page.title, 40) }), {
        label: t('Abrir'),
        action: guard(() => visit(page.id)),
      });
    if (!document.hasFocus() && !first) host.notify(page, t('O Claude perguntou: {text}', { text }));
  }
}
onRender(page => {
  announce();
  draw(page);
});
onArrival(() => {
  if (drawn) close(); // a página é outra: o lugar e a prova precisam ser refeitos
  draw(current());
});
onLeave(() => close());

$('question-close').onclick = foldQuestion;
$('asked').onclick = () => {
  folded.delete(current().question?.token);
  render();
};
movable($('question'), $('question').querySelector('.top'));
