/* A barra de cima: título, menu de ações e, na janela do Slate, os botões e o arrasto dela. */
import { $, make, icon } from './dom.js';
import { host } from './host.js';
import { current, onRender } from './state.js';
import { openMenu, menuItem } from './menus.js';
import { pageMenu } from './actions.js';
import { shortcut } from './shortcuts.js';

const CONTROLS = {
  minimize: ['minimizar', 'Minimizar'],
  maximize: ['maximizar', 'Maximizar'],
  close: ['fechar', 'Fechar'],
};

onRender(page => {
  document.body.classList.toggle('bare', !page);
  document.title = page ? page.title : 'Slate';
  $('stage').hidden = !page;
  $('empty').hidden = Boolean(page);
  if (page) $('title').textContent = $('title').title = page.title;
});

$('toggle').onclick = () => shortcut('lista');
$('help-open').onclick = () => shortcut('ajuda');
$('ask').onclick = () => shortcut('pedir');
$('more').onclick = event =>
  openMenu(
    $('more'),
    [
      menuItem('Recarregar', () => shortcut('recarregar'), false, 'Ctrl R'),
      menuItem('Tela cheia', () => shortcut('cheia'), false, 'F11'),
      menuItem('Ajuda e atalhos', () => shortcut('ajuda'), false, 'F1'),
      ...pageMenu(current(), $('more')),
    ],
    event,
  );

if (host.controls) {
  $('controls').append(
    ...host.controls.map(name => {
      const [action, label] = CONTROLS[name],
        button = make('button', { className: 'icon', title: label, onclick: () => host.control(action) }, icon(name));
      button.setAttribute('aria-label', label);
      return button;
    }),
  );
  $('controls').hidden = !host.controls.length;
}
if (host.ownBar) {
  const PULL = 4; // menos que isto ainda é um clique
  let held = null;
  $('bar').onpointerdown = event => {
    held = event.button || event.target.closest('button') ? null : event;
  };
  $('bar').onpointermove = event => {
    if (!held || !(event.buttons & 1)) return;
    if (Math.max(Math.abs(event.clientX - held.clientX), Math.abs(event.clientY - held.clientY)) <= PULL) return;
    held = null;
    host.drag();
  };
  $('bar').ondblclick = event => {
    if (!event.target.closest('button')) host.control('maximizar');
  };
}
