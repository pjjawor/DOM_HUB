/* Wspolne czesci modulow. */
import {esc} from '../core/dom.js';

export function listTitle(m, dflt, right) { return '<h3>' + esc(m.config.title || dflt) + '<span class="r">' + (right || '') + '</span></h3>'; }
