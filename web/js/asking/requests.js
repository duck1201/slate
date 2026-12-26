/* Os pedidos de uma página: rascunhos, enviados e o painel que mostra os dois. */
import { t } from '../textos.js';
import { $, make, icon, shorten } from '../dom.js';
import { act } from '../api.js';
import { toast, guard } from '../notices.js';
import { current, find, render, onRender } from '../state.js';
import { tellPage } from '../frames.js';
import { openMenu, closeMenu, menuOf } from '../menus.js';

let showDone = false; // a pessoa abriu os feitos
const drafts = new Map(); // id da página: pedidos escritos e não enviados
export const draftsOf = id => drafts.get(id) || [];
/* escolher uma opção ou responder só avisa a sessão: não é pedido */
export const asked = page => (page.pedidos || []).filter(item => !item.tipo);

export function loadDrafts(pages) {
  for (const page of pages) if (page.rascunhos?.length) drafts.set(page.id, page.rascunhos);
}
/* vão também para o disco: fechar a janela não apaga nada */
export function setDrafts(id, items) {
  drafts.set(id, items);
  guard(() => act(id, 'rascunhos', items))();
}
export const addDraft = (id, wish) => setDrafts(id, [...draftsOf(id), wish]);

/* cada leva tem uma versão e um destino: a sessão desta página ou a de outra */
export const sendDrafts = guard(async () => {
  const page = current(),
    items = draftsOf(page.id);
  if (!items.length) return;
  let reply, para;
  for (const pedidos of Object.values(Object.groupBy(items, item => item.versao + ' ' + (item.para || '')))) {
    para = pedidos[0].para || '';
    reply = await act(page.id, 'pedir', { numero: pedidos[0].versao, pedidos, para });
    setDrafts(
      page.id,
      draftsOf(page.id).filter(item => !pedidos.includes(item)),
    );
    keepRequests(page.id, reply.pedidos);
  }
  render();
  const target = find(para) || page,
    where = para
      ? t('Enviado para a sessão de “{title}”', { title: shorten(target.title, 30) })
      : t('Pedido enviado ao Claude');
  if (reply.ouvindo) toast(items.length > 1 ? t('{n} pedidos enviados ao Claude', { n: items.length }) : where);
  else
    toast(t('Guardado. Nenhuma sessão está esperando'), {
      label: t('Copiar mensagem para o Claude'),
      action: guard(() =>
        navigator.clipboard.writeText(t('Atenda os pedidos da página {id} no Slate', { id: target.id })),
      ),
    });
});
/* a lista pode ter sido relida enquanto a resposta vinha: vale o objeto que está em uso */
function keepRequests(id, items) {
  const page = find(id);
  if (page) page.pedidos = items;
}

/* rascunho ou já enviado. O que veio de outra página não tem o que contornar nesta */
const elementsOf = item => (item.origem ? [] : item.elementos || [item, ...(item.mais || [])]);
function about(item) {
  if (item.origem) return ' · ' + t('Veio de “{title}”', { title: shorten(item.origem.title, 40) });
  if (item.para)
    return ' · ' + t('Para “{title}”', { title: shorten(find(item.para)?.title || t('outra página'), 40) });
  const count = elementsOf(item).length;
  return count > 1
    ? ' · ' + t('{n} elementos', { n: count })
    : item.trecho
      ? ' · “' + item.trecho.slice(0, 60) + '”'
      : '';
}
/* o texto vira campo no próprio lugar. Sair dele salva; só o Esc desiste */
function rewrite(line, item, save) {
  const field = make('textarea', { value: item.pedido, maxLength: 4000, ariaLabel: t('Texto do pedido') });
  let open = true;
  const end = keep => {
    if (!open) return;
    open = false;
    const text = field.value.trim();
    field.remove(); // antes de redesenhar: o painel não se refaz com um campo aberto
    if (keep && text && text !== item.pedido) save(text);
    else render();
  };
  field.onblur = () => end(true);
  field.onkeydown = event => {
    event.stopPropagation(); // Esc aqui desiste do texto, não fecha o painel
    if (event.isComposing || !(event.key === 'Escape' || (event.key === 'Enter' && !event.shiftKey))) return;
    event.preventDefault();
    end(event.key === 'Enter');
  };
  line.replaceChildren(field);
  field.focus();
  field.select();
}
/* contorna na página o que o pedido aponta, se ela ainda estiver na mesma tela */
let marked = false;
function mark(elements, contexto) {
  marked = true;
  tellPage({
    tipo: 'destacar',
    rolar: true,
    seletores: elements.map(element => element.seletor),
    telas: elements.map(element => element.tela),
    contexto: elements.length > 1 ? '' : contexto, // com vários, o título é o do último
  });
}
/* a linha pode sumir com o mouse em cima, e aí ninguém avisa que ele saiu */
function unmark() {
  if (marked) tellPage({ tipo: 'destacar' });
  marked = false;
}
$('menu').addEventListener('close', unmark);

