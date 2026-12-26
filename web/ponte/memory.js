/* Memória: a página pede com <html data-memory> (ou data-memoria). Campos são lembrados sozinhos; o resto, por window.slate. */
import { say, on } from './talk.js';
import { fieldState, fill, FIELD_EVENTS } from './fields.js';

const fields = new Map(),
  values = {};
let recalled = false,
  busy = false,
  mute = false, // não se sabe o que estava guardado: escrever por cima apagaria
  timer;

function save() {
  if (!recalled || busy || mute) return;
  clearTimeout(timer);
  timer = setTimeout(() => {
    for (const { onde, valor } of fieldState()) fields.set(onde, valor);
    say({ tipo: 'guardar', dados: { campos: [...fields].map(([onde, valor]) => ({ onde, valor })), valores: values } });
  }, 250);
}
function recall(data) {
  if (recalled) return;
  busy = true; // preencher não é a pessoa mexendo
  const known = Array.isArray(data?.campos) ? data.campos.filter(item => typeof item?.onde === 'string') : [];
  for (const { onde, valor } of known) fields.set(onde, valor);
  fill(known);
  Object.assign(values, data?.valores);
  recalled = true;
  const read = key => structuredClone(values[key]);
  const keep = (key, value) => {
    values[key] = structuredClone(value);
    save();
  };
  window.slate = Object.freeze({ read, save: keep, ler: read, guardar: keep });
  busy = false;
  dispatchEvent(new CustomEvent('slate', { detail: window.slate }));
}

/* resolve quando a página já está com tudo que lembrava */
export const remembered = new Promise(resolve => {
  if (!document.documentElement.matches('[data-memory], [data-memoria]')) return resolve();
  const done = data => {
    recall(data);
    resolve();
  };
  for (const name of FIELD_EVENTS) addEventListener(name, save, true);
  on('memoria', data => done(data.dados));
  say({ tipo: 'memoria?' });
  if (parent === window) return setTimeout(done, 400, {}); // aberta fora da janela: funciona, só não lembra
  setTimeout(resolve, 400); // a página já pode aparecer; o que ela lembra chega depois
  setTimeout(() => {
    if (recalled) return;
    mute = true;
    recall({});
  }, 8000);
});
