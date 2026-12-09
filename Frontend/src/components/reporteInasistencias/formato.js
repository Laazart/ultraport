// Fechas y textos del reporte de inasistencias (vista previa en Reportes y bandeja).

const aISO = (fecha) => fecha.toLocaleDateString('en-CA'); // AAAA-MM-DD local

export const hoyISO = () => aISO(new Date());

export const primerDiaDelMesISO = () => {
  const d = new Date();
  return aISO(new Date(d.getFullYear(), d.getMonth(), 1));
};

export const ultimoDiaDelMesISO = () => {
  const d = new Date();
  return aISO(new Date(d.getFullYear(), d.getMonth() + 1, 0));
};

// 'AAAA-MM-DD' -> 'DD-MM-AAAA'
export const formatearFecha = (iso) => {
  const [a, m, d] = iso.split('-');
  return `${d}-${m}-${a}`;
};

// Valores que llegan del backend (fechas ISO) al formato del PDF y el Excel.
const RE_FECHA = /^\d{4}-\d{2}-\d{2}$/;
const RE_FECHA_HORA = /^(\d{4}-\d{2}-\d{2})T(\d{2}:\d{2})/;
export const formatearValor = (valor) => {
  if (valor == null || valor === '') return '—';
  const texto = String(valor);
  const conHora = texto.match(RE_FECHA_HORA);
  if (conHora) return `${formatearFecha(conHora[1])} ${conHora[2]}`;
  if (RE_FECHA.test(texto)) return formatearFecha(texto);
  return texto;
};

// "12-11-2026" o "12-11-2026 al 14-11-2026" para una fila del reporte.
export const rangoDeFila = (fila) => (
  !fila.Hasta || fila.Hasta === fila.Desde
    ? formatearFecha(fila.Desde)
    : `${formatearFecha(fila.Desde)} al ${formatearFecha(fila.Hasta)}`
);

export const ESTADOS = [
  { valor: 'pendiente', etiqueta: 'Pendiente' },
  { valor: 'aprobado', etiqueta: 'Aprobado' },
  { valor: 'rechazado', etiqueta: 'Rechazado' },
];

export const ETIQUETA_ESTADO = Object.fromEntries(ESTADOS.map((e) => [e.valor, e.etiqueta]));

export const CLASE_ESTADO = {
  pendiente: 'gm-badge-borrador',
  aprobado: 'gm-badge-confirmado',
  rechazado: 'gm-badge-rechazado',
};

// Mismo cálculo que el backend (reporte_inasistencias): cuenta las filas.
export const resumenDeFilas = (filas) => {
  const cuenta = { pendiente: 0, aprobado: 0, rechazado: 0 };
  filas.forEach((f) => { cuenta[f.aviso.estado] = (cuenta[f.aviso.estado] ?? 0) + 1; });
  return {
    total: filas.length,
    aprobados: cuenta.aprobado,
    pendientes: cuenta.pendiente,
    rechazados: cuenta.rechazado,
  };
};
