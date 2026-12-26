/* Salvar em arquivo: a página inteira em HTML, para enviar, ou as telas dela em PDF ou imagens.
   As telas vêm de dois lugares: a que está aberta, do jeito que a pessoa a deixou, e as que os menus da página mostram,
   desenhadas uma a uma fora da janela. */
import { t } from './textos.js';
import { $, make, icon, picture, move, closable } from './dom.js';
import { read, act } from './api.js';
import { toast, guard } from './notices.js';
import { state, currentId, onLeave } from './state.js';
import { shown, mainFrame, askFrame } from './frames.js';

const box = $('save-box'),
  EXTRA = -1; // o grupo das que a pessoa foi buscar
let job = null; // { page, numero, lugar, formato, achadas, retratos, marcas, fim }
let away = false; // foi buscar uma tela na página: fechar a caixa não encerra a escolha

/* a página como está agora, se for ela que está na tela */
async function portrait(page) {
  const frame = shown('slot');
  if (page.id !== currentId() || !frame || frame !== mainFrame() || state.comparing !== null) return null;
  return askFrame(frame, { tipo: 'retrato?' }, 'retrato', 3000);
}

/* o que aparece, em ordem. A tela aberta toma o lugar da mesma tela no menu, senão ela viria duas vezes */
function screens() {
  const [open, ...extras] = job.retratos,
    found = job.achadas;
  const twin = open && found.find(item => item.grupo === 0 && open.acesas.includes(item.nome));
  const alone = found.length === 1; // a página não tem menu: a única tela é a própria
  const first =
    open && !twin ? [{ ...open, nome: found.length && !alone ? t('Como está agora') : job.page.title }] : [];
  const rest = open && alone ? [] : found;
  return [...first, ...rest.map(item => (item === twin ? { ...open, nome: item.nome, grupo: 0 } : item)), ...extras];
}
const isOn = item => job.marcas.get(item.chave) ?? item.grupo <= 0;
const chosen = () => screens().filter(isOn);

/* cada cartão nasce uma vez: refazer a lista faria as miniaturas piscarem */
function card(item) {
  const known = job.cartoes.get(item.chave);
  if (known) return known;
  const tick = make('input', { type: 'checkbox', onchange: () => mark([item], tick.checked) });
  const only = make('button', { className: 'only', type: 'button', onclick: () => markOnly(item) }, t('Só esta'));
  const view = make('div', { className: 'view' });
  const label = make('label', {}, view, make('div', {}, tick, icon('check'), make('span', {})));
  const node = make('li', {}, label, only);
  job.cartoes.set(item.chave, node);
  return node;
}
function dress(node, item) {
  const name = node.querySelector('span'),
    view = node.querySelector('.view');
  name.textContent = name.title = item.nome;
  node.querySelector('input').checked = isOn(item);
  node.classList.toggle('wait', !item.pronta);
  if (!item.pronta || view.firstChild) return;
  view.append(
    picture('/telas/' + job.lugar + '/' + item.arquivo, image =>
      move(image, { opacity: 0, transform: 'scale(1.02)' }, 220),
    ),
  );
}

function mark(items, on) {
  for (const item of items) job.marcas.set(item.chave, on);
  draw();
}
function markOnly(item) {
  mark(screens(), false);
  mark([item], true);
}

/* a seção também nasce uma vez: só o que mudou volta para a tela, senão cada miniatura que chega refaria todas */
function section(title) {
  const all = (label, on) =>
    make('button', { className: 'act', type: 'button', onclick: () => mark(part.items, on) }, label);
  const part = { items: [], order: '', buttons: [all(t('Todas'), true), all(t('Nenhuma'), false)], list: make('ul') };
  part.node = make('section', {}, make('header', {}, make('h3', {}, title), ...part.buttons), part.list);
  return part;
}
function fill(part, items) {
  const order = items.map(item => item.chave).join(' ');
  part.items = items;
  part.node.hidden = !items.length;
  part.buttons.forEach((button, off) => (button.disabled = items.every(item => isOn(item) === !off)));
  if (order !== part.order) {
    const known = new Set(part.list.children),
      first = !part.order;
    part.order = order;
    part.list.replaceChildren(...items.map(card));
    if (!first)
      for (const node of part.list.children)
        if (!known.has(node)) move(node, { opacity: 0, transform: 'translateY(6px)' }, 180);
  }
  for (const item of items) dress(card(item), item);
}

function progress(items, count) {
  if (job.fim) return t('{n} de {all} telas', { n: count, all: items.length });
  if (!job.achadas.length) return t('Procurando as telas da página…');
  return t('Preparando {n} de {all} telas…', { n: items.filter(item => item.pronta).length, all: items.length });
}

function draw() {
  if (!job) return;
  const items = screens(),
    count = chosen().length;
  fill(
    job.partes[0],
    items.filter(item => item.grupo <= 0),
  );
  fill(
    job.partes[1],
    items.filter(item => item.grupo > 0),
  );
  const whole = job.formato === 'html'; // vai a página, não as telas dela
  $('save-list').hidden = whole;
  $('save-whole').hidden = !whole;
  $('save-more').hidden = whole || job.page.id !== currentId();
  $('save-sum').textContent = whole ? '' : progress(items, count);
  const go = $('save-go');
  const known = job.fim || job.achadas.length > 0; // antes disso, a tela aberta pareceria ser a única
  go.disabled = job.salvando || (!whole && !(known && count && chosen().every(item => item.pronta)));
  go.textContent = job.salvando
    ? t('Salvando…')
    : whole
      ? t('Salvar HTML')
      : count === 1
        ? t('Salvar 1 tela')
        : t('Salvar {n} telas', { n: count });
  for (const button of $('save-kind').children)
    button.setAttribute('aria-pressed', String(button.value === job.formato));
}

