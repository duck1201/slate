/* Trocar um texto direto na tela. Quando o código não deixa com segurança, vira pedido. */
import { t } from '../textos.js';
import { $ } from '../dom.js';
import { act } from '../api.js';
import { toast, guard } from '../notices.js';
import { currentId } from '../state.js';
import { shown, tellPage, onMessage, reload } from '../frames.js';
import { refresh } from '../updates.js';
import { asking, stopAsking } from './composer.js';
import { addDraft, sendDrafts } from './requests.js';

const UNSAFE = 422; // o servidor não achou um lugar único e seguro
let editing = null;

function editText() {
  const wish = asking.target,
    seletores = wish.elementos.map(item => item.seletor);
  stopAsking();
  editing = { id: currentId(), wish };
  shown('slot').focus();
  tellPage({ tipo: 'editar', seletores });
  toast(t('Enter salva, Esc desiste'));
}

const save = guard(async (antes, depois) => {
  const { id, wish } = editing;
  editing = null;
  try {
    const page = await act(id, 'texto', { numero: wish.versao, antes, depois });
    await refresh();
    toast(t('Texto trocado'), {
      page: id,
      label: t('Desfazer'),
      action: guard(async () => {
        await act(id, 'restaurar', { versao: page.live - 1 });
        await refresh();
      }),
    });
  } catch (error) {
    reload(); // a tela volta a mostrar o que está publicado
    if (error.status !== UNSAFE) throw error;
    const clean = text => text.trim().replace(/\s+/g, ' ');
    addDraft(id, {
      ...wish,
      pedido: t('Trocar o texto “{before}” por “{after}”', { before: clean(antes), after: clean(depois) }),
    });
    await sendDrafts();
    toast(t('Esse texto é montado por código. Virou pedido'));
  }
});

onMessage('dois-cliques', (_, __, main) => {
  if (main && asking.target?.editavel) editText();
});
onMessage('texto', (data, _, main) => {
  if (main && editing) save(String(data.antes), String(data.depois));
});
onMessage('texto-desistiu', () => {
  editing = null;
});
$('wish-text').onclick = editText;
