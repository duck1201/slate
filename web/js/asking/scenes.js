/* Uma foto de cada tela em que algo foi marcado. A foto é feita na hora de marcar, porque depois a tela some. */
import { $ } from '../dom.js';
import { host } from '../host.js';
import { mainFrame, askFrame } from '../frames.js';

let photos = new Map(); // cena: promessa da foto

export const forgetScenes = () => {
  photos = new Map();
};
const shoot = () => host.photograph($('stage').getBoundingClientRect());
const frame = () => new Promise(requestAnimationFrame);

/* marcar de novo na mesma cena refaz a foto dela, agora com todos os contornos */
export function keepScene(scene) {
  if (host.canPhotograph && Number.isInteger(scene)) photos.set(scene, frame().then(frame).then(shoot));
}
/* a tela de agora primeiro, com o que foi desenhado; depois as outras em que algo foi marcado */
export async function photosFor(scenes, drawn) {
  if (scenes.length < 2 && !photos.size) return [await shoot()].filter(Boolean);
  const now = (await askFrame(mainFrame(), { tipo: 'cena?' }, 'cena'))?.cena ?? null;
  const others = scenes.filter(scene => scene !== now && photos.has(scene));
  const first = now !== null || drawn || !others.length ? [shoot()] : [];
  return (await Promise.all([...first, ...others.map(scene => photos.get(scene))])).filter(Boolean);
}
