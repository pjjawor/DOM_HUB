/* Sklada moduly ze wszystkich tematow w jeden rejestr (raz, przy starcie). */
import {energyModules} from './energy.js';
import {homeModules} from './home.js';
import {infoModules} from './info.js';
import {lightsModules} from './lights.js';
import {mochiModules} from './mochi.js';
import {MODULES} from './registry.js';
import {timeModules} from './time.js';
import {weatherModules} from './weather.js';

export function registerModules() {
  Object.assign(MODULES, timeModules, lightsModules, homeModules, energyModules, weatherModules, infoModules, mochiModules);
}
