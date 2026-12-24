/* Opis pol formularzy (F.text, F.sel...). */

export const F = {
  text: (k, l, help) => ({k, l, t: 'text', help}),
  area: (k, l) => ({k, l, t: 'area'}),
  num: (k, l, min, max, help) => ({k, l, t: 'num', min, max, help}),
  sel: (k, l, opts, help) => ({k, l, t: 'sel', opts, help}),
  check: (k, l) => ({k, l, t: 'check'}),
  multi: (k, l, opts) => ({k, l, t: 'multi', opts}),
  head: (l) => ({t: 'head', l}),
};

export const RANGES = [['1h', '1 godzina'], ['6h', '6 godzin'], ['24h', 'Doba'], ['7d', '7 dni'], ['30d', '30 dni']];
