import { useEffect, useState } from 'react';
import horarioVistaService from '../../services/horarioVista';
import { mensajeError } from '../../services/api';
import Calendario, { BarraCalendario, Leyenda } from '../../components/calendario/Calendario';
import {
  contienePeriodo, diasVisibles, moverPeriodo, tituloPeriodo,
} from '../../components/calendario/periodo';
import {
  diaSemana, diasEntre, fechaCorta, finMes, formatearFecha, hoyISO, inicioMes, sumarDias,
} from '../../utils/fechas';
import DiaTrabajador from './DiaTrabajador';
import MatrizHorario from './MatrizHorario';
import { claseTurno, horasBloque, indexarBloques, validarRango } from './horarioUtil';

// RF-14: horario por semana, mes o rango personalizado. Una sola consulta por
// período (GET /api/horario/rango/). El trabajador ve sus tickets por día; el
// encargado y el administrador, la matriz con filtros.

const DIAS_RANGO_INICIAL = 14;

// Desde/hasta que se piden al API. En el mes, el trabajador ve la grilla
// completa (con los días de los meses vecinos); la matriz, solo los del mes.
const periodoDe = (modo, fecha, rango, esTrabajador) => {
  if (modo === 'rango') return validarRango(rango) ? null : rango;
  if (modo === 'mes' && !esTrabajador) return { desde: inicioMes(fecha), hasta: finMes(fecha) };
  const dias = diasVisibles(modo, fecha);
  return { desde: dias[0], hasta: dias[dias.length - 1] };
};

const leyendaTurnos = (bloques) =>
  bloques.map((b) => ({ clase: claseTurno(b.orden), texto: `${b.orden}° turno · ${horasBloque(b)}` }));

const SelectorRango = ({ rango, onCambiar, error }) => (
  <div className="hor-rango">
    <label>
      <span>Desde</span>
      <input
        type="date"
        className="form-control hor-input"
        value={rango.desde}
        onChange={(e) => onCambiar({ ...rango, desde: e.target.value })}
      />
    </label>
    <label>
      <span>Hasta</span>
      <input
        type="date"
        className="form-control hor-input"
        value={rango.hasta}
        min={rango.desde || undefined}
        onChange={(e) => onCambiar({ ...rango, hasta: e.target.value })}
      />
    </label>
    {!error && <span className="hor-muted">{diasEntre(rango.desde, rango.hasta)} días</span>}
    {error && (
      <span className="hor-rango-error" role="alert">
        <i className="bi bi-exclamation-circle"></i> {error}
      </span>
    )}
  </div>
);

// Semana y rango del trabajador: un recuadro por día, como la antigua "Mi semana".
// En la semana, 7 columnas; en el rango (puede empezar cualquier día), las que quepan.
const AgendaTrabajador = ({ dias, bloques, hoy, semana = false }) => (
  <div className={semana ? 'hor-semana-dias' : 'hor-agenda'}>
    {dias.map((dia) => (
      <article
        key={dia.fecha}
        className={[
          'hor-dia-card',
          dia.estado,
          dia.turnos.length > 0 ? claseTurno(dia.turnos[0].orden) : '',
          dia.fecha === hoy ? 'hoy' : '',
        ].filter(Boolean).join(' ')}
        aria-label={`${diaSemana(dia.fecha)} ${formatearFecha(dia.fecha)}`}
      >
        <header className="hor-dia-cabecera">
          <span className="hor-dia-nombre">{diaSemana(dia.fecha)}</span>
          <span className="hor-dia-fecha">{semana ? fechaCorta(dia.fecha) : formatearFecha(dia.fecha)}</span>
          {dia.fecha === hoy && <span className="hor-tu">Hoy</span>}
        </header>
        <DiaTrabajador dia={dia} bloques={bloques} />
      </article>
    ))}
  </div>
);

