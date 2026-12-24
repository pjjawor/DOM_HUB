/* Uklad: strony, siatka i wolne miejsca. */
import {$} from '../core/dom.js';
import {S} from '../core/state.js';
import {modZoom} from '../core/theme.js';

export const COLS = 12;
export const ROWS = 8;

export function layout() { return S.edit ? S.draft : S.panel; }

export function curPage() { const l = layout(); return l && l.pages[Math.min(S.page, l.pages.length - 1)]; }

export function cellPx() {
  const g = $('grid').getBoundingClientRect(), gap = 10;
  return {cw: (g.width - gap * (COLS - 1)) / COLS, rh: (g.height - gap * (ROWS - 1)) / ROWS, gap, g};
}

export function modCtx(m) {
  const {cw, rh, gap} = cellPx(), z = modZoom(m);
  return {pw: (m.w * cw + (m.w - 1) * gap) / z - 32, ph: (m.h * rh + (m.h - 1) * gap) / z - 28};
}

export function findMod(mid) { for (const p of layout().pages) { const m = p.modules.find((x) => x.id === mid); if (m) return m; } return null; }

export function overlaps(a, b) { return a.x < b.x + b.w && b.x < a.x + a.w && a.y < b.y + b.h && b.y < a.y + a.h; }

export function fits(page, r, skipId) {
  if (r.x < 0 || r.y < 0 || r.x + r.w > COLS || r.y + r.h > ROWS) return false;
  return !page.modules.some((m) => m.id !== skipId && overlaps(r, m));
}

export function freeSpot(page, w, h) {
  for (let y = 0; y <= ROWS - h; y++) for (let x = 0; x <= COLS - w; x++) if (fits(page, {x, y, w, h})) return {x, y};
  return null;
}
