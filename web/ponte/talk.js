/* Conversa com a janela. A página é isolada, então só dá para trocar mensagens. */
const handlers = new Map();

export const say = data => {
  if (parent !== window) parent.postMessage({ slate: data }, '*');
};
export const on = (type, handler) => handlers.set(type, handler);

addEventListener('message', event => {
  const data = event.source === parent && event.data?.slate;
  if (data) handlers.get(data.tipo)?.(data);
});
