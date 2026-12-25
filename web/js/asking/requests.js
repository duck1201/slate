/* Os pedidos de uma página: rascunhos, enviados e o painel que mostra os dois. */
import { $, make } from '../dom.js';
import { act } from '../api.js';
import { toast, guard } from '../notices.js';
import { current, find, render, onRender } from '../state.js';
import { tellPage } from '../frames.js';
import { openMenu, closeMenu, menuOf } from '../menus.js';

const drafts = new Map(); // id da página: pedidos escritos e não enviados
export const draftsOf = id => drafts.get(id) || [];
/* escolher uma opção só avisa a sessão: não é pedido */
export const asked = page => (page.pedidos || []).filter(item => item.tipo !== 'escolha');

export function loadDrafts(pages) {
  for (const page of pages) if (page.rascunhos?.length) drafts.set(page.id, page.rascunhos);
}
/* vão também para o disco: fechar a janela não apaga nada */
export function setDrafts(id, items) {
  drafts.set(id, items);
  guard(() => act(id, 'rascunhos', items))();
}
export const addDraft = (id, wish) => setDrafts(id, [...draftsOf(id), wish]);

export const sendDrafts = guard(async () => {
  const page = current(),
    items = draftsOf(page.id);
  if (!items.length) return;
  let reply;
  for (const numero of new Set(items.map(item => item.versao))) {
    reply = await act(page.id, 'pedir', { numero, pedidos: items.filter(item => item.versao === numero) });
    setDrafts(
      page.id,
      draftsOf(page.id).filter(item => item.versao !== numero),
    );
    keepRequests(page.id, reply.pedidos);
  }
  render();
  if (reply.ouvindo)
    toast(items.length > 1 ? items.length + ' pedidos enviados ao Claude' : 'Pedido enviado ao Claude');
  else
    toast('Guardado. Nenhuma sessão está esperando', {
      label: 'Copiar mensagem para o Claude',
      action: guard(() => navigator.clipboard.writeText('Atenda os pedidos da página ' + page.id + ' no Slate')),
    });
});
/* a lista pode ter sido relida enquanto a resposta vinha: vale o objeto que está em uso */
function keepRequests(id, items) {
  const page = find(id);
  if (page) page.pedidos = items;
}

const elementsOf = item => item.elementos || [item, ...(item.mais || [])]; // rascunho ou já enviado
function about(item) {
  const count = elementsOf(item).length;
  return count > 1 ? ' · ' + count + ' elementos' : item.trecho ? ' · “' + item.trecho.slice(0, 60) + '”' : '';
}
function row(item, status, label, action) {
  const line = make('li', {}, make('p', {}, item.pedido, make('small', {}, status + about(item))));
  if (label) line.append(make('button', { onclick: action }, label));
  line.onpointerenter = () =>
    tellPage({
      tipo: 'destacar',
      rolar: true,
      seletores: elementsOf(item)
        .map(element => element.seletor)
        .filter(Boolean),
    });
  line.onpointerleave = () => tellPage({ tipo: 'destacar' });
  return line;
}

const drop = (page, item) => () => {
  const before = draftsOf(page.id);
  setDrafts(
    page.id,
    before.filter(other => other !== item),
  );
  render();
  toast('Pedido tirado', {
    page: page.id,
    label: 'Desfazer',
    action: () => {
      setDrafts(page.id, before);
      render();
    },
  });
};
const discard = (page, item) =>
  guard(async () => {
    keepRequests(page.id, (await act(page.id, 'descartar', { numero: item.n })).pedidos);
    render();
    toast('Pedido descartado', {
      page: page.id,
      label: 'Desfazer',
      action: guard(async () => {
        keepRequests(page.id, (await act(page.id, 'devolver', { numero: item.n })).pedidos);
        render();
      }),
    });
  });

function panel(page) {
  const waiting = draftsOf(page.id),
    sent = asked(page);
  const open = sent.filter(item => item.estado !== 'feito'),
    done = sent
      .filter(item => item.estado === 'feito')
      .slice(-5)
      .toReversed();
  const status = item =>
    item.estado === 'entregue'
      ? 'Com o Claude'
      : page.ouvindo
        ? 'Chegando ao Claude'
        : 'Guardado, nenhuma sessão esperando';
  const list = make(
    'ul',
    {},
    ...waiting.map(item => row(item, 'Ainda não enviado', 'Tirar', drop(page, item))),
    ...open.map(item => row(item, status(item), 'Descartar', discard(page, item))),
    ...done.map(item => row(item, 'Feito na v' + item.feito_em)),
  );
  return waiting.length
    ? [
        list,
        make(
          'button',
          {
            onclick: () => {
              closeMenu();
              sendDrafts();
            },
          },
          'Enviar ' + waiting.length,
        ),
      ]
    : [list];
}

onRender(page => {
  if (!page) return;
  const waiting = draftsOf(page.id).length,
    sent = asked(page),
    open = sent.filter(item => item.estado !== 'feito').length;
  const chip = $('requests'),
    any = waiting || sent.length;
  chip.hidden = !any;
  chip.classList.toggle('waiting', waiting > 0);
  chip.textContent = waiting
    ? waiting + ' para enviar'
    : open
      ? open + (open > 1 ? ' pedidos abertos' : ' pedido aberto')
      : 'Pedidos';
  if (!menuOf(chip)) return;
  if (any) $('menu').replaceChildren(...panel(page));
  else closeMenu();
});
$('requests').onclick = event => openMenu($('requests'), panel(current()), event, true);
