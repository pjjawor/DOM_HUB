/* Style wlacznikow. */
import {esc} from '../core/dom.js';
import {I} from '../core/icons.js';
import {devStatus, lockMark} from '../home/devices.js';

const POWER_SVG = '<svg viewBox="0 0 24 24"><path d="M12 3v9"/><path d="M6.6 6.6a8 8 0 1 0 10.8 0"/></svg>';

export function swkHtml(e, style, name) {
  const cls = 'swk swk-' + style + (e.on ? ' on' : '') + (e.kind === 'bulb' ? '' : ' plug') + (e.online ? '' : ' offline');
  const lab = '<span class="swk-l"><b>' + esc(name || e.name) + '</b><small>' + lockMark(e) + esc(devStatus(e)) + '</small></span>';
  const art = {wall: '<span class="swk-art"><i></i></span>', power: '<span class="swk-art">' + POWER_SVG + '</span>', pill: '<span class="swk-art"><i>' + (e.on ? 'WŁ' : 'WYŁ') + '</i></span>',
    lever: '<span class="swk-art"><i></i></span>', neon: '<span class="swk-art">' + (e.kind === 'bulb' ? I.bulb : I.plug) + '</span>',
    tile: '<span class="swk-art">' + (e.kind === 'bulb' ? I.bulb : I.plug) + '</span>', led: '<span class="swk-art"><i></i></span>'}[style] || '';
  return '<button class="' + cls + '" data-a="toggle" data-id="' + esc(e.id) + '" aria-pressed="' + !!e.on + '">' + art + lab + '</button>';
}
