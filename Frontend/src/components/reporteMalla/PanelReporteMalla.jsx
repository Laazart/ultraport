import { useEffect, useState } from 'react';
import horarioService from '../../services/horario';
import { mensajeError } from '../../services/api';
import useReporteMalla from './useReporteMalla';
import { formatearFecha } from '../reporteInasistencias/formato';
import '../../pages/mallaDeTurnos/gestionMalla.css';
import '../reporteInasistencias/ReporteInasistencias.css';
import './ReporteMalla.css';

const FORMATOS = [
  { valor: 'pdf', etiqueta: 'Descargar PDF', icono: 'bi-file-earmark-pdf' },
  { valor: 'xlsx', etiqueta: 'Descargar Excel', icono: 'bi-file-earmark-excel' },
];

const BLOQUES = [
  { valor: '', etiqueta: 'Todos los turnos' },
  { valor: 'primer_turno', etiqueta: '1° turno' },
  { valor: 'segundo_turno', etiqueta: '2° turno' },
  { valor: 'tercer_turno', etiqueta: '3° turno' },
];

const TARJETAS_RESUMEN = [
  { clave: 'puestos', etiqueta: 'Puestos', clase: '' },
  { clave: 'cupos', etiqueta: 'Cupos', clase: '' },
  { clave: 'asignados', etiqueta: 'Asignados', clase: 'rep-resumen-aprobado' },
  { clave: 'sin_cubrir', etiqueta: 'Sin cubrir', clase: 'rep-resumen-rechazado' },
];

// Estado de la asignación (columna "Estado" con datos personales).
const CLASE_ESTADO_ASIGNACION = { Borrador: 'gm-badge-borrador', Confirmado: 'gm-badge-confirmado' };

const valorCelda = (valor) => (valor == null || valor === '' ? '—' : valor);

/**
 * Reporte de la malla publicada (RF-19): selección de malla y bloque, vista
 * agrupada como el PDF (bloque, faena, puesto y trabajadores), resumen de cupos
 * y descarga en PDF o Excel con la misma selección. Los datos vienen de
 * reportes/malla/<id>/datos/, la misma fuente que los archivos.
 */
