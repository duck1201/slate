/* A lixeira. O que foi apagado espera aqui até a pessoa recuperar ou apagar de vez. */
import { t, language } from './textos.js';
import { $, make, icon, move, closable } from './dom.js';
import { age } from './time.js';
import { read, act } from './api.js';
import { toast, guard } from './notices.js';
import { state, seen, onRender } from './state.js';
import { visit } from './updates.js';

const box = $('trash-box'),
  list = $('trash-list');
let pages = []; // o que está na tela: esvaziar só apaga isto
let giveUp = null; // desiste da confirmação aberta

const units = ['kilobyte', 'megabyte', 'gigabyte'];
function weight(bytes) {
  const place = Math.min(Math.max(Math.floor(Math.log10(Math.max(bytes, 1)) / 3) - 1, 0), units.length - 1);
  const options = { style: 'unit', unit: units[place], maximumFractionDigits: place ? 1 : 0 };
  const amount = Math.max(bytes / 1000 ** (place + 1), place ? 0 : 1);
  return new Intl.NumberFormat(language === 'pt' ? 'pt-BR' : language, options).format(amount);
}
const total = () => weight(pages.reduce((sum, page) => sum + page.tamanho, 0));

/* um erro aparece na barra, que a caixa cobre */
const safely = work =>
  guard(async () => {
    try {
      await work();
    } catch (error) {
      box.close();
      throw error;
    }
  });

/* apagar não tem volta: o primeiro clique só troca os botões. "Cancelar" cai onde estava o ponteiro, para um clique
   duplo não apagar nada */
function confirming(calm, opener, label, erase, tell = () => {}) {
  const cancel = make('button', { className: 'act cancel', type: 'button', onclick: () => giveUp?.() }, t('Cancelar'));
  const sure = make(
    'div',
    { className: 'sure', hidden: true },
    make('button', { className: 'act danger', type: 'button', onclick: safely(erase) }, label),
    cancel,
  );
  const swap = asking => {
    calm.hidden = asking;
    sure.hidden = !asking;
    tell(asking);
  };
  opener.onclick = () => {
    giveUp?.();
    giveUp = () => {
      giveUp = null;
      swap(false);
      opener.focus();
    };
    swap(true);
    cancel.focus();
  };
  return sure;
}

/* outra janela ou sessão pode ter chegado antes: para quem apaga, dá no mesmo */
const erase = page =>
  act(page.id, 'eliminar').catch(error => {
    if (error.status !== 404) throw error;
  });

function cover(page) {
  const picture = page.capa ? make('img', { src: '/capa/' + page.id + '/' + page.live, alt: '' }) : icon('page');
  return make('div', { className: 'cover' }, picture);
}
function about(page) {
  const when = age(page.deleted || page.updated).long;
  return [
    ...(page.project ? [make('i', {}, page.project)] : []),
    make('i', {}, t('Apagada {when}', { when: when.charAt(0).toLowerCase() + when.slice(1) })),
    make('i', {}, weight(page.tamanho)),
  ];
}
function row(page) {
  const info = make('small', {}, ...about(page));
  const recover = make(
    'button',
    {
      className: 'act recover',
      type: 'button',
      onclick: safely(async () => {
        await act(page.id, 'recuperar');
        box.close();
        seen.set(page.id, page.live);
        await visit(page.id);
        toast(t('Página recuperada'));
      }),
    },
    t('Recuperar'),
  );
  const opener = make(
    'button',
    {
      className: 'icon erase',
      type: 'button',
      title: t('Apagar de vez'),
      ariaLabel: t('Apagar “{title}” de vez', page),
    },
    icon('trash'),
  );
  const calm = make('div', {}, recover, opener);
  const sure = confirming(
    calm,
    opener,
    t('Apagar de vez'),
    async () => {
      await erase(page);
      leave(item);
      pages = pages.filter(other => other !== page);
      update();
    },
    asking => info.replaceChildren(...(asking ? [t('Não dá para desfazer')] : about(page))),
  );
  const text = make('div', { className: 'text' }, make('span', { title: page.title }, page.title), info);
  const item = make('li', {}, cover(page), text, calm, sure);
  item.dataset.page = page.id;
  return item;
}

/* as de baixo sobem até o lugar da que saiu */
function leave(item) {
  const below = [...list.children].slice([...list.children].indexOf(item) + 1);
  const tops = below.map(node => node.getBoundingClientRect().top);
  item.remove();
  below.forEach((node, place) =>
    move(node, { transform: `translateY(${tops[place] - node.getBoundingClientRect().top}px)`, opacity: 1 }, 160),
  );
  (below[0] || list.lastElementChild)?.querySelector('.recover').focus();
}

/* o que depende de quantas sobraram */
function update() {
  giveUp = null;
  const count = pages.length;
  $('trash-sum').textContent = !count
    ? ''
    : count > 1
      ? t('{n} páginas, {size}', { n: count, size: total() })
      : t('1 página, {size}', { size: total() });
  $('trash-none').hidden = count > 0;
  $('trash-foot').hidden = count < 2; // com uma só, o botão da linha já faz isso
  if (!count) $('trash-close').focus();
  const calm = make('div', {}),
    note = make('p', {}),
    opener = make('button', { id: 'trash-empty', className: 'act danger', type: 'button' }, t('Esvaziar a lixeira'));
  calm.append(opener);
  const sure = confirming(
    calm,
    opener,
    t('Apagar tudo'),
    async () => {
      for (const page of pages) await erase(page);
      pages = [];
      list.replaceChildren();
      update();
    },
    asking => {
      note.textContent = asking ? t('Apagar as {n} páginas? Não dá para desfazer', { n: count }) : '';
    },
  );
  $('trash-foot').replaceChildren(note, calm, sure);
  $('empty-trash').hidden = !count;
}

const open = guard(async () => {
  pages = await read('lixeira');
  list.replaceChildren(...pages.map(row));
  update();
  box.showModal();
  $('trash-close').focus();
});
$('trash').onclick = open;
$('empty-trash').onclick = open;

closable(box, $('trash-close'));
/* Esc desiste primeiro da confirmação, depois fecha */
box.addEventListener('cancel', event => {
  if (!giveUp) return;
  event.preventDefault();
  giveUp();
});

/* sem página nenhuma não há lista, nem o botão que mora nela */
onRender(async page => {
  if (page || !state.pages) return;
  $('empty-trash').hidden = !(await read('lixeira').catch(() => [])).length;
});