function row(item, status, { save, label, drop } = {}) {
  const line = make(
    'li',
    {},
    make('p', {}, item.pedido || t('Sem comentário'), make('small', {}, status + about(item))),
  );
  if (drop) line.append(make('button', { onclick: drop }, label));
  if (save)
    line.append(
      make('button', { onclick: () => rewrite(line, item, save), title: t('Mudar o texto do pedido') }, t('Editar')),
    );
  if (item.estado === 'feito') return line; // fala de uma versão que já passou: o lugar pode ser outro
  line.onpointerenter = () =>
    mark(
      elementsOf(item).filter(element => element.seletor),
      item.contexto,
    );
  line.onpointerleave = unmark;
  return line;
}

const rewriteDraft = (page, item) => pedido => {
  setDrafts(
    page.id,
    draftsOf(page.id).map(other => (other === item ? { ...item, pedido } : other)),
  );
  render();
};
const rewriteSent = (page, item) =>
  guard(async pedido => {
    try {
      keepRequests(page.id, (await act(page.id, 'reescrever', { numero: item.n, pedido })).pedidos);
    } finally {
      render();
    }
  });
const drop = (page, item) => () => {
  const before = draftsOf(page.id);
  setDrafts(
    page.id,
    before.filter(other => other !== item),
  );
  render();
  toast(t('Pedido tirado'), {
    page: page.id,
    label: t('Desfazer'),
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
    toast(t('Pedido descartado'), {
      page: page.id,
      label: t('Desfazer'),
      action: guard(async () => {
        keepRequests(page.id, (await act(page.id, 'devolver', { numero: item.n })).pedidos);
        render();
      }),
    });
  });

/* com pedido aberto, o que já foi resolvido sai da frente, mas dá para conferir */
const folded = rows =>
  make(
    'details',
    { open: showDone, ontoggle: event => (showDone = event.target.open) },
    make('summary', {}, rows.length > 1 ? t('Últimos {n} feitos', { n: rows.length }) : t('1 feito'), icon('down')),
    make('ul', {}, ...rows),
  );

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
      ? t('Com o Claude')
      : page.ouvindo
        ? t('Chegando ao Claude')
        : t('Guardado, nenhuma sessão esperando');
  const list = make(
    'ul',
    {},
    ...waiting.map(item =>
      row(item, t('Ainda não enviado'), { save: rewriteDraft(page, item), label: t('Tirar'), drop: drop(page, item) }),
    ),
    ...open.map(item =>
      row(item, status(item), {
        save: item.estado === 'novo' && rewriteSent(page, item), // depois de lido, a mudança não chegaria ao Claude
        label: t('Descartar'),
        drop: discard(page, item),
      }),
    ),
  );
  const past = done.map(item => row(item, t('Feito na v{n}', { n: item.feito_em })));
  if (!list.childElementCount) list.append(...past);
  else if (past.length) list.append(make('li', { className: 'done' }, folded(past)));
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
          t('Enviar {n}', { n: waiting.length }),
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
    ? t('{n} para enviar', { n: waiting })
    : open
      ? open > 1
        ? t('{n} pedidos abertos', { n: open })
        : t('1 pedido aberto')
      : t('Pedidos');
  chip.append(icon('down'));
  $('send').hidden = !waiting;
  if (!menuOf(chip)) return;
  if ($('menu').querySelector('textarea')) return; // no meio de uma edição
  unmark();
  if (any) $('menu').replaceChildren(...panel(page));
  else closeMenu();
});
$('requests').onclick = event => openMenu($('requests'), panel(current()), event, true);
