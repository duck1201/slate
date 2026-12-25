/* Páginas com memória: a ponte pede e entrega, aqui só se guarda. */
import { read, act } from './api.js';
import { guard } from './notices.js';
import { state } from './state.js';
import { onMessage, shown, tellFrame } from './frames.js';

onMessage(
  'memoria?',
  guard(async (_, frame) =>
    tellFrame(frame, { tipo: 'memoria', dados: await read('paginas/' + frame.dataset.page + '/memoria') }),
  ),
);

/* só a versão atual, na tela principal, escreve: uma antiga não pode apagar o que a nova guardou */
onMessage(
  'guardar',
  guard(async (data, frame) => {
    if (frame === shown('slot') && state.pinned === null && data.dados && typeof data.dados === 'object')
      await act(frame.dataset.page, 'memoria', data.dados);
  }),
);
