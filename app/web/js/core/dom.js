/* Drobne narzedzia: element po id, bezpieczny tekst HTML, kopia, identyfikator. */

export const $ = (id) => document.getElementById(id);
export const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
export const clone = (o) => JSON.parse(JSON.stringify(o));
export const uid = () => 'm' + Date.now().toString(36) + Math.random().toString(36).slice(2, 6);
