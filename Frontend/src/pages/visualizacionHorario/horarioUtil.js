// Apoyo de las vistas de semana, mes y rango (RF-14).
import { diasEntre } from '../../utils/fechas';

// Igual que el backend (serializers_horario.MAX_DIAS_RANGO).
export const MAX_DIAS_RANGO = 62;

// Color del ticket según el turno (1°, 2°, 3°); otros bloques comparten un color neutro.
export const claseTurno = (orden) => (orden >= 1 && orden <= 3 ? `hor-t${orden}` : 'hor-t-otro');

// Horas reales del bloque, tal como vienen del API: '23:00–06:30 (+1)'.
export const horasBloque = (bloque) =>
  bloque ? `${bloque.hora_inicio}–${bloque.hora_termino}${bloque.cruza_medianoche ? ' (+1)' : ''}` : '';

export const indexarBloques = (bloques = []) => Object.fromEntries(bloques.map((b) => [b.id_bloque, b]));

// Sin tildes ni mayúsculas, para buscar por nombre.
export const normalizar = (texto) =>
  texto.normalize('NFD').replace(/\p{Diacritic}/gu, '').toLowerCase().trim();

// Mensaje de error del rango personalizado, o '' si es válido.
export const validarRango = ({ desde, hasta }) => {
  if (!desde || !hasta) return 'Indica las fechas "desde" y "hasta".';
  if (desde > hasta) return 'La fecha "desde" no puede ser posterior a "hasta".';
  if (diasEntre(desde, hasta) > MAX_DIAS_RANGO) return `El rango no puede superar los ${MAX_DIAS_RANGO} días.`;
  return '';
};
