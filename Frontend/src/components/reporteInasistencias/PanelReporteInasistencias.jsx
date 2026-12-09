import { useState } from 'react';
import horarioService from '../../services/horario';
import { mensajeError } from '../../services/api';
import useReporteInasistencias from './useReporteInasistencias';
import {
  CLASE_ESTADO, ESTADOS, ETIQUETA_ESTADO, formatearFecha, formatearValor,
  hoyISO, primerDiaDelMesISO,
} from './formato';
import '../../pages/mallaDeTurnos/gestionMalla.css';
import './ReporteInasistencias.css';

const FORMATOS = [
  { valor: 'pdf', etiqueta: 'Descargar PDF', icono: 'bi-file-earmark-pdf' },
  { valor: 'xlsx', etiqueta: 'Descargar Excel', icono: 'bi-file-earmark-excel' },
];

const TARJETAS_RESUMEN = [
  { clave: 'total', etiqueta: 'Total de avisos', clase: '' },
  { clave: 'aprobados', etiqueta: 'Aprobados', clase: 'rep-resumen-aprobado' },
  { clave: 'pendientes', etiqueta: 'Pendientes', clase: 'rep-resumen-pendiente' },
  { clave: 'rechazados', etiqueta: 'Rechazados', clase: 'rep-resumen-rechazado' },
];

/**
 * Reporte de inasistencias (RF-20, RF-21): filtros desde/hasta/estado, período,
 * resumen, tabla y descarga en PDF o Excel con los mismos filtros. Los datos
 * vienen de reportes/inasistencias/datos/, la misma fuente que los archivos.
 *
 * Se usa en Reportes (solo lectura) y en la bandeja del encargado (con acciones):
 * - estadoInicial, desdeInicial, hastaInicial: filtros con que abre.
 * - avisarPendientesFuera: muestra el aviso de pendientes fuera del período.
 * - encabezadosExtra + renderExtras(fila, api): columnas adicionales al final
 *   (p. ej. Respaldo y Acciones). `api` = { aplicarCambioEstado, recargar }.
 * - renderCelda(columna, fila): contenido propio para una columna; undefined = el normal.
 */
