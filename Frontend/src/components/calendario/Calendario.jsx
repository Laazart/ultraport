import { DIAS_CORTOS, diaSemana, formatearFecha, hoyISO } from '../../utils/fechas';
import { contienePeriodo, diasVisibles, moverPeriodo, tituloPeriodo } from './periodo';
import './Calendario.css';

// Calendario reutilizable (RF-14): vista mensual o semanal, semanas de lunes a
// domingo. No pide datos: el padre controla la fecha ancla (`fecha`), pinta cada
// día con `renderDia` / `claseDia` y pide al API el rango de `diasVisibles`
// (periodo.js).

// Barra de navegación: anterior / siguiente / Hoy y, a la derecha, lo que el padre agregue.
export const BarraCalendario = ({ titulo, etiqueta = 'Período', onAnterior, onSiguiente, onHoy, enHoy, children }) => (
  <div className="cal-barra">
    <div className="cal-nav">
      <button type="button" className="cal-icono" aria-label={`${etiqueta} anterior`} title={`${etiqueta} anterior`} onClick={onAnterior}>
        <i className="bi bi-chevron-left"></i>
      </button>
      <span className="cal-titulo" aria-live="polite">{titulo}</span>
      <button type="button" className="cal-icono" aria-label={`${etiqueta} siguiente`} title={`${etiqueta} siguiente`} onClick={onSiguiente}>
        <i className="bi bi-chevron-right"></i>
      </button>
      {onHoy && (
        <button type="button" className="cal-hoy" onClick={onHoy} disabled={enHoy}>
          Hoy
        </button>
      )}
    </div>
    {children && <div className="cal-extra">{children}</div>}
  </div>
);

export const Leyenda = ({ items }) => (
  <ul className="cal-leyenda">
    {items.map((item) => (
      <li key={item.texto}>
        <span className={`cal-muestra ${item.clase}`} aria-hidden="true"></span>
        {item.texto}
      </li>
    ))}
  </ul>
);

const Calendario = ({
  vista = 'mes',
  fecha,
  onCambiarFecha,
  renderDia,
  claseDia,
  onClickDia,
  diaHabilitado,
  etiquetaDia,
  leyenda,
  cargando = false,
  extraBarra,
}) => {
  const hoy = hoyISO();
  const dias = diasVisibles(vista, fecha);
  const mes = fecha.slice(0, 7);
  const semanas = Array.from({ length: dias.length / 7 }, (_, i) => dias.slice(i * 7, i * 7 + 7));

  const renderCelda = (f) => {
    const info = {
      esHoy: f === hoy,
      pasado: f < hoy,
      fueraDeMes: vista === 'mes' && f.slice(0, 7) !== mes,
    };
    const clases = [
      'cal-dia',
      info.esHoy && 'hoy',
      info.pasado && 'pasado',
      info.fueraDeMes && 'fuera-mes',
      claseDia?.(f, info),
    ].filter(Boolean).join(' ');
    const contenido = (
      <>
        <span className="cal-num">
          {Number(f.slice(8))}
          {info.esHoy && <span className="cal-hoy-tag">Hoy</span>}
        </span>
        {renderDia?.(f, info)}
      </>
    );
    const etiqueta = etiquetaDia?.(f, info) ?? `${diaSemana(f)} ${formatearFecha(f)}`;
    const clicable = onClickDia && (diaHabilitado ? diaHabilitado(f, info) : true);
    return clicable ? (
      <button key={f} type="button" className={`${clases} clicable`} aria-label={etiqueta} onClick={() => onClickDia(f, info)}>
        {contenido}
      </button>
    ) : (
      <div key={f} className={clases} title={etiqueta}>
        {contenido}
      </div>
    );
  };

  return (
    <div className={`cal cal-vista-${vista}`}>
      <BarraCalendario
        titulo={tituloPeriodo(vista, fecha)}
        etiqueta={vista === 'semana' ? 'Semana' : 'Mes'}
        onAnterior={() => onCambiarFecha(moverPeriodo(vista, fecha, -1))}
        onSiguiente={() => onCambiarFecha(moverPeriodo(vista, fecha, 1))}
        onHoy={() => onCambiarFecha(hoy)}
        enHoy={contienePeriodo(vista, fecha, hoy)}
      >
        {extraBarra}
      </BarraCalendario>

      <div className={`cal-grilla ${cargando ? 'cargando' : ''}`} aria-busy={cargando}>
        <div className="cal-fila cal-cabecera" aria-hidden="true">
          {DIAS_CORTOS.map((d) => (
            <span key={d}>{d}</span>
          ))}
        </div>
        {semanas.map((semana) => (
          <div key={semana[0]} className="cal-fila">
            {semana.map(renderCelda)}
          </div>
        ))}
      </div>

      {leyenda && <Leyenda items={leyenda} />}
    </div>
  );
};

export default Calendario;
