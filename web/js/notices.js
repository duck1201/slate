/* Avisos na barra e erros em linguagem de gente. */
import { t } from './textos.js';
import { $, capital } from './dom.js';

let timer, owner;

export function hideToast() {
  $('toast').hidden = true;
}

/* aviso preso a uma página sai junto com ela */
export function leavePage(id) {
  if (owner && owner !== id) hideToast();
}

/* hold: fica até outro tomar o lugar. page: a página a que o aviso pertence */
export function toast(text, { label, action, page, hold = false, bad = false } = {}) {
  clearTimeout(timer);
  owner = page;
  hideToast();
  $('toast').offsetWidth; // refaz a entrada quando um aviso troca o outro
  $('toast-text').textContent = $('toast-text').title = text;
  $('toast').classList.toggle('bad', bad);
  $('toast-act').hidden = !label;
  $('toast-act').textContent = label || '';
  $('toast-act').onclick = () => {
    hideToast();
    action?.();
  };
  $('toast').hidden = false;
  const leave = () => {
    if (!hold) timer = setTimeout(hideToast, label || bad ? 8000 : 3000);
  };
  $('toast').onpointerenter = () => clearTimeout(timer);
  $('toast').onpointerleave = leave;
  leave();
}

/* o que aconteceu e o que fazer. O detalhe técnico fica no console */
function explain(error) {
  console.error(error);
  if (error.status === 409) return t('A página mudou enquanto isso. Veja a versão atual e tente de novo');
  if (error.status) return capital(error.message);
  return error instanceof TypeError && /load|fetch|network/i.test(error.message)
    ? t('O Slate não respondeu. Feche e abra a janela')
    : t('Algo deu errado aqui. Recarregue com Ctrl+R');
}

export const guard =
  work =>
  async (...args) => {
    try {
      await work(...args);
    } catch (error) {
      toast(explain(error), { bad: true });
    }
  };
