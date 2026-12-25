/* O que a pessoa digitou, marcou ou abriu. */
import { path, find } from './dom.js';

const FIELDS = 'textarea, select, details, input:not([type=password], [type=file])';
export const FIELD_EVENTS = ['input', 'change', 'toggle'];
const touched = new Set();

const checkable = field => field.type === 'checkbox' || field.type === 'radio';
const slot = field => (field.localName === 'details' ? 'open' : checkable(field) ? 'checked' : 'value');

for (const name of FIELD_EVENTS)
  addEventListener(
    name,
    event => {
      if (event.target.matches?.(FIELDS)) touched.add(event.target);
    },
    true,
  );

export const fieldState = () =>
  [...touched].filter(field => field.isConnected).map(field => ({ onde: path(field), valor: field[slot(field)] }));

export function fill(list) {
  for (const { onde, valor } of list) {
    const field = find(onde);
    if (!field) continue;
    const key = slot(field);
    if (field[key] === valor || typeof field[key] !== typeof valor) continue;
    field[key] = valor;
    if (key !== 'open') for (const name of ['input', 'change']) field.dispatchEvent(new Event(name, { bubbles: true }));
  }
}
