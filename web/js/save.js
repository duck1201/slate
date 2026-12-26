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

function section(title, items) {
  const all = (label, on) =>
    make(
      'button',
      {
        className: 'act',
        type: 'button',
        disabled: items.every(item => isOn(item) === on),
        onclick: () => mark(items, on),
      },
      label,
    );
  return make(
    'section',
    {},
    make('header', {}, make('h3', {}, title), all(t('Todas'), true), all(t('Nenhuma'), false)),
    make('ul', {}, ...items.map(card)),
  );
}

function draw() {
  if (!job) return;
  const items = screens(),
    count = chosen().length,
    focus = document.activeElement;
  const states = items.filter(item => item.grupo > 0),
    main = items.filter(item => item.grupo <= 0);
  const before = new Set($('save-list').querySelectorAll('li'));
  $('save-list').replaceChildren(
    section(t('Telas'), main),
    ...(states.length ? [section(t('Outros estados'), states)] : []),
  );
  for (const item of items) dress(card(item), item);
  if (before.size)
    for (const node of $('save-list').querySelectorAll('li'))
      if (!before.has(node)) move(node, { opacity: 0, transform: 'translateY(6px)' }, 180);
  if (focus?.isConnected && box.contains(focus)) focus.focus({ preventScroll: true });
  const whole = job.formato === 'html'; // vai a página, não as telas dela
  $('save-list').hidden = whole;
  $('save-whole').hidden = !whole;
  $('save-more').hidden = whole || job.page.id !== currentId();
  $('save-sum').textContent = whole
    ? ''
    : job.fim
      ? t('{n} de {all} telas', { n: count, all: items.length })
      : t('Procurando as telas da página…');
  const go = $('save-go');
  go.disabled = job.salvando || (!whole && !(count && chosen().every(item => item.pronta)));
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
  while (job === mine && !mine.fim) {
    await new Promise(resolve => setTimeout(resolve, 250));
    if (job !== mine) return;
    const { telas, fim, erro } = await read('telas/' + mine.lugar);
    if (job !== mine) return;
    mine.achadas = telas.map(item => ({ ...item, chave: item.arquivo }));
    mine.fim = fim;
    if (erro && !telas.length && !mine.retratos.length) throw new Error(erro);
    draw();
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
    Object.assign(job, { marcas: new Map(), cartoes: new Map() });
    $('save-list').replaceChildren();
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
  act(job.page.id, 'esquecer', { lugar: job.lugar }).catch(() => {}); // a pasta também some ao abrir a janela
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
