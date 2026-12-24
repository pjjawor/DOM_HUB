/* Pola liczb i godzin pod dotyk: duze przyciski -/+. */
import {$, esc} from './dom.js';

/* Pola liczb i godzin pod dotyk: duze przyciski -/+ (przytrzymanie = szybciej) i gotowe wartosci. */
function numStep(f) {
  if (f.step) return f.step;
  const span = (f.max ?? 100) - (f.min ?? 0);
  return span > 1000 ? 10 : span > 200 ? 5 : 1;
}

export function numStepHtml(f, id, v) {
  const lim = (f.min !== undefined ? ' min="' + f.min + '"' : '') + (f.max !== undefined ? ' max="' + f.max + '"' : '');
  let h = '<div class="step"><button type="button" class="st-b" data-st="-' + numStep(f) + '" data-for="' + id + '" aria-label="Mniej">−</button>' +
    '<input type="number" inputmode="numeric" id="' + id + '" value="' + esc(v ?? '') + '"' + lim + '>' +
    '<button type="button" class="st-b" data-st="' + numStep(f) + '" data-for="' + id + '" aria-label="Więcej">+</button>' + (f.unit ? '<span class="st-u">' + esc(f.unit) + '</span>' : '') + '</div>';
  if (f.presets) h += '<div class="presets">' + f.presets.map(([val, l]) => '<button type="button" class="chip pv' + (Number(v) === val ? ' on' : '') +
    '" data-pv="' + val + '" data-for="' + id + '">' + esc(l) + '</button>').join('') + '</div>';
  return h;
}

export function timeStepHtml(id, v) {
  const [hh, mm] = /^\d{1,2}:\d{2}$/.test(v || '') ? v.split(':').map(Number) : [22, 0];
  const p2 = (n) => String(n).padStart(2, '0');
  return '<div class="tstep" data-time="' + id + '"><input type="hidden" id="' + id + '" value="' + p2(hh) + ':' + p2(mm) + '">' +
    '<button type="button" class="st-b" data-th="-1" aria-label="Godzina wcześniej">−</button><b class="hh">' + p2(hh) + '</b><button type="button" class="st-b" data-th="1" aria-label="Godzina później">+</button>' +
    '<span class="colon">:</span>' +
    '<button type="button" class="st-b" data-tm="-5" aria-label="5 minut wcześniej">−</button><b class="mm">' + p2(mm) + '</b><button type="button" class="st-b" data-tm="5" aria-label="5 minut później">+</button></div>';
}

function stepOnce(b) {
  if (b.dataset.for) {
    const el = $(b.dataset.for), d = Number(b.dataset.st);
    const min = el.min === '' ? -1e9 : Number(el.min), max = el.max === '' ? 1e9 : Number(el.max);
    const cur = el.value === '' ? (min > -1e9 ? min : 0) : Number(el.value);
    const next = Math.max(min, Math.min(max, d > 0 ? Math.floor(cur / d) * d + d : Math.ceil(cur / -d) * -d + d));
    el.value = next;
    el.dispatchEvent(new Event('input'));
    return;
  }
  const box = b.closest('.tstep'), inp = box.querySelector('input');
  let [hh, mm] = inp.value.split(':').map(Number);
  if (b.dataset.th) hh = (hh + Number(b.dataset.th) + 24) % 24;
  if (b.dataset.tm) {
    const d = Number(b.dataset.tm);
    let tot = hh * 60 + (d > 0 ? Math.floor(mm / d) * d + d : Math.ceil(mm / -d) * -d + d);
    tot = (tot + 1440) % 1440; hh = Math.floor(tot / 60); mm = tot % 60;
  }
  const p2 = (n) => String(n).padStart(2, '0');
  inp.value = p2(hh) + ':' + p2(mm);
  box.querySelector('.hh').textContent = p2(hh); box.querySelector('.mm').textContent = p2(mm);
}

export function bindSteppers(root) {
  root.querySelectorAll('.st-b').forEach((b) => {
    let t1 = null, t2 = null;
    const stop = () => { clearTimeout(t1); clearInterval(t2); t1 = t2 = null; };
    b.addEventListener('pointerdown', (ev) => {
      ev.preventDefault(); stepOnce(b);
      t1 = setTimeout(() => { t2 = setInterval(() => stepOnce(b), 90); }, 450);
    });
    ['pointerup', 'pointerleave', 'pointercancel'].forEach((n) => b.addEventListener(n, stop));
    b.addEventListener('click', (ev) => ev.preventDefault());
  });
  root.querySelectorAll('.pv').forEach((b) => b.addEventListener('click', () => {
    $(b.dataset.for).value = b.dataset.pv;
    b.parentElement.querySelectorAll('.pv').forEach((x) => x.classList.toggle('on', x === b));
  }));
  root.querySelectorAll('.step input').forEach((el) => el.addEventListener('input', () => {
    const pv = el.closest('.step').nextElementSibling;
    if (pv && pv.classList.contains('presets')) pv.querySelectorAll('.pv').forEach((x) => x.classList.toggle('on', x.dataset.pv === el.value));
  }));
}
