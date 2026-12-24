/* Zapytania do uslugi DomHub. */
import {toast} from './toast.js';

export async function api(path, body, method) {
  try {
    const r = await fetch(path, {method: method || (body === undefined ? 'GET' : 'POST'), credentials: 'same-origin',
      headers: {'Content-Type': 'application/json'}, body: body === undefined ? undefined : JSON.stringify(body)});
    if (r.status === 401) { location.href = '/login'; return {ok: false, error: 'wymagane logowanie'}; }
    return await r.json();
  } catch (e) { return {ok: false, error: String(e)}; }
}

export async function postOk(path, body, okTxt) {
  const r = await api(path, body);
  if (!r.ok) toast(r.error || 'Nie udało się', 'err'); else if (okTxt) toast(okTxt);
  return r;
}
