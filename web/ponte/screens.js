/* As telas de uma página, achadas pelos menus dela. Roda fora da janela, na cópia que vira arquivo, menos `lit`. */
import { textOf } from './dom.js';

const CONTROLS = 'button, a[href^="#"], a:not([href]), [role=tab], [role=menuitem], [role=button]';
const NOT_A_SCREEN = ':disabled, [role=switch], [target=_blank], [type=submit]';
const MENU = 'nav, [role=tablist], [role=navigation], [role=menubar]';
const MENU_NAME = /(^|[-_ ])(nav|menu|tabs?|abas?|guias?|sidebar|lateral)([-_ ]|$)/i;
const LIT = '[aria-current]:not([aria-current=false]), [aria-selected=true], [aria-pressed=true]';
const LIT_NAME = /(^|\s)(is-)?(on|active|current|selected|ativ[oa]|atual|selecionad[oa])(\s|$)/i;
const POPUP = '[aria-haspopup]:not([aria-haspopup=false])';
const LONGEST = 40, // letras: mais que isso é uma frase, não o nome de uma tela
  MOST = 24,
  SLACK = 2; // px

const isLit = item => item.matches(LIT) || LIT_NAME.test(item.getAttribute('class') || '');
const nameOf = item => textOf(item) || item.getAttribute('aria-label') || '';
const middle = item => {
  const { x, y, width, height } = item.getBoundingClientRect();
  return { x: x + width / 2, y: y + height / 2, left: x, width };
};
function controls() {
  return [...document.querySelectorAll(CONTROLS)].filter(item => {
    if (item.matches(NOT_A_SCREEN) || !item.checkVisibility({ visibilityProperty: true, opacityProperty: true }))
      return false;
    const name = nameOf(item);
    return name && name.length <= LONGEST && middle(item).width > 0;
  });
}
/* os que a pessoa vê acesos: dizem em que tela ela está */
export const lit = () => controls().filter(isLit).map(nameOf);

const homeOf = item => (item.parentElement.localName === 'li' ? item.parentElement.parentElement : item.parentElement);
const isMenu = home =>
  Boolean(home.closest(MENU)) ||
  [home, home.parentElement].some(node => MENU_NAME.test(node?.getAttribute('class') || ''));

/* um menu, ou um grupo em que exatamente um está aceso */
function groups() {
  const all = controls(),
    homes = Map.groupBy(
      all.filter(item => !item.matches(POPUP)),
      homeOf,
    );
  const found = [...homes]
    .filter(([home, items]) => items.length > 1 && (isMenu(home) || items.filter(isLit).length === 1))
    .toSorted(([one], [other]) => isMenu(other) - isMenu(one)); // o menu vem primeiro
  if (!found.length) return [];
  /* "Ajuda" costuma ficar longe dos outros, no pé da mesma coluna */
  const main = found[0][1],
    taken = new Set(found.flatMap(([, items]) => items)),
    { left, width } = middle(main[0]);
  if (main.every(item => Math.abs(middle(item).left - left) <= SLACK)) {
    const near = (one, other) => Math.abs(one - other) <= SLACK;
    main.push(
      ...all.filter(item => !taken.has(item) && near(middle(item).left, left) && near(middle(item).width, width)),
    );
  }
  return found.map(([, items]) => items);
}

let list = [],
  last = null;
export function screens() {
  list = groups()
    .flatMap((items, grupo) => items.map(item => ({ nome: nameOf(item), grupo, aberta: isLit(item), ...middle(item) })))
    .slice(0, MOST);
  if (!list.length) list = [{ nome: document.title, grupo: 0, aberta: true, sozinha: true }];
  return list.map(({ nome, grupo, aberta }) => ({ nome, grupo, aberta }));
}

/* a página pode ter se refeito desde então: vale o de mesmo nome mais perto de onde ele estava */
function press(place) {
  const wanted = list[place],
    far = item => Math.hypot(middle(item).x - wanted.x, middle(item).y - wanted.y);
  controls()
    .filter(item => nameOf(item) === wanted.nome)
    .toSorted((one, other) => far(one) - far(other))[0]
    ?.click();
}
export function visit(place) {
  const wanted = list[place];
  if (wanted.sozinha) return;
  /* ao mudar de grupo, o anterior volta a como estava: "Sem mouse" não pode sair em todas as telas seguintes */
  if (last !== null && list[last].grupo !== wanted.grupo) {
    const first = list.findIndex(item => item.grupo === list[last].grupo && item.aberta);
    if (first >= 0) press(first);
  }
  if (last !== null || !wanted.aberta) press(place);
  last = place;
}

/* nada mais se mexe, fora o que gira para sempre */
export const still = () =>
  document
    .getAnimations()
    .every(motion => motion.playState !== 'running' || motion.effect.getComputedTiming().endTime === Infinity);

/* devolve ao retrato o que o HTML não guarda */
export function settle() {
  for (const node of document.querySelectorAll('[data-slate-modal]')) {
    node.close();
    node.showModal();
  }
  for (const node of document.querySelectorAll('[data-slate-scroll]')) {
    const [left, top] = node.dataset.slateScroll.split(' ');
    node.scrollTo({ left, top, behavior: 'instant' });
  }
}

/* no PDF, cada sombra borrada vira uma imagem transparente do tamanho da folha, e o leitor engasga a cada zoom */
export function lighten() {
  for (const node of document.querySelectorAll('*')) {
    const style = getComputedStyle(node);
    const set = (name, value) => node.style.setProperty(name, value, 'important');
    if (style.boxShadow !== 'none') {
      const sharp = style.boxShadow
        .split(/,(?![^(]*\))/)
        .filter(shadow => parseFloat(shadow.match(/-?[\d.]+px/g)?.[2]) === 0);
      set('box-shadow', sharp.join() || 'none');
    }
    if (style.textShadow !== 'none') set('text-shadow', 'none');
    if (/blur|shadow/.test(style.filter)) set('filter', 'none');
    if (style.backdropFilter && style.backdropFilter !== 'none') set('backdrop-filter', 'none');
  }
}
