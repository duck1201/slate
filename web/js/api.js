/* Conversa com o servidor local. */
import { t } from './textos.js';
async function answer(reply) {
  const data = await reply.json().catch(() => ({ erro: t('resposta ilegível do Slate') }));
  if (!reply.ok) throw Object.assign(new Error(data.erro), { status: reply.status });
  return data;
}
export const read = async path => answer(await fetch('/api/' + path));
export const post = async (path, body = {}) =>
  answer(
    await fetch('/api/' + path, {
      method: 'POST',
      headers: { 'X-Slate': '1' },
      body: body instanceof Blob ? body : JSON.stringify(body),
    }),
  );
export const act = (id, action, body) => post('paginas/' + id + '/' + action, body);
