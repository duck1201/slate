/* Datas do jeito que se fala. */
import { t, language } from './textos.js';
import { capital } from './dom.js';

/* datas */
const formats = Object.fromEntries(
  Object.entries({
    hour: { hour: '2-digit', minute: '2-digit' },
    day: { day: 'numeric' },
    month: { month: 'short' },
    weekday: { weekday: 'short' },
  }).map(([name, options]) => [name, new Intl.DateTimeFormat(language === 'pt' ? 'pt-BR' : language, options)]),
); // criar a cada linha custava caro
export function age(iso) {
  const date = new Date(iso),
    today = new Date();
  const days = Math.round((new Date(today).setHours(0, 0, 0, 0) - new Date(date).setHours(0, 0, 0, 0)) / 864e5);
  const say = name => formats[name].format(date).replace('.', '');
  const hour = say('hour');
  if (days <= 0) return { group: t('Hoje'), short: hour, long: t('Hoje, {hour}', { hour }) };
  if (days === 1) return { group: t('Ontem'), short: hour, long: t('Ontem, {hour}', { hour }) };
  const day =
    say('day') + ' ' + say('month') + (date.getFullYear() === today.getFullYear() ? '' : ' ' + date.getFullYear());
  if (days < 7) return { group: t('Últimos 7 dias'), short: capital(say('weekday')), long: day + ', ' + hour };
  return { group: t('Mais antigas'), short: day, long: day + ', ' + hour };
}
