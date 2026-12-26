/* Menu e painel flutuantes: um por vez, presos ao botão que abriu. */
import { $, make } from './dom.js';

let menuOwner = null;
export const menuOf = owner => menuOwner === owner;
export const menuInside = selector => Boolean(menuOwner?.closest(selector));

/* menus */
export function closeMenu(refocus) {
  if (!menuOwner) return;
  const owner = menuOwner;
  menuOwner = null;
  $('menu').hidden = true;
  $('menu').dispatchEvent(new Event('close'));
  owner.setAttribute('aria-expanded', 'false');
  owner.closest('li')?.classList.remove('open');
  if (refocus) owner.focus();
}
export function openMenu(owner, items, event, panel) {
  if (menuOwner === owner) return closeMenu(true);
  closeMenu();
  menuOwner = owner;
  owner.setAttribute('aria-expanded', 'true');
  owner.closest('li')?.classList.add('open');
  const menu = $('menu');
  menu.className = event.detail || event.type === 'contextmenu' ? 'pointer' : ''; // pelo teclado abre seco
  menu.classList.toggle('panel', Boolean(panel));
  menu.setAttribute('role', panel ? 'dialog' : 'menu');
  menu.replaceChildren(...items);
  menu.hidden = false;
  const box = owner.getBoundingClientRect(),
    at = event.type === 'contextmenu';
  const left = at ? event.clientX : box.left,
    top = at ? event.clientY : box.bottom + 4;
  const fromRight = left + menu.offsetWidth > innerWidth - 8;
  menu.style.left = Math.max(8, fromRight ? (at ? left : box.right) - menu.offsetWidth : left) + 'px';
  menu.style.top = Math.max(8, Math.min(top, innerHeight - menu.offsetHeight - 8)) + 'px';
  menu.style.transformOrigin = 'top ' + (fromRight ? 'right' : 'left');
  (menu.querySelector('[aria-checked="true"]') || menu.querySelector('button'))?.focus({ preventScroll: true });
}
export function menuItem(label, action, danger, keys) {
  const item = make(
    'button',
    {
      className: danger ? 'danger' : '',
      onclick: () => {
        closeMenu(true);
        action();
      },
    },
    label,
  );
  item.setAttribute('role', 'menuitem');
  if (keys) item.append(make('kbd', {}, keys));
  return item;
}

$('menu').onkeydown = event => {
  if ($('menu').classList.contains('panel')) {
    if (event.key === 'Escape') closeMenu(true);
    return;
  }
  const items = [...$('menu').children],
    place = items.indexOf(document.activeElement);
  const to = {
    ArrowDown: (place + 1) % items.length,
    ArrowUp: (place - 1 + items.length) % items.length,
    Home: 0,
    End: items.length - 1,
  }[event.key];
  if (to !== undefined) {
    event.preventDefault();
    items[to].focus();
  }
  if (event.key === 'Escape' || event.key === 'Tab') {
    event.preventDefault();
    closeMenu(true);
  }
};
addEventListener('pointerdown', event => {
  if (menuOwner && !$('menu').contains(event.target) && !menuOwner.contains(event.target)) closeMenu();
});
addEventListener('blur', () => closeMenu());