const PanelReporteInasistencias = ({
  estadoInicial = '',
  desdeInicial = primerDiaDelMesISO(),
  hastaInicial = hoyISO(),
  avisarPendientesFuera = false,
  encabezadosExtra = [],
  renderExtras,
  renderCelda,
}) => {
  const [desde, setDesde] = useState(desdeInicial);
  const [hasta, setHasta] = useState(hastaInicial);
  const [estado, setEstado] = useState(estadoInicial);
  const [descargando, setDescargando] = useState('');
  const [errorDescarga, setErrorDescarga] = useState('');

  const errorDesde = desde ? '' : 'Indica la fecha "desde".';
  const errorHasta = hasta ? '' : 'Indica la fecha "hasta".';
  const rangoInvalido = Boolean(desde && hasta && desde > hasta);
  const filtrosValidos = !errorDesde && !errorHasta && !rangoInvalido;

  const { vista, cargando, error, recargar, aplicarCambioEstado } = useReporteInasistencias({
    desde, hasta, estado, activo: filtrosValidos,
  });
  const api = { aplicarCambioEstado, recargar };

  const descargar = async (formato) => {
    setErrorDescarga('');
    setDescargando(formato);
    try {
      await horarioService.descargarArchivo(
        `reportes/inasistencias/${formato}/`,
        { desde, hasta, estado: estado || undefined },
        `inasistencias_${desde}_${hasta}.${formato}`,
      );
    } catch (err) {
      setErrorDescarga(mensajeError(err));
    } finally {
      setDescargando('');
    }
  };

  // Pendientes fuera del período: solo tiene sentido si el filtro los dejaría ver.
  const fuera = vista?.pendientes_fuera_del_periodo;
  const mostrarFuera = avisarPendientesFuera && fuera?.cantidad > 0
    && (estado === '' || estado === 'pendiente');
  const ampliarPeriodo = () => {
    if (fuera.desde_mas_antiguo && fuera.desde_mas_antiguo < desde) setDesde(fuera.desde_mas_antiguo);
    if (fuera.hasta_mas_reciente && fuera.hasta_mas_reciente > hasta) setHasta(fuera.hasta_mas_reciente);
  };

  const columnas = vista?.columnas ?? [];

  return (
    <div className="rep-panel-inasistencias">
      <div className="rep-filtros">
        <label className="rep-campo">
          <span>Desde</span>
          <input
            type="date"
            className={`gm-input ${errorDesde || rangoInvalido ? 'rep-input-error' : ''}`}
            value={desde}
            max={hasta || undefined}
            required
            aria-invalid={Boolean(errorDesde || rangoInvalido)}
            onChange={(e) => setDesde(e.target.value)}
          />
          {errorDesde && <small className="rep-aviso">{errorDesde}</small>}
        </label>
        <label className="rep-campo">
          <span>Hasta</span>
          <input
            type="date"
            className={`gm-input ${errorHasta || rangoInvalido ? 'rep-input-error' : ''}`}
            value={hasta}
            min={desde || undefined}
            required
            aria-invalid={Boolean(errorHasta || rangoInvalido)}
            onChange={(e) => setHasta(e.target.value)}
          />
          {errorHasta && <small className="rep-aviso">{errorHasta}</small>}
        </label>
        <label className="rep-campo">
          <span>Estado</span>
          <select className="gm-input" value={estado} onChange={(e) => setEstado(e.target.value)}>
            <option value="">Todos</option>
            {ESTADOS.map((e) => <option key={e.valor} value={e.valor}>{e.etiqueta}</option>)}
          </select>
        </label>
      </div>

      {rangoInvalido && (
        <p className="rep-aviso">La fecha "desde" no puede ser posterior a "hasta".</p>
      )}

      {filtrosValidos && (
        <div className="rep-vista" aria-live="polite" aria-busy={cargando}>
          <p className="rep-periodo">
            <i className="bi bi-calendar-range"></i>{' '}
            Período: {formatearFecha(desde)} al {formatearFecha(hasta)}
            {estado && <span className="gm-muted"> · Estado: {ETIQUETA_ESTADO[estado]}</span>}
          </p>

          {mostrarFuera && (
            <div className="rep-fuera" role="status">
              <i className="bi bi-exclamation-triangle"></i>
              <span>
                Hay {fuera.cantidad} {fuera.cantidad === 1 ? 'aviso pendiente' : 'avisos pendientes'} fuera
                del período ({formatearFecha(fuera.desde_mas_antiguo)} al {formatearFecha(fuera.hasta_mas_reciente)}).
              </span>
              <button type="button" className="gm-btn" onClick={ampliarPeriodo}>
                Ampliar período
              </button>
            </div>
          )}

          {error && <p className="rep-aviso">{error}</p>}

          {cargando && !vista ? (
            <div className="gm-cargando">
              <span className="gm-spinner"></span> Cargando reporte...
            </div>
          ) : vista && (
            <>
              <div className={`rep-resumen ${cargando ? 'rep-actualizando' : ''}`}>
                {TARJETAS_RESUMEN.map((t) => (
                  <div key={t.clave} className={`rep-resumen-tarjeta ${t.clase}`}>
                    <span className="rep-resumen-numero">{vista.resumen[t.clave]}</span>
                    <span className="rep-resumen-etiqueta">{t.etiqueta}</span>
                  </div>
                ))}
              </div>

              {vista.filas.length === 0 ? (
                <p className="gm-muted">Sin avisos en el período.</p>
              ) : (
                <div className={`rep-tabla-scroll ${cargando ? 'rep-actualizando' : ''}`}>
                  <table className="gm-tabla rep-tabla">
                    <thead>
                      <tr>
                        {columnas.map((c) => <th key={c} scope="col">{c}</th>)}
                        {encabezadosExtra.map((c) => <th key={`extra-${c}`} scope="col">{c}</th>)}
                      </tr>
                    </thead>
                    <tbody>
                      {vista.filas.map((fila) => (
                        <tr key={fila.id_notificacion}>
                          {columnas.map((c) => {
                            const propio = renderCelda?.(c, fila);
                            if (propio !== undefined) return <td key={c}>{propio}</td>;
                            if (c === 'Estado') {
                              return (
                                <td key={c}>
                                  <span className={`gm-badge ${CLASE_ESTADO[fila.aviso?.estado] ?? ''}`}>{fila[c]}</span>
                                </td>
                              );
                            }
                            return <td key={c}>{formatearValor(fila[c])}</td>;
                          })}
                          {renderExtras?.(fila, api)}
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </>
          )}
        </div>
      )}

      {errorDescarga && <p className="rep-aviso">{errorDescarga}</p>}
      <div className="rep-acciones">
        {FORMATOS.map((f) => (
          <button
            key={f.valor}
            type="button"
            className="gm-btn gm-btn-primario"
            disabled={!filtrosValidos || descargando !== ''}
            onClick={() => descargar(f.valor)}
          >
            <i className={`bi ${f.icono}`}></i>
            {descargando === f.valor ? ' Generando...' : ` ${f.etiqueta}`}
          </button>
        ))}
      </div>
    </div>
  );
};

export default PanelReporteInasistencias;
