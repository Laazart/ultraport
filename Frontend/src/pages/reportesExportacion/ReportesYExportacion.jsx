import { useEffect, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import authService from '../../services/auth';
import TextoRol from '../../components/TextoRol';
import horarioService from '../../services/horario';
import { mensajeError } from '../../services/api';
import '../home/home.css';
import '../mallaDeTurnos/gestionMalla.css';
import './ReportesYExportacion.css';

const RUTA_HOME = '/home';
// Mismos roles que muestran el módulo en Home.
const ROLES_REPORTES = [1, 2]; // Administrador, Planificador

const FORMATOS = [
  { valor: 'pdf', etiqueta: 'Descargar PDF', icono: 'bi-file-earmark-pdf' },
  { valor: 'xlsx', etiqueta: 'Descargar Excel', icono: 'bi-file-earmark-excel' },
];

const hoyISO = () => new Date().toLocaleDateString('en-CA');

const primerDiaDelMesISO = () => {
  const d = new Date();
  return new Date(d.getFullYear(), d.getMonth(), 1).toLocaleDateString('en-CA');
};

const formatearFecha = (iso) => {
  const [a, m, d] = iso.split('-');
  return `${d}-${m}-${a}`;
};

// Valores de la vista previa: fechas ISO del backend al formato del PDF/Excel.
const RE_FECHA = /^\d{4}-\d{2}-\d{2}$/;
const RE_FECHA_HORA = /^(\d{4}-\d{2}-\d{2})T(\d{2}:\d{2})/;
const formatearValor = (valor) => {
  if (valor == null || valor === '') return '—';
  const texto = String(valor);
  const conHora = texto.match(RE_FECHA_HORA);
  if (conHora) return `${formatearFecha(conHora[1])} ${conHora[2]}`;
  if (RE_FECHA.test(texto)) return formatearFecha(texto);
  return texto;
};

const CLASE_ESTADO = {
  Aprobado: 'gm-badge-confirmado',
  Pendiente: 'gm-badge-borrador',
  Rechazado: 'gm-badge-rechazado',
};

const TARJETAS_RESUMEN = [
  { clave: 'total', etiqueta: 'Total de avisos', clase: '' },
  { clave: 'aprobados', etiqueta: 'Aprobados', clase: 'rep-resumen-aprobado' },
  { clave: 'pendientes', etiqueta: 'Pendientes', clase: 'rep-resumen-pendiente' },
  { clave: 'rechazados', etiqueta: 'Rechazados', clase: 'rep-resumen-rechazado' },
];

const ETIQUETA_ESTADO = { pendiente: 'Pendiente', aprobado: 'Aprobado', rechazado: 'Rechazado' };

const ReportesYExportacion = () => {
  const [usuario, setUsuario] = useState(null);
  const [mallasPublicadas, setMallasPublicadas] = useState([]);
  const [cargandoMallas, setCargandoMallas] = useState(true);
  const [mallaId, setMallaId] = useState('');
  const [bloque, setBloque] = useState('');
  const [desde, setDesde] = useState(primerDiaDelMesISO());
  const [hasta, setHasta] = useState(hoyISO());
  const [estado, setEstado] = useState('');
  const [descargando, setDescargando] = useState('');
  const [error, setError] = useState('');
  // Vista previa del reporte de inasistencias para el rango y estado elegidos.
  const [vista, setVista] = useState(null);
  const [cargandoVista, setCargandoVista] = useState(false);
  const [errorVista, setErrorVista] = useState('');
  const navigate = useNavigate();

  const errorDesde = desde ? '' : 'Indica la fecha "desde".';
  const errorHasta = hasta ? '' : 'Indica la fecha "hasta".';
  const rangoInvalido = Boolean(desde && hasta && desde > hasta);
  const filtrosValidos = !errorDesde && !errorHasta && !rangoInvalido;

  useEffect(() => {
    // Con filtros inválidos no se pide nada; la vista se oculta al renderizar.
    if (!usuario || !filtrosValidos) return undefined;
    // Si llega la respuesta de un rango anterior, se descarta.
    let vigente = true;
    const cargarVista = async () => {
      setCargandoVista(true);
      setErrorVista('');
      try {
        const datos = await horarioService.previsualizarInasistencias({ desde, hasta, estado });
        if (vigente) setVista(datos);
      } catch (err) {
        if (!vigente) return;
        setVista(null);
        setErrorVista(mensajeError(err, 'No se pudo cargar la vista previa del reporte.'));
      } finally {
        if (vigente) setCargandoVista(false);
      }
    };
    cargarVista();
    return () => {
      vigente = false;
    };
  }, [usuario, desde, hasta, estado, filtrosValidos]);

  useEffect(() => {
    const currentUser = authService.getCurrentUser();
    if (!currentUser) {
      navigate('/login');
      return;
    }
    if (!ROLES_REPORTES.includes(Number(currentUser.id_rol))) {
      navigate(RUTA_HOME);
      return;
    }
    setUsuario(currentUser);

    horarioService
      .listarMallasPublicadas()
      .then((publicadas) => {
        setMallasPublicadas(publicadas);
        if (publicadas.length > 0) setMallaId(String(publicadas[0].id_malla));
      })
      .catch((err) => setError(mensajeError(err, 'No se pudieron cargar las mallas.')))
      .finally(() => setCargandoMallas(false));
  }, [navigate]);

  const descargar = async (clave, fn) => {
    setError('');
    setDescargando(clave);
    try {
      await fn();
    } catch (err) {
      setError(mensajeError(err));
    } finally {
      setDescargando('');
    }
  };

  // formato: 'pdf' | 'xlsx'. Mismos filtros para ambos formatos.
  const exportarMalla = (formato) => {
    const malla = mallasPublicadas.find((m) => String(m.id_malla) === mallaId);
    const sufijo = bloque ? `_${bloque}` : '';
    return descargar(`malla-${formato}`, () =>
      horarioService.descargarArchivo(
        `reportes/malla/${mallaId}/${formato}/`,
        bloque ? { bloque } : {},
        `horario_${malla?.fecha ?? mallaId}${sufijo}.${formato}`,
      )
    );
  };

  const exportarInasistencias = (formato) =>
    descargar(`inasistencias-${formato}`, () =>
      horarioService.descargarArchivo(
        `reportes/inasistencias/${formato}/`,
        { desde, hasta, estado: estado || undefined },
        `inasistencias_${desde}_${hasta}.${formato}`,
      )
    );

  const botonesDescarga = (reporte, exportar, deshabilitado) =>
    FORMATOS.map((f) => (
      <button
        key={f.valor}
        className="gm-btn gm-btn-primario"
        disabled={deshabilitado || descargando !== ''}
        onClick={() => exportar(f.valor)}
      >
        <i className={`bi ${f.icono}`}></i>
        {descargando === `${reporte}-${f.valor}` ? ' Generando...' : ` ${f.etiqueta}`}
      </button>
    ));

  const handleLogout = async () => {
    await authService.logout();
    navigate('/login');
  };

  return (
    <div className="up-shell">
      <div className="up-topbar">
        <div className="up-brand">
          <img src="/logo/logo-ultraport-color.svg" alt="Ultraport" className="up-logo" />
          <span className="sub">Panel de Turnos<TextoRol /></span>
        </div>
        <div className="up-user">
          {usuario && (
            <div className="who">
              <div className="name">{usuario.nombres} {usuario.apellidos}</div>
              <div className="rol">{usuario.rut}</div>
            </div>
          )}
          <button onClick={handleLogout} className="up-logout">
            <i className="bi bi-box-arrow-right"></i>
            Cerrar sesión
          </button>
        </div>
      </div>

      <div className="up-subbar">
        <button onClick={() => navigate(RUTA_HOME)} className="up-back">
          <i className="bi bi-arrow-left"></i>
          Volver
        </button>
      </div>

      <div className="up-hero">
        <h1>Reportes y Exportación</h1>
        <p>Exporta horarios publicados e historial de inasistencias en PDF o Excel</p>
      </div>

      <div className="gm-contenedor">
        {error && (
          <div className="gm-alerta">
            <i className="bi bi-exclamation-octagon"></i> {error}
          </div>
        )}

        <section className="gm-panel rep-panel">
          <div className="gm-panel-titulo">
            <i className="bi bi-calendar3"></i> Horario publicado
          </div>
          <p className="gm-muted rep-descripcion">
            Genera el PDF o Excel de la malla definitiva, agrupado por área y bloque de turno.
          </p>

          {cargandoMallas ? (
            <div className="gm-cargando">
              <span className="gm-spinner"></span> Cargando mallas...
            </div>
          ) : mallasPublicadas.length === 0 ? (
            <p className="gm-muted">No hay mallas publicadas para exportar.</p>
          ) : (
            <div className="rep-filtros">
              <label className="rep-campo">
                <span>Malla</span>
                <select
                  className="gm-input"
                  value={mallaId}
                  onChange={(e) => setMallaId(e.target.value)}
                >
                  {mallasPublicadas.map((m) => (
                    <option key={m.id_malla} value={m.id_malla}>
                      Malla del {formatearFecha(m.fecha)}
                    </option>
                  ))}
                </select>
              </label>
              <label className="rep-campo">
                <span>Bloque</span>
                <select
                  className="gm-input"
                  value={bloque}
                  onChange={(e) => setBloque(e.target.value)}
                >
                  <option value="">Todos los turnos</option>
                  <option value="primer_turno">1° turno</option>
                  <option value="segundo_turno">2° turno</option>
                  <option value="tercer_turno">3° turno</option>
                </select>
              </label>
              <div className="rep-acciones">
                {botonesDescarga('malla', exportarMalla, !mallaId)}
              </div>
            </div>
          )}
        </section>

        <section className="gm-panel rep-panel">
          <div className="gm-panel-titulo">
            <i className="bi bi-person-x"></i> Reporte de inasistencias
          </div>
          <p className="gm-muted rep-descripcion">
            Historial de ausencias registradas, filtrado por rango de fechas y estado.
            La tabla muestra lo mismo que el PDF y el Excel.
          </p>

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
              <select
                className="gm-input"
                value={estado}
                onChange={(e) => setEstado(e.target.value)}
              >
                <option value="">Todos</option>
                <option value="pendiente">Pendiente</option>
                <option value="aprobado">Aprobado</option>
                <option value="rechazado">Rechazado</option>
              </select>
            </label>
          </div>

          {rangoInvalido && (
            <p className="rep-aviso">La fecha "desde" no puede ser posterior a "hasta".</p>
          )}

          {filtrosValidos && (
            <div className="rep-vista" aria-live="polite" aria-busy={cargandoVista}>
              <p className="rep-periodo">
                <i className="bi bi-calendar-range"></i>{' '}
                Período: {formatearFecha(desde)} al {formatearFecha(hasta)}
                {estado && <span className="gm-muted"> · Estado: {ETIQUETA_ESTADO[estado]}</span>}
              </p>

              {errorVista ? (
                <p className="rep-aviso">{errorVista}</p>
              ) : cargandoVista && !vista ? (
                <div className="gm-cargando">
                  <span className="gm-spinner"></span> Cargando reporte...
                </div>
              ) : vista && (
                <>
                  <div className={`rep-resumen ${cargandoVista ? 'rep-actualizando' : ''}`}>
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
                    <div className={`rep-tabla-scroll ${cargandoVista ? 'rep-actualizando' : ''}`}>
                      <table className="gm-tabla rep-tabla">
                        <thead>
                          <tr>
                            {vista.columnas.map((c) => <th key={c} scope="col">{c}</th>)}
                          </tr>
                        </thead>
                        <tbody>
                          {vista.filas.map((fila) => (
                            <tr key={fila.id_notificacion}>
                              {vista.columnas.map((c) => (
                                <td key={c}>
                                  {c === 'Estado' ? (
                                    <span className={`gm-badge ${CLASE_ESTADO[fila[c]] ?? ''}`}>{fila[c]}</span>
                                  ) : formatearValor(fila[c])}
                                </td>
                              ))}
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

          <div className="rep-acciones">
            {botonesDescarga('inasistencias', exportarInasistencias, !filtrosValidos)}
          </div>
        </section>
      </div>
    </div>
  );
};

export default ReportesYExportacion;