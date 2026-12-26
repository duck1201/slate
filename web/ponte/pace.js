/* O passo dos quadros. O WebKit segura uma página isolada em 30 por segundo até a pessoa clicar nela. A janela não tem
   esse limite: até lá, é ela que avisa a hora de cada quadro. Fora da vista, a página para de se mexer. */
import { say, on } from './talk.js';

const askBrowser = window.requestAnimationFrame.bind(window),
  dropFromBrowser = window.cancelAnimationFrame.bind(window);
const waiting = new Map(); // número: o que fazer no próximo quadro
let last = 2 ** 40, // longe dos números que o navegador dá
  asked = false,
  asleep = false,
  halted = [];

/* o som feito por código não aparece no documento: só dá para calar o que se viu nascer */
const sounds = [];
if (window.AudioContext)
  window.AudioContext = new Proxy(window.AudioContext, {
    construct(kind, values, target) {
      const sound = Reflect.construct(kind, values, target);
      sounds.push(new WeakRef(sound));
      return sound;
    },
  });

const held = () => parent !== window && !navigator.userActivation.hasBeenActive;
function ask() {
  if (asked || asleep || !waiting.size) return;
  asked = true;
  say({ tipo: 'quadro?' });
}
window.requestAnimationFrame = work => {
  if (typeof work !== 'function' || !(asleep || held())) return askBrowser(work);
  waiting.set(++last, work);
  ask();
  return last;
};
window.cancelAnimationFrame = number => {
  if (!waiting.delete(number)) dropFromBrowser(number);
};
on('quadro', () => {
  asked = false;
  if (asleep) return;
  const now = performance.now();
  for (const number of [...waiting.keys()]) {
    const work = waiting.get(number);
    if (!waiting.delete(number)) continue; // um dos anteriores desistiu deste
    try {
      work(now);
    } catch (error) {
      reportError(error); // o erro de um não tira o quadro dos outros
    }
  }
});

on('dormir', () => {
  if (asleep) return;
  asleep = true;
  halted = [
    ...document.getAnimations().filter(motion => motion.playState === 'running'),
    ...[...document.querySelectorAll('video, audio')].filter(media => !media.paused),
  ];
  for (const item of halted) item.pause();
  for (const sound of sounds.map(one => one.deref()))
    if (sound?.state === 'running') {
      sound.suspend();
      halted.push({ play: () => sound.resume() });
    }
});
on('acordar', () => {
  if (!asleep) return;
  asleep = false;
  for (const item of halted) item.play()?.catch?.(() => {});
  halted = [];
  ask();
});
