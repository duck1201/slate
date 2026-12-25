/* Conversa com o servidor local. */
async function answer(reply) {
  const data = await reply.json().catch(() => ({ erro: 'resposta ilegível do Slate' }));
  if (!reply.ok) throw Object.assign(new Error(data.erro), { status: reply.status });
  return data;
}
export const read = async path => answer(await fetch('/api/' + path));
export const act = async (id, action, body = {}) =>
  answer(
    await fetch('/api/paginas/' + id + '/' + action, {
      method: 'POST',
      headers: { 'X-Slate': '1' },
      body: JSON.stringify(body),
    }),
  );
