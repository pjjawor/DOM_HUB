/* Listy zakupow i zadan. */
import {esc} from '../core/dom.js';
import {S} from '../core/state.js';

export const listsNow = () => (S.state && S.state.lists) || {};

export function todoRow(k, x) { return '<button class="p3-t' + (x.done ? ' done' : '') + '" data-a="todo-tick" data-l="' + k + '" data-id="' + esc(x.id) + '"><i>' + (x.done ? '✓' : '') + '</i>' + esc(x.text) + '</button>'; }
