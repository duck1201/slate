/* Liga tudo. A ordem dos imports é a ordem em que cada parte redesenha. */
import { narrow } from './dom.js';
import { host } from './host.js';
import { guard, leavePage } from './notices.js';
import { state, current, currentId, render, leave } from './state.js';
import './bar.js';
import './sidebar.js';
import './trash.js';
import './versions.js';
import './asking/requests.js';
import './options.js';
import './frames.js';
import './memory.js';
import './downloads.js';
import './asking/composer.js';
import './asking/text.js';
import './asking/question.js';
import { setOnly } from './shortcuts.js';
import './porta.js';
import { setSide } from './sidebar.js';
import { visit, listen } from './updates.js';

addEventListener(
  'hashchange',
  guard(async () => {
    leavePage(currentId());
    leave();
    state.pinned = state.comparing = null;
    if (!state.pages) return;
    if (current()) render();
    else await visit(currentId());
  }),
);
addEventListener('contextmenu', event => {
  if (event.target.id !== 'search' && event.target.id !== 'wish') event.preventDefault();
});

setSide(!narrow.matches && host.startsWithList);
document.body.classList.toggle('only', host.startsFull);
/* pode ter mudado entre o servidor escrever a interface e ela estar pronta para ouvir */
host.isFull().then(setOnly);
listen();
