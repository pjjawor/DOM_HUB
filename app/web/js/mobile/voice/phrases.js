/* Wyrazenia: "Hej Mochi" na poczatku pytania i koniec rozmowy. */

/* Poczatek pytania, ktory jest tylko wolaniem Mochi (Google pisze "hej mochi" jako "Hej Moczi", "hey mochi", "emoji"...).
   To samo robi wake.strip_wake po stronie DomHuba. */
const WAKE_LEAD = /^\s*(?:(?:hej|hey|hejka|ej|hi|hello|halo)[\s,.!?]*)?(?:mochi|mocchi|moczi|moczy|mocy|moci|moji|mochy|moshi|mohi|motchi|mo chi)(?=$|[\s,.!?:;])[\s,.!?:;]*/i;
const WAKE_MISHEARD = /^\s*(?:emoji|emotki|emocji|emoci|emotji|(?:hej|hey|hejka|ej)[\s,.!?]+mafii?)(?=$|[\s,.!?:;])[\s,.!?:;]*/i;

export function wakeStrip(text, words) {
  let t = String(text || '').trim(), prev = null;
  const own = (words || []).map((w) => new RegExp('^\\s*' + String(w).trim().split(/\s+/).map((x) => x.replace(/[.*+?^${}()|[\]\\]/g, '\\$&'))
    .join('[\\s,.!?]+') + '(?=$|[\\s,.!?:;])[\\s,.!?:;]*', 'i'));
  while (t && t !== prev) {
    prev = t;
    t = t.replace(WAKE_MISHEARD, '').replace(WAKE_LEAD, '');
    own.forEach((rx) => { t = t.replace(rx, ''); });
    t = t.trim();
  }
  return t;
}

/* koniec dalszej rozmowy (jak "Thank you" / "I'm done" w Google) */
export const MV_END = /^(?:dzięki|dziękuję|dziekuje|dzieki|to wszystko|to tyle|stop|nic|nic więcej|koniec|wystarczy|już nic|ok dzięki|okej dzięki)[\s.!]*$/i;
