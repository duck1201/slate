/* Onde foi o último gesto da pessoa. O navegador diz que houve um há pouco, mas não onde. Foi na página se o ponteiro
   entrou nela depois do último gesto na interface, ou se esse já venceu. Quando a janela chama a interface por código, o
   WebKit também conta como gesto, e ele não é da página. */
import { $ } from './dom.js';

const FRESH = 5500; // o gesto vale uns 5 s para o WebKit
let own = performance.now(),
  entered = false; // o ponteiro foi para a página depois disso

export const mine = () => {
  own = performance.now();
  entered = false;
};
for (const name of ['pointerdown', 'keydown']) addEventListener(name, mine, true);
$('stage').addEventListener('pointerover', event => {
  if (event.target.localName === 'iframe') entered = true;
});
/* cada gesto serve uma vez */
export function clickedInPage() {
  const fine = navigator.userActivation.isActive && (entered || performance.now() - own > FRESH);
  if (fine) mine();
  return fine;
}
/* para o que a janela chama por fora */
export const fromWindow =
  work =>
  (...args) => {
    mine();
    return work(...args);
  };
