// Períodos del calendario (mes o semana de lunes a domingo) a partir de una fecha ancla.
import { fechaCorta, fechasEntre, formatearFecha, grillaMes, lunesDe, sumarDias, sumarMeses, tituloMes } from '../../utils/fechas';

export const diasVisibles = (vista, fecha) => {
  if (vista === 'semana') {
    const lunes = lunesDe(fecha);
    return fechasEntre(lunes, sumarDias(lunes, 6));
  }
  return grillaMes(fecha);
};

export const tituloPeriodo = (vista, fecha) => {
  if (vista === 'semana') {
    const lunes = lunesDe(fecha);
    return `${fechaCorta(lunes)} al ${formatearFecha(sumarDias(lunes, 6))}`;
  }
  return tituloMes(fecha);
};

// Misma fecha un período antes (n = -1) o después (n = 1).
export const moverPeriodo = (vista, fecha, n) =>
  vista === 'semana' ? sumarDias(fecha, 7 * n) : sumarMeses(fecha, n);

export const contienePeriodo = (vista, fecha, otra) =>
  vista === 'semana' ? lunesDe(fecha) === lunesDe(otra) : fecha.slice(0, 7) === otra.slice(0, 7);
