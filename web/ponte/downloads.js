/* Arquivo que a página cria na hora. A regra da janela impede o quadro de ir para blob: ou data:, e é ela que mantém a
   página sem internet: em vez de afrouxar, o conteúdo vai por mensagem e quem salva é a janela. Só com gesto da pessoa. */
import { say } from './talk.js';

const made = link => link.hasAttribute('download') && /^(blob|data):/.test(link.href);
async function save(link) {
  const { download: nome, href } = link; // a página costuma desfazer o endereço logo depois do clique
  say({ tipo: 'baixar', nome, conteudo: await (await fetch(href)).blob() });
}

addEventListener('click', event => {
  const link = event.target.closest?.('a[download]');
  if (!link || !made(link) || event.defaultPrevented) return;
  event.preventDefault();
  save(link);
});
/* o jeito mais comum: um link que nem entra na página, clicado por código */
const click = HTMLAnchorElement.prototype.click;
HTMLAnchorElement.prototype.click = function () {
  if (this.isConnected || !made(this)) click.call(this);
  else save(this);
};
