// Helpers de fecha compartidos (horario, gestión de malla y calendario).
// Las fechas viajan como 'YYYY-MM-DD' (hora local, sin zona horaria).

const dos = (n) => String(n).padStart(2, '0');

export const aISO = (d) => `${d.getFullYear()}-${dos(d.getMonth() + 1)}-${dos(d.getDate())}`;

export const hoyISO = () => aISO(new Date());

export const desdeISO = (iso) => {
  const [a, m, d] = iso.split('-').map(Number);
  return new Date(a, m - 1, d);
};

export const sumarDias = (iso, dias) => {
  const d = desdeISO(iso);
  d.setDate(d.getDate() + dias);
  return aISO(d);
};

// Lunes de la semana que contiene la fecha (lunes a domingo).
export const lunesDe = (iso) => sumarDias(iso, -((desdeISO(iso).getDay() + 6) % 7));

export const formatearFecha = (iso) => {
  const [a, m, d] = iso.split('-');
  return `${d}-${m}-${a}`;
};

// '2026-11-16' → '16-11'
export const fechaCorta = (iso) => {
  const [, m, d] = iso.split('-');
  return `${d}-${m}`;
};

export const diaSemana = (iso) => desdeISO(iso).toLocaleDateString('es-CL', { weekday: 'long' });

// '2026-11-16' → 'Lun 16-11'
export const diaCorto = (iso) => {
  const nombre = desdeISO(iso).toLocaleDateString('es-CL', { weekday: 'short' }).replace('.', '');
  return `${nombre.charAt(0).toUpperCase()}${nombre.slice(1)} ${fechaCorta(iso)}`;
};

// Días entre dos fechas, ambas inclusive ('2026-12-01', '2026-12-07' → 7).
export const diasEntre = (desde, hasta) =>
  Math.round((desdeISO(hasta) - desdeISO(desde)) / 86400000) + 1;

// Lista de fechas de `desde` a `hasta`, ambas inclusive.
export const fechasEntre = (desde, hasta) =>
  Array.from({ length: Math.max(diasEntre(desde, hasta), 0) }, (_, i) => sumarDias(desde, i));

export const inicioMes = (iso) => `${iso.slice(0, 7)}-01`;

export const finMes = (iso) => {
  const d = desdeISO(inicioMes(iso));
  return aISO(new Date(d.getFullYear(), d.getMonth() + 1, 0));
};

// Mismo día del mes `n` meses después (o el último día si no existe: 31-01 + 1 → 28-02).
export const sumarMeses = (iso, n) => {
  const [a, m, d] = iso.split('-').map(Number);
  const ultimo = new Date(a, m - 1 + n + 1, 0).getDate();
  return aISO(new Date(a, m - 1 + n, Math.min(d, ultimo)));
};

// Semanas completas (lunes a domingo) que cubren el mes de la fecha.
export const grillaMes = (iso) => fechasEntre(lunesDe(inicioMes(iso)), sumarDias(lunesDe(finMes(iso)), 6));

// 'diciembre de 2026' → 'Diciembre 2026'
export const tituloMes = (iso) => {
  const texto = desdeISO(iso).toLocaleDateString('es-CL', { month: 'long', year: 'numeric' }).replace(' de ', ' ');
  return `${texto.charAt(0).toUpperCase()}${texto.slice(1)}`;
};

export const DIAS_CORTOS = ['Lun', 'Mar', 'Mié', 'Jue', 'Vie', 'Sáb', 'Dom'];

export const rangoHorario = (b) =>
  `${b.hora_inicio} – ${b.hora_termino}${b.cruza_medianoche ? ' (+1 día)' : ''}`;
