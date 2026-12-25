/* Conversa com o servidor local. */
import { t } from './textos.js';
async function answer(reply) {
  const data = await reply.json().catch(() => ({ erro: t('resposta ilegível do Slate') }));
  if (!reply.ok) throw Object.assign(new Error(data.erro), { status: reply.status });
  return data;
}
/* um texto cortado no meio de um emoji não é um texto válido, e o servidor recusaria o pedido inteiro */
const whole = (_, value) => (typeof value === 'string' ? value.toWellFormed() : value);
export const read = async path => answer(await fetch('/api/' + path));
export const post = async (path, body = {}) =>
  answer(
    await fetch('/api/' + path, {
      method: 'POST',
      headers: { 'X-Slate': '1' },
      body: body instanceof Blob ? body : JSON.stringify(body, whole),
    }),
  );
export const act = (id, action, body) => post('paginas/' + id + '/' + action, body);