const VistaPeriodo = ({ modo, esTrabajador }) => {
  const hoy = hoyISO();
  // Fecha ancla de la semana o el mes; se conserva al cambiar entre ambos.
  const [fecha, setFecha] = useState(hoy);
  const [rango, setRango] = useState({ desde: hoy, hasta: sumarDias(hoy, DIAS_RANGO_INICIAL - 1) });
  const [data, setData] = useState(null);
  // Período (desde|hasta) cuya respuesta ya llegó, con o sin error.
  const [cargado, setCargado] = useState(null);
  const [error, setError] = useState('');

  const errorRango = modo === 'rango' ? validarRango(rango) : '';
  const periodo = periodoDe(modo, fecha, rango, esTrabajador);
  const clave = periodo ? `${periodo.desde}|${periodo.hasta}` : null;
  const cargando = clave !== null && cargado !== clave;

  useEffect(() => {
    if (!clave) return undefined;
    const [desde, hasta] = clave.split('|');
    let vigente = true;
    horarioVistaService
      .obtenerRango(desde, hasta)
      .then((respuesta) => {
        if (!vigente) return;
        setData(respuesta);
        setError('');
      })
      .catch((err) => vigente && setError(mensajeError(err, 'No se pudo cargar el horario.')))
      .finally(() => vigente && setCargado(clave));
    return () => {
      vigente = false;
    };
  }, [clave]);

  const misDias = Array.isArray(data?.mis_dias) ? data.mis_dias : null;
  // La respuesta trae siempre uno de los dos; si no, se avisa en vez de quedar en blanco.
  const sinHorario = Boolean(data) && !misDias && !Array.isArray(data.matriz);
  const bloques = indexarBloques(data?.bloques);
  const porFecha = Object.fromEntries((misDias ?? []).map((d) => [d.fecha, d]));
  const leyenda = data ? leyendaTurnos(data.bloques) : null;

  // Barra para la matriz y la agenda (el calendario del trabajador trae la suya).
  const barra =
    modo === 'rango' ? (
      <SelectorRango rango={rango} onCambiar={setRango} error={errorRango} />
    ) : (
      <BarraCalendario
        titulo={tituloPeriodo(modo, fecha)}
        etiqueta={modo === 'semana' ? 'Semana' : 'Mes'}
        onAnterior={() => setFecha(moverPeriodo(modo, fecha, -1))}
        onSiguiente={() => setFecha(moverPeriodo(modo, fecha, 1))}
        onHoy={() => setFecha(hoy)}
        enHoy={contienePeriodo(modo, fecha, hoy)}
      />
    );

  // El calendario (con su propia barra) solo para el mes del trabajador.
  const usaCalendario = misDias && modo === 'mes';

  return (
    <div className="hor-contenedor hor-contenedor-ancho">
      {!usaCalendario && barra}

      {error && <div className="alert alert-danger p-2">{error}</div>}
      {cargando && !data && <p className="hor-muted">Cargando...</p>}
      {sinHorario && !cargando && !error && (
        <div className="alert alert-danger p-2">
          El servidor respondió sin el horario de este período. Recarga la página e inténtalo de nuevo.
        </div>
      )}

      {data && !errorRango && (
        <div className={cargando ? 'hor-cargando' : ''}>
          {usaCalendario && (
            <Calendario
              vista={modo}
              fecha={fecha}
              onCambiarFecha={setFecha}
              cargando={cargando}
              renderDia={(f) => <DiaTrabajador dia={porFecha[f]} bloques={bloques} compacto />}
              leyenda={leyenda}
            />
          )}

          {misDias && modo !== 'mes' && (
            <>
              <AgendaTrabajador dias={misDias} bloques={bloques} hoy={hoy} semana={modo === 'semana'} />
              <Leyenda items={leyenda} />
            </>
          )}

          {!misDias && data.matriz && (
            <>
              <MatrizHorario data={data} hoy={hoy} />
              <Leyenda items={leyenda} />
            </>
          )}
        </div>
      )}
    </div>
  );
};

export default VistaPeriodo;
