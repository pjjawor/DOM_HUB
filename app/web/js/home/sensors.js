/* Miary czujnikow (te same klucze co MEASURES w devices/sensors.py). */
import {S} from '../core/state.js';

/* miary czujnikow: te same klucze co MEASURES w sensors.py */
export const MEAS = {
  temperature: {n: 'Temperatura', u: '°C', d: 1, e: '🌡️'}, humidity: {n: 'Wilgotność', u: '%', d: 0, e: '💧'}, pressure: {n: 'Ciśnienie', u: 'hPa', d: 0, e: '🧭'},
  illuminance: {n: 'Jasność', u: 'lx', d: 0, e: '☀️'}, co2: {n: 'CO₂', u: 'ppm', d: 0, e: '🫧'}, pm25: {n: 'Pył PM2.5', u: 'µg/m³', d: 0, e: '🌫️'},
  moisture: {n: 'Wilgotność gleby', u: '%', d: 0, e: '🌱'}, battery: {n: 'Bateria', u: '%', d: 0, e: '🔋'}, voltage: {n: 'Napięcie', u: 'V', d: 2, e: '⚡'},
  power: {n: 'Moc', u: 'W', d: 0, e: '⚡'}, rotation: {n: 'Kąt', u: '°', d: 0, e: '📐'},
  contact: {n: 'Otwarcie', e: '🚪', yes: 'otwarte', no: 'zamknięte'}, motion: {n: 'Ruch', e: '🏃', yes: 'wykryto ruch', no: 'bez ruchu'},
  occupancy: {n: 'Obecność', e: '🧍', yes: 'ktoś jest', no: 'nikogo nie ma'}, smoke: {n: 'Dym', e: '🔥', yes: 'dym', no: 'brak dymu', al: 1},
  gas: {n: 'Gaz', e: '🔥', yes: 'gaz', no: 'brak gazu', al: 1}, co: {n: 'Czad', e: '☠️', yes: 'czad', no: 'brak czadu', al: 1},
  water: {n: 'Woda', e: '💦', yes: 'zalanie', no: 'sucho', al: 1}, vibration: {n: 'Wibracje', e: '📳', yes: 'wibracje', no: 'spokój'},
  battery_low: {n: 'Słaba bateria', e: '🪫', yes: 'słaba', no: 'dobra'}, button: {n: 'Przycisk', e: '🔘'},
};

export const sensorsNow = () => (S.state && S.state.sensors) || [];
