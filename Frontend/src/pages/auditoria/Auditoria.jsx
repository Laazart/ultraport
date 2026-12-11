import { useEffect, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import authService from '../../services/auth';
import auditoriaService from '../../services/auditoria';
import userService from '../../services/userService';
import { mensajeError } from '../../services/api';
import '../gestionDeUsuarios/GestionDeUsuarios.css';
import './Auditoria.css';
import BotonTema from '../../components/tema/BotonTema';

const RUTA_HOME = '/home';
const ROLES_AUDITORIA = [1, 2]; // Administrador, Encargado de Planificación
const ESPERA_BUSQUEDA_MS = 300;
const FILTROS_INICIALES = { desde: '', hasta: '', accion: '', actor: null };

// Nombres legibles para las claves más comunes del detalle.
const ETIQUETAS_DETALLE = {
  via: 'Vía',
  campos: 'Campos',
  de: 'De',
  a: 'A',
  fecha: 'Fecha',
  turnos: 'Turnos',
  plantilla: 'Plantilla',
  origen: 'Origen',
  malla_origen: 'Malla de origen',
  fecha_origen: 'Copiada del día',
  faenas: 'Faenas',
  asignados: 'Asignados',
  asignaciones_confirmadas: 'Confirmadas',
  usuario: 'Trabajador',
  trabajador: 'Trabajador',
  usuario_anterior: 'Trabajador anterior',
  usuario_nuevo: 'Trabajador nuevo',
  turno: 'Turno',
  turno_origen: 'Turno origen',
  turno_destino: 'Turno destino',
  malla: 'Malla',
  modo: 'Modo',
  rol: 'Rol',
  contrato: 'Contrato',
  estado: 'Estado',
  fecha_inicio: 'Desde',
  fecha_fin: 'Hasta',
  advertencias: 'Advertencias',
  puestos: 'Puestos',
  licencias: 'Licencias',
  maquinarias: 'Máquinas',
  agregados: 'agregados',
  editados: 'editados',
  quitados: 'quitados',
};

// Valores con código interno que se muestran con texto legible.
const VALORES_LEGIBLES = {
  en_blanco: 'En blanco',
  copia: 'Copia de otro día',
  plantilla: 'Plantilla',
};

const formatearValor = (valor) => {
  if (typeof valor === 'string' && VALORES_LEGIBLES[valor]) return VALORES_LEGIBLES[valor];
  if (valor === null || valor === undefined || valor === '') return '—';
  if (typeof valor === 'boolean') return valor ? 'Sí' : 'No';
  if (Array.isArray(valor)) return valor.length ? valor.join(', ') : '—';
  if (typeof valor === 'object') {
    const partes = Object.entries(valor)
      .filter(([, v]) => !(Array.isArray(v) && v.length === 0))
      .map(([k, v]) => `${ETIQUETAS_DETALLE[k] ?? k}: ${formatearValor(v)}`);
    return partes.length ? partes.join('; ') : 'sin cambios';
  }
  return String(valor);
};

const detalleLegible = (detalle) =>
  Object.entries(detalle || {})
    .filter(([, v]) => v !== null && v !== undefined)
    .map(([clave, valor]) => ({ clave, etiqueta: ETIQUETAS_DETALLE[clave] ?? clave, texto: formatearValor(valor) }));

const formatoFechaHora = (iso) =>
  new Date(iso).toLocaleString('es-CL', {
    year: 'numeric', month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit',
  });

const Auditoria = () => {
  const [usuario] = useState(() => authService.getCurrentUser());
  const navigate = useNavigate();
  const autorizado = Boolean(usuario) && ROLES_AUDITORIA.includes(Number(usuario.id_rol));

  const [registros, setRegistros] = useState([]);
  const [total, setTotal] = useState(0);
  const [totalPaginas, setTotalPaginas] = useState(1);
  const [pagina, setPagina] = useState(1);
  const [cargando, setCargando] = useState(true);
  const [error, setError] = useState('');

  const [catalogo, setCatalogo] = useState({ acciones: [], entidades: [] });
  const [filtros, setFiltros] = useState(FILTROS_INICIALES);

  // Buscador de actor: `busquedaActor` es lo que se escribe; las sugerencias
  // se piden con una pequeña espera.
  const [busquedaActor, setBusquedaActor] = useState('');
  const [sugerencias, setSugerencias] = useState([]);

  useEffect(() => {
    if (!usuario) navigate('/login');
    else if (!autorizado) navigate(RUTA_HOME);
  }, [usuario, autorizado, navigate]);

  useEffect(() => {
    if (!autorizado) return;
    const cargarCatalogo = async () => {
      try {
        setCatalogo(await auditoriaService.catalogo());
      } catch (err) {
        setError(mensajeError(err, 'No se pudo cargar el catálogo de acciones.'));
      }
    };
    cargarCatalogo();
  }, [autorizado]);

  useEffect(() => {
    if (!autorizado) return undefined;
    // Si llega una respuesta de una página o filtro anterior, se descarta.
    let vigente = true;
    const cargar = async () => {
      setCargando(true);
      setError('');
      try {
        const data = await auditoriaService.listar({
          pagina,
          desde: filtros.desde,
          hasta: filtros.hasta,
          accion: filtros.accion,
          actor: filtros.actor?.id,
        });
        if (!vigente) return;
        setRegistros(data.results);
        setTotal(data.count);
        setTotalPaginas(data.total_paginas);
      } catch (err) {
        if (!vigente) return;
        if (err.response?.status === 404 && pagina > 1) {
          setPagina(1);
          return;
        }
        setError(mensajeError(err, 'No se pudo cargar el registro de auditoría.'));
        setRegistros([]);
        setTotal(0);
      } finally {
        if (vigente) setCargando(false);
      }
    };
    cargar();
    return () => {
      vigente = false;
    };
  }, [autorizado, pagina, filtros]);

  useEffect(() => {
    const termino = busquedaActor.trim();
    if (!termino) return undefined;
    let vigente = true;
    const id = setTimeout(async () => {
      try {
        const data = await userService.getUsuarios({ busqueda: termino });
        if (vigente) setSugerencias(data.results.slice(0, 6));
      } catch {
        if (vigente) setSugerencias([]);
      }
    }, ESPERA_BUSQUEDA_MS);
    return () => {
      vigente = false;
      clearTimeout(id);
    };
  }, [busquedaActor]);

  const cambiarFiltro = (campo, valor) => {
    setFiltros((f) => ({ ...f, [campo]: valor }));
    setPagina(1);
  };

  const elegirActor = (u) => {
    cambiarFiltro('actor', { id: u.id_usuario, nombre: `${u.nombres} ${u.apellidos}` });
    setBusquedaActor('');
    setSugerencias([]);
  };

  const limpiarFiltros = () => {
    setFiltros(FILTROS_INICIALES);
    setBusquedaActor('');
    setSugerencias([]);
    setPagina(1);
  };

  const hayFiltros = Boolean(filtros.desde || filtros.hasta || filtros.accion || filtros.actor);

  const handleLogout = async () => {
    await authService.logout();
    navigate('/login');
  };

  if (!autorizado) return null;

  return (
    <div className="up-shell">
      <div className="up-topbar">
        <div className="up-brand">
          <img src="/logo/logo-ultraport-color.svg" alt="Ultraport" className="up-logo" />
          <span className="sub">Panel de Turnos{usuario?.rol ? `: ${usuario.rol}` : ''}</span>
        </div>
        <div className="up-user">
          <div className="who">
            <div className="name">{usuario.nombres} {usuario.apellidos}</div>
            <div className="rol">{usuario.rut}</div>
          </div>
          <BotonTema />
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

      <div className="up-hero mb-4">
        <h1>Auditoría</h1>
        <p>Quién hizo qué y cuándo en el sistema</p>
      </div>

      <div className="up-dashboard-container">
        <div className="aud-filtros mb-4">
          <div>
            <label className="aud-label" htmlFor="aud-desde">Desde</label>
            <input
              id="aud-desde"
              type="date"
              className="form-control up-input"
              value={filtros.desde}
              max={filtros.hasta || undefined}
              onChange={(e) => cambiarFiltro('desde', e.target.value)}
            />
          </div>
          <div>
            <label className="aud-label" htmlFor="aud-hasta">Hasta</label>
            <input
              id="aud-hasta"
              type="date"
              className="form-control up-input"
              value={filtros.hasta}
              min={filtros.desde || undefined}
              onChange={(e) => cambiarFiltro('hasta', e.target.value)}
            />
          </div>
          <div>
            <label className="aud-label" htmlFor="aud-accion">Acción</label>
            <select
              id="aud-accion"
              className="form-select up-input"
              value={filtros.accion}
              onChange={(e) => cambiarFiltro('accion', e.target.value)}
            >
              <option value="">Todas</option>
              {catalogo.entidades.map((ent) => (
                <optgroup key={ent.valor} label={ent.etiqueta}>
                  <option value={ent.valor}>Todas las de {ent.etiqueta.toLowerCase()}</option>
                  {catalogo.acciones
                    .filter((a) => a.valor.startsWith(`${ent.valor}.`))
                    .map((a) => (
                      <option key={a.valor} value={a.valor}>{a.etiqueta}</option>
                    ))}
                </optgroup>
              ))}
            </select>
          </div>
          <div className="aud-actor">
            <label className="aud-label" htmlFor="aud-actor">Actor</label>
            {filtros.actor ? (
              <div className="aud-chip">
                <span>{filtros.actor.nombre}</span>
                <button type="button" onClick={() => cambiarFiltro('actor', null)} title="Quitar filtro de actor">
                  <i className="bi bi-x-lg"></i>
                </button>
              </div>
            ) : (
              <>
                <input
                  id="aud-actor"
                  type="text"
                  className="form-control up-input"
                  placeholder="Buscar por nombre o RUT..."
                  value={busquedaActor}
                  onChange={(e) => {
                    setBusquedaActor(e.target.value);
                    if (!e.target.value.trim()) setSugerencias([]);
                  }}
                  autoComplete="off"
                />
                {busquedaActor.trim() && sugerencias.length > 0 && (
                  <ul className="aud-sugerencias">
                    {sugerencias.map((u) => (
                      <li key={u.id_usuario}>
                        <button type="button" onClick={() => elegirActor(u)}>
                          {u.nombres} {u.apellidos} <span className="text-muted">· {u.rut}</span>
                        </button>
                      </li>
                    ))}
                  </ul>
                )}
              </>
            )}
          </div>
          <div className="aud-limpiar">
            <button type="button" className="btn-secondary" onClick={limpiarFiltros} disabled={!hayFiltros}>
              <i className="bi bi-x-circle"></i> Limpiar
            </button>
          </div>
        </div>

        {error && (
          <div className="alert alert-danger" style={{backgroundColor: 'rgba(226, 87, 76, 0.1)', color: '#F2867D', border: '1px solid #E2574C'}}>
            {error}
          </div>
        )}

        <div className="up-table-wrapper">
          <table className="table up-table align-middle mb-0">
            <thead>
              <tr>
                <th>Fecha</th>
                <th>Actor</th>
                <th>Acción</th>
                <th>Entidad</th>
                <th>Detalle</th>
              </tr>
            </thead>
            <tbody>
              {cargando ? (
                <tr><td colSpan="5" className="text-center py-4 text-light">Cargando registro...</td></tr>
              ) : registros.length === 0 ? (
                <tr>
                  <td colSpan="5" className="text-center py-4 text-muted">
                    {hayFiltros ? 'No hay registros con esos filtros.' : 'Aún no hay acciones registradas.'}
                  </td>
                </tr>
              ) : (
                registros.map((r) => (
                  <tr key={r.id_registro}>
                    <td className="text-light text-nowrap">{formatoFechaHora(r.fecha)}</td>
                    <td>
                      {r.actor ? (
                        <>
                          <div className="text-light">{r.actor.nombre}</div>
                          <div className="aud-secundario">{r.actor.rol}</div>
                        </>
                      ) : (
                        <span className="text-muted">Sistema</span>
                      )}
                    </td>
                    <td className="text-light">{r.accion_etiqueta}</td>
                    <td className="text-nowrap">
                      {r.entidad_etiqueta}
                      {r.id_entidad != null && <span className="aud-secundario"> #{r.id_entidad}</span>}
                    </td>
                    <td className="aud-detalle">
                      {detalleLegible(r.detalle).map((d) => (
                        <div key={d.clave}>
                          <span className="aud-secundario">{d.etiqueta}:</span> {d.texto}
                        </div>
                      ))}
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>

        {total > 0 && (
          <div className="d-flex justify-content-between align-items-center flex-wrap gap-3 mt-3 text-light">
            <span className="text-muted">
              {total} {total === 1 ? 'registro' : 'registros'}
            </span>
            <div className="d-flex align-items-center gap-3">
              <button
                type="button"
                className="btn-secondary"
                onClick={() => setPagina((p) => p - 1)}
                disabled={cargando || pagina <= 1}
              >
                <i className="bi bi-chevron-left"></i> Anterior
              </button>
              <span aria-live="polite">Página {pagina} de {totalPaginas}</span>
              <button
                type="button"
                className="btn-secondary"
                onClick={() => setPagina((p) => p + 1)}
                disabled={cargando || pagina >= totalPaginas}
              >
                Siguiente <i className="bi bi-chevron-right"></i>
              </button>
            </div>
          </div>
        )}
      </div>
    </div>
  );
};

export default Auditoria;
