/* Achar e nomear elementos. */
export function path(element) {
  const parts = [];
  for (let node = element; node && node !== document.documentElement; node = node.parentElement) {
    const id = node.id && '#' + CSS.escape(node.id);
    if (id && document.querySelectorAll(id).length === 1) {
      parts.unshift(id);
      break;
    }
    const twins = [...(node.parentElement?.children || [])].filter(item => item.localName === node.localName);
    const place = twins.length > 1 ? ':nth-of-type(' + (twins.indexOf(node) + 1) + ')' : '';
    parts.unshift(CSS.escape(node.localName) + place);
  }
  return parts.join(' > ') || 'html';
}

export function find(selector) {
  try {
    return document.querySelector(selector);
  } catch {
    return null;
  }
}

export const textOf = element => (element.innerText ?? element.textContent ?? '').trim().replace(/\s+/g, ' ');
