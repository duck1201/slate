/* Em que tela cada elemento foi marcado. Uma cena é um conjunto de marcados que cabe na mesma foto: trocar de
   aba, ou rolar até um sair da vista, abre outra. O que foi visto fica anotado, porque a tela pode sumir. */
import { describe, nameOf, tabs } from './describe.js';

let notes = new Map();

export const forget = () => {
  notes = new Map();
};
export function onScreen(element) {
  const box = element.getBoundingClientRect();
  const inside = box.width > 0 && box.bottom > 0 && box.top < innerHeight && box.right > 0 && box.left < innerWidth;
  return inside && element.checkVisibility({ visibilityProperty: true, opacityProperty: true });
}
const membersOf = (scene, chosen) => chosen.filter(item => notes.get(item)?.cena === scene);
/* a cena que está inteira na tela agora, ou null */
export function sceneNow(chosen) {
  const known = [...new Set(chosen.map(item => notes.get(item)?.cena).filter(Boolean))];
  return known.findLast(scene => membersOf(scene, chosen).every(onScreen)) ?? null;
}
export function note(element, chosen) {
  const others = chosen.filter(item => item !== element);
  const cena = sceneNow(others) ?? Math.max(0, ...[...notes.values()].map(info => info.cena)) + 1;
  notes.set(element, { ...describe(element), nome: nameOf(element), tela: tabs(), cena });
}
export function infoOf(element, chosen) {
  if (!notes.has(element)) note(element, chosen);
  return notes.get(element);
}
