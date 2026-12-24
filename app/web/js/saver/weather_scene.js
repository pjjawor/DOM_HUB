/* Rysowana scena pogody. */

function wxKind(code) {
  if ([0, 1].includes(code)) return 'clear';
  if (code === 2) return 'partly';
  if (code === 3) return 'cloudy';
  if ([45, 48].includes(code)) return 'fog';
  if (code >= 95) return 'storm';
  if ((code >= 71 && code <= 77) || code === 85 || code === 86) return 'snow';
  if ((code >= 51 && code <= 67) || (code >= 80 && code <= 82)) return [51, 53, 61, 80].includes(code) ? 'drizzle' : 'rain';
  return 'cloudy';
}

const CLOUD = (x, y, sc, cls, fill) => '<g class="' + cls + '" transform="translate(' + x + ' ' + y + ') scale(' + sc + ')"><path fill="' + fill +
  '" d="M20 70 Q0 70 0 52 Q0 34 20 33 Q24 10 50 10 Q72 10 80 28 Q90 18 104 24 Q120 30 118 46 Q136 48 136 60 Q136 70 122 70 Z"/></g>';

export function weatherScene(code, isDay) {
  const k = wxKind(code ?? 3);
  let g = '';
  const sun = '<g class="wx-sun"><g class="wx-rays">' + Array.from({length: 12}, (_, i) =>
    '<rect x="-4" y="-72" width="8" height="22" rx="4" fill="#ffd25e" transform="rotate(' + i * 30 + ')"/>').join('') + '</g>' +
    '<circle r="44" fill="#ffd25e"/><circle r="44" fill="#ffb938" opacity=".35" transform="translate(6 6)"/>' +
    '<path d="M-14 4 q14 14 28 0" stroke="#7a4a12" stroke-width="4" fill="none" stroke-linecap="round"/>' +
    '<circle cx="-14" cy="-8" r="4" fill="#7a4a12"/><circle cx="14" cy="-8" r="4" fill="#7a4a12"/>' +
    '<circle cx="-26" cy="6" r="6" fill="#ff9e7a" opacity=".55"/><circle cx="26" cy="6" r="6" fill="#ff9e7a" opacity=".55"/></g>';
  const moon = '<g class="wx-moon"><path d="M20 -46 A50 50 0 1 0 46 30 A40 40 0 1 1 20 -46 Z" fill="#f1e6b8"/></g>' +
    [[-80, -40], [70, -60], [90, 20], [-60, 50], [40, 70]].map(([x, y], i) => '<circle class="wx-star" style="animation-delay:' + i * .7 + 's" cx="' + x +
      '" cy="' + y + '" r="3" fill="#fff6c8"/>').join('');
  const sky = isDay === false ? moon : sun;
  const drops = (n, cls) => Array.from({length: n}, (_, i) => '<path class="' + cls + '" style="animation-delay:' + ((i * 0.37) % 1.6).toFixed(2) +
    's;animation-duration:' + (1.2 + (i % 3) * 0.25).toFixed(2) + 's" d="M' + (70 + ((i * 37) % 150)) + ' 130 q-4 9 0 13 q4 -4 0 -13 z" fill="#7cc4ff"/>').join('');
  const flakes = (n) => Array.from({length: n}, (_, i) => '<circle class="wx-flake" style="animation-delay:' + ((i * 0.53) % 4).toFixed(2) +
    's;animation-duration:' + (3.5 + (i % 4) * 0.6).toFixed(1) + 's" cx="' + (60 + ((i * 41) % 170)) + '" cy="130" r="' + (3 + (i % 3)) + '" fill="#fff"/>').join('');
  if (k === 'clear') g = '<g transform="translate(150 110)">' + sky + '</g>';
  else if (k === 'partly') g = '<g transform="translate(115 85)">' + sky + '</g>' + CLOUD(120, 95, 1.1, 'wx-cloud', '#eef2f8');
  else if (k === 'cloudy') g = CLOUD(30, 50, 1, 'wx-cloud wx-c2', '#aab5c6') + CLOUD(100, 85, 1.2, 'wx-cloud', '#e6ebf2');
  else if (k === 'fog') g = CLOUD(80, 40, 1.1, 'wx-cloud', '#c7cfdb') + [120, 150, 180].map((y, i) => '<rect class="wx-fog" style="animation-delay:' + i * 1.3 +
    's" x="40" y="' + y + '" width="220" height="12" rx="6" fill="#c7cfdb" opacity=".55"/>').join('');
  else if (k === 'drizzle' || k === 'rain') g = drops(k === 'rain' ? 14 : 7, 'wx-drop') + CLOUD(80, 40, 1.15, 'wx-cloud', '#b9c4d4');
  else if (k === 'snow') g = flakes(14) + CLOUD(80, 40, 1.15, 'wx-cloud', '#dfe6ef');
  else if (k === 'storm') g = drops(12, 'wx-drop') + '<path class="wx-bolt" d="M160 120 L140 160 L158 160 L144 200 L184 148 L164 148 L178 120 Z" fill="#ffe14d"/>' +
    CLOUD(80, 40, 1.15, 'wx-cloud', '#7f8a9c');
  return '<svg class="wx-scene" viewBox="30 22 240 192" aria-hidden="true">' + g + '</svg>';
}