const PanelReporteMalla = () => {
  const [mallas, setMallas] = useState([]);
  const [cargandoMallas, setCargandoMallas] = useState(true);
  const [errorMallas, setErrorMallas] = useState('');
  const [mallaId, setMallaId] = useState('');
  const [bloque, setBloque] = useState('');
  const [descargando, setDescargando] = useState('');
  const [errorDescarga, setErrorDescarga] = useState('');

  useEffect(() => {
    let vigente = true;
    const cargarMallas = async () => {
      try {
        const publicadas = await horarioService.listarMallasPublicadas();
        if (!vigente) return;
        setMallas(publicadas);
        if (publicadas.length > 0) setMallaId(String(publicadas[0].id_malla));
      } catch (err) {
        if (vigente) setErrorMallas(mensajeError(err, 'No se pudieron cargar las mallas.'));
      } finally {
        if (vigente) setCargandoMallas(false);
      }
    };
    cargarMallas();
    return () => {
      vigente = false;
    };
  }, []);

  const { vista, cargando, error } = useReporteMalla({ idMalla: mallaId, bloque });

  const descargar = async (formato) => {
    const malla = mallas.find((m) => String(m.id_malla) === mallaId);
    const sufijo = bloque ? `_${bloque}` : '';
    setErrorDescarga('');
    setDescargando(formato);
    try {
      await horarioService.descargarArchivo(
        `reportes/malla/${mallaId}/${formato}/`,
        bloque ? { bloque } : {},
        `horario_${malla?.fecha ?? mallaId}${sufijo}.${formato}`,
      );
    } catch (err) {
      setErrorDescarga(mensajeError(err));
    } finally {
      setDescargando('');
    }
  };

  if (cargandoMallas) {
    return (
      <div className="gm-cargando">
        <span className="gm-spinner"></span> Cargando mallas...
      </div>
    );
  }
  if (errorMallas) return <p className="rep-aviso">{errorMallas}</p>;
  if (mallas.length === 0) return <p className="gm-muted">No hay mallas publicadas para exportar.</p>;

  const columnas = vista?.columnas ?? [];
  const etiquetaBloque = BLOQUES.find((b) => b.valor === bloque)?.etiqueta;

  return (
    <div className="rep-panel-inasistencias">
      <div className="rep-filtros">
        <label className="rep-campo">
          <span>Malla</span>
          <select className="gm-input" value={mallaId} onChange={(e) => setMallaId(e.target.value)}>
            {mallas.map((m) => (
              <option key={m.id_malla} value={m.id_malla}>Malla del {formatearFecha(m.fecha)}</option>
            ))}
          </select>
        </label>
        <label className="rep-campo">
          <span>Bloque</span>
          <select className="gm-input" value={bloque} onChange={(e) => setBloque(e.target.value)}>
            {BLOQUES.map((b) => <option key={b.valor || 'todos'} value={b.valor}>{b.etiqueta}</option>)}
          </select>
        </label>
      </div>

      <div className="rep-vista" aria-live="polite" aria-busy={cargando}>
        {vista && (
          <p className="rep-periodo">
            <i className="bi bi-calendar3"></i>{' '}
            Malla del {formatearFecha(vista.malla.fecha)}
            <span className="gm-muted"> · {vista.malla.estado_texto}</span>
            {bloque && <span className="gm-muted"> · {etiquetaBloque}</span>}
          </p>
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

            {vista.bloques.length === 0 ? (
              <p className="gm-muted">La malla no tiene turnos en este bloque.</p>
            ) : (
              <div className={`rep-tabla-scroll rmal-scroll ${cargando ? 'rep-actualizando' : ''}`}>
                {vista.bloques.map((b) => (
                  <section key={b.nombre_bloque} className="rmal-bloque">
                    <h3 className="rmal-bloque-titulo">
                      {b.etiqueta} <span className="gm-muted">· {b.horario}</span>
                    </h3>
                    {b.faenas.map((f) => (
                      <div key={`${b.nombre_bloque}-${f.nombre}`} className="rmal-faena">
                        <h4 className="rmal-faena-titulo">
                          {f.nombre}
                          {f.area && <span className="gm-muted"> · {f.area}</span>}
                        </h4>
                        {f.puestos.map((p) => {
                          const incompleto = p.asignados < p.cupos;
                          return (
                            <div key={p.id_turno} className="rmal-puesto">
                              <div className="rmal-puesto-cabecera">
                                <strong>{p.puesto}</strong>
                                {p.maquina && <span className="gm-muted"> · {p.maquina}</span>}
                                <span className={`gm-badge ${incompleto ? 'gm-badge-borrador' : 'gm-badge-confirmado'}`}>
                                  {p.asignados}/{p.cupos} cupos
                                </span>
                              </div>
                              {p.trabajadores.length === 0 ? (
                                <p className="gm-muted rmal-vacio">Sin trabajadores asignados</p>
                              ) : (
                                <table className="gm-tabla rep-tabla rmal-tabla">
                                  <thead>
                                    <tr>{columnas.map((c) => <th key={c} scope="col">{c}</th>)}</tr>
                                  </thead>
                                  <tbody>
                                    {p.trabajadores.map((t, i) => (
                                      <tr key={`${p.id_turno}-${t['Código'] ?? i}`}>
                                        {columnas.map((c) => (
                                          <td key={c}>
                                            {c === 'Estado' ? (
                                              <span className={`gm-badge ${CLASE_ESTADO_ASIGNACION[t[c]] ?? ''}`}>{t[c]}</span>
                                            ) : valorCelda(t[c])}
                                          </td>
                                        ))}
                                      </tr>
                                    ))}
                                  </tbody>
                                </table>
                              )}
                            </div>
                          );
                        })}
                      </div>
                    ))}
                  </section>
                ))}
              </div>
            )}
          </>
        )}
      </div>

      {errorDescarga && <p className="rep-aviso">{errorDescarga}</p>}
      <div className="rep-acciones">
        {FORMATOS.map((f) => (
          <button
            key={f.valor}
            type="button"
            className="gm-btn gm-btn-primario"
            disabled={!mallaId || descargando !== ''}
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

export default PanelReporteMalla;
