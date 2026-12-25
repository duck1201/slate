/* Os textos de quem lê. O português fica escrito no código; os outros idiomas, em textos/*.json, com ele como chave. */
import dictionary, { language } from './idioma.js'; // feito pelo servidor, no idioma escolhido

export { language };
export const t = (text, values = {}) =>
  (dictionary[text] ?? text).replace(/\{(\w+)\}/g, (gap, name) => values[name] ?? gap);
