/* O retrato: o HTML da página neste instante, sem os scripts. Serve para desenhar de novo, fora da janela, a tela em que a
   pessoa está, com o que ela abriu, digitou e rolou. */
import { say, on } from './talk.js';
import { lit } from './screens.js';

const rules = sheet => [...sheet.cssRules].map(rule => rule.cssText).join('\n');

function portrait() {
  const root = document.documentElement,
    copy = root.cloneNode(true);
  const pairs = selector => {
    const copies = copy.querySelectorAll(selector);
    return [...root.querySelectorAll(selector)].map((node, place) => [node, copies[place]]);
  };
  const scrolled = [...root.querySelectorAll('*')].map(node => (node.scrollTop || node.scrollLeft ? node : null));
  [...copy.querySelectorAll('*')].forEach((node, place) => {
    const from = scrolled[place];
    if (from) node.dataset.slateScroll = from.scrollLeft + ' ' + from.scrollTop;
  });
  for (const [node, twin] of pairs('input:not([type=file], [type=password])')) {
    twin.setAttribute('value', node.value);
    twin.toggleAttribute('checked', node.checked);
  }
  for (const [node, twin] of pairs('textarea')) twin.textContent = node.value;
  for (const [node, twin] of pairs('option')) twin.toggleAttribute('selected', node.selected);
  for (const [node, twin] of pairs('dialog[open]')) twin.toggleAttribute('data-slate-modal', node.matches(':modal'));
  /* regras postas por código não aparecem no texto do <style> */
  for (const [node, twin] of pairs('style')) if (node.sheet) twin.textContent = rules(node.sheet);
  for (const [node, twin] of pairs('canvas')) {
    const image = document.createElement('img');
    try {
      image.src = node.toDataURL();
    } catch {
      continue; // desenhou algo que o navegador não deixa ler
    }
    for (const { name, value } of node.attributes) if (name !== 'src') image.setAttribute(name, value);
    twin.replaceWith(image);
  }
  for (const code of copy.querySelectorAll('script, noscript')) code.remove();
  for (const sheet of document.adoptedStyleSheets) {
    const style = document.createElement('style');
    style.textContent = rules(sheet);
    copy.querySelector('head').append(style);
  }
  return '<!doctype html>' + copy.outerHTML;
}

on('retrato?', () =>
  say({ tipo: 'retrato', html: portrait(), acesas: lit(), largura: innerWidth, altura: innerHeight }),
);
