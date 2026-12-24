/* Motyw, kolory, czcionki i rozmiar panelu. */
import {LIGHT_THEMES} from './looks.js';
import {S} from './state.js';

export function ink(hex) {
  const c = String(hex || '#000').replace('#', ''), n = c.length === 3 ? c.split('').map((x) => x + x).join('') : c;
  const [r, g, b] = [0, 2, 4].map((i) => parseInt(n.slice(i, i + 2), 16) / 255);
  return 0.2126 * r + 0.7152 * g + 0.0722 * b > 0.55 ? '#1b1405' : '#ffffff';
}

export function theme() { return (S.panel && S.panel.theme) || {}; }

export function applyTheme() {
  const t = theme(), b = document.body, root = document.documentElement.style;
  const night = !!(t.night && S.state && S.state.screen && S.state.screen.night), preset = night ? t.night : t.preset;
  S.themeNight = night;
  b.dataset.theme = preset && preset !== 'grafit' ? preset : '';
  b.dataset.bg = t.bg || '';
  b.dataset.sw = t.sw || '';
  ['--amber', '--amber-ink', '--font', '--r', '--uiz'].forEach((v) => b.style.removeProperty(v));
  if (t.accent && !night) { b.style.setProperty('--amber', t.accent); b.style.setProperty('--amber-ink', ink(t.accent)); }
  if (t.font) b.style.setProperty('--font', '"' + t.font + '", Inter, "DejaVu Sans", sans-serif');
  if (t.radius !== undefined && t.radius !== '') b.style.setProperty('--r', Number(t.radius) + 'px');
  b.style.setProperty('--uiz', (Number(t.scale) || 100) / 100);
  root.setProperty('color-scheme', LIGHT_THEMES.includes(preset) ? 'light' : 'dark');
}

export function cssVar(n) { return getComputedStyle(document.body).getPropertyValue(n).trim(); }

export function modZoom(m) { return ((Number(theme().scale) || 100) / 100) * ((Number(m.config && m.config.zoom) || 100) / 100); }