/* a tela aberta entra na lista na hora; a imagem dela chega depois */
async function addPortrait(shot, nome) {
  const mine = job,
    item = { chave: 'r' + mine.retratos.length, acesas: shot.acesas, nome, grupo: EXTRA, pronta: false };
  mine.retratos.push(item);
  draw();
  const { html, largura, altura } = shot;
  try {
    const { lugar, numero, page } = mine;
    item.arquivo = (await act(page.id, 'retrato', { lugar, numero, html, largura, altura })).arquivo;
    item.pronta = true;
  } catch (error) {
    if (job !== mine) return; // fechou antes de ficar pronta
    mine.retratos.splice(mine.retratos.indexOf(item), 1);
    throw error;
  } finally {
    if (job === mine) draw();
  }
}

async function follow(mine) {
  let last = '';
  while (job === mine && !mine.fim) {
    const { telas, fim, erro } = await read('telas/' + mine.lugar);
    if (job !== mine) return;
    if (erro && !telas.length && !mine.retratos.length) throw new Error(erro);
    const now = JSON.stringify([telas, fim]);
    if (now !== last) {
      last = now;
      mine.achadas = telas.map(item => ({ ...item, chave: item.arquivo }));
      mine.fim = fim;
      draw();
    }
    if (!fim) await new Promise(resolve => setTimeout(resolve, 200));
  }
}
const orClose = work => async () => {
  try {
    await work();
  } catch (error) {
    box.close();
    throw error;
  }
};

export const saveAs = page =>
  guard(async () => {
    const shot = await portrait(page),
      numero = page.id === currentId() ? (state.pinned ?? page.live) : page.live,
      size = shot && { largura: shot.largura, altura: shot.altura };
    const { lugar } = await act(page.id, 'telas', { numero, ...size });
    job = { page, numero, lugar, formato: 'pdf', achadas: [], retratos: [], fim: false };
    Object.assign(job, {
      marcas: new Map(),
      cartoes: new Map(),
      partes: [section(t('Telas')), section(t('Outros estados'))],
    });
    $('save-list').replaceChildren(...job.partes.map(part => part.node));
    draw();
    box.showModal();
    $('save-go').focus();
    const mine = job;
    await Promise.all([
      guard(orClose(() => follow(mine)))(),
      shot && guard(() => addPortrait(shot, t('Como está agora')))(),
    ]);
  });

function forget() {
  if (!job) return;
  act(job.page.id, 'esquecer', { lugar: job.lugar }).catch(() => {}); // só o retrato: o resto serve para a próxima vez
  job = null;
}
box.addEventListener('close', () => {
  if (!away) forget();
});
closable(box, $('save-close'));

$('save-kind').onclick = event => {
  if (!event.target.value) return;
  const before = job.formato;
  job.formato = event.target.value;
  draw();
  if ((before === 'html') !== (job.formato === 'html'))
    move(job.formato === 'html' ? $('save-whole') : $('save-list'), { opacity: 0, transform: 'translateY(6px)' }, 180);
};
$('save-go').onclick = guard(
  orClose(async () => {
    const { page, lugar, formato } = job,
      items = chosen();
    job.salvando = true;
    draw();
    const telas = items.map(item => item.arquivo),
      nomes = items.map(item => item.nome);
    const { arquivo, pasta: folder } = await act(page.id, 'guardar', { lugar, telas, nomes, formato });
    box.close();
    const pasta = folder.split(/[\\/]/).at(-1);
    const open = (label, arquivo) => ({ label, action: guard(() => act(page.id, 'mostrar', { arquivo })) });
    if (formato === 'html')
      toast(t('HTML salvo em {pasta}', { pasta }), open(t('Abrir a pasta'), folder)); // é para enviar
    else if (formato === 'pdf') toast(t('PDF salvo em {pasta}', { pasta }), open(t('Abrir'), arquivo));
    else if (items.length === 1) toast(t('Imagem salva em {pasta}', { pasta }), open(t('Abrir'), arquivo));
    else toast(t('{n} imagens salvas em {pasta}', { n: items.length, pasta }), open(t('Abrir a pasta'), arquivo));
  }),
);

/* buscar uma tela que os menus não mostram: a caixa sai da frente, a pessoa chega lá e volta com ela */
function goAway(on) {
  away = on;
  $('catch').hidden = !on;
  if (on) box.close();
  else if (job) box.showModal();
}
$('save-more').onclick = () => goAway(true);
$('catch-back').onclick = () => goAway(false);
$('catch-add').onclick = guard(async () => {
  const shot = await portrait(job.page);
  goAway(false);
  if (!shot) throw new Error('retrato');
  const count = job.retratos.length;
  await addPortrait(
    shot,
    shot.acesas[0] ? t('{name}, outra', { name: shot.acesas[0] }) : t('Tela {n}', { n: count + 1 }),
  );
});
onLeave(() => {
  if (!away) return;
  away = false;
  $('catch').hidden = true;
  forget();
});
