/* Dzwiek i cisza nocna. */
import {api} from '../core/api.js';
import {$} from '../core/dom.js';
import {F} from '../core/fields.js';
import {openForm} from '../core/form.js';
import {toast} from '../core/toast.js';

export async function openSound() {
  const st = await api('/api/settings');
  if (!st.sound) return toast('Nie można wczytać ustawień', 'err');
  openForm('Dźwięk i powiadomienia', [
    {k: 'volume', l: 'Głośność', t: 'range', min: 0, max: 100, step: 5, unit: '%'},
    F.check('voice', 'Asystent odpowiada głosem'), F.check('timer', 'Dźwięk końca minutnika'),
    F.check('notify', 'Dźwięk powiadomień (aktualizacje, alarmy)'),
    F.head('Ciche godziny: bez dźwięków minutnika i powiadomień (rozmowa z asystentem działa)'),
    {k: 'quiet_start', l: 'Cisza od', t: 'time'}, {k: 'quiet_end', l: 'Cisza do', t: 'time'}], st.sound, async (v) => {
    const r = await api('/api/settings', {sound: v}, 'PUT');
    toast(r.ok ? 'Zapisano dźwięk' : 'Błąd: ' + (r.error || ''), r.ok ? '' : 'err');
  }, '<button class="btn" id="snd-test">▶ Test</button><span style="flex:1"></span>');
  $('snd-test').onclick = async () => {
    await api('/api/settings', {sound: {volume: Number($('f_volume').value)}}, 'PUT');
    await api('/api/sound/test', {});
  };
}
