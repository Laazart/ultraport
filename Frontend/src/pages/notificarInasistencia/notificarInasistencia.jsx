import { useCallback, useEffect, useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import authService from '../../services/auth';
import TextoRol from '../../components/TextoRol';
import inasistenciasService from '../../services/inasistencias';
import horarioService from '../../services/horario';
import { mensajeError } from '../../services/api';
import BotonCargando from '../../components/BotonCargando';
import ModalConfirmacion from '../../components/ModalConfirmacion';
import '../home/home.css';
import './notificarInasistencia.css';

const RUTA_HOME = '/home';
const ROLES = { ADMINISTRADOR: 1, PLANIFICADOR: 2, TRABAJADOR: 3 };
const ROLES_GESTION = [ROLES.ADMINISTRADOR, ROLES.PLANIFICADOR];

const ESTADOS = [
  { valor: 'pendiente', etiqueta: 'Pendiente' },
  { valor: 'aprobado', etiqueta: 'Aprobado' },
  { valor: 'rechazado', etiqueta: 'Rechazado' },
];

const FORM_INICIAL = { motivo: '', fecha_inicio: '', fecha_fin: '', bloques: [], adjunto: null };

// Cambios de estado que piden confirmación (RF-13).
const CONFIRMACIONES = {
  aprobado: { verbo: 'Aprobar', variante: 'aprobar' },
  rechazado: { verbo: 'Rechazar', variante: 'rechazar' },
};

const formatearFecha = (iso) => {
  if (!iso) return '—';
  const [a, m, d] = iso.slice(0, 10).split('-');
  return `${d}-${m}-${a}`;
};

const rangoFechas = (n) =>
  n.fecha_fin && n.fecha_fin !== n.fecha_inicio
    ? `${formatearFecha(n.fecha_inicio)} al ${formatearFecha(n.fecha_fin)}`
    : formatearFecha(n.fecha_inicio);

const hhmm = (hora) => (hora ? hora.slice(0, 5) : '');

const horarioBloque = (b) =>
  `${hhmm(b.hora_inicio)} – ${hhmm(b.hora_termino)}${b.hora_termino <= b.hora_inicio ? ' (+1 día)' : ''}`;

// "1°, 3°" o "Todo el día" (aviso sin turnos, como los antiguos).
const textoTurnos = (a) =>
  a.todo_el_dia || !a.turnos?.length
    ? 'Todo el día'
    : a.turnos.map((t) => `${t.orden_secuencia}°`).join(', ');

const BadgeEstado = ({ estado }) => (
  <span className={`ina-badge ina-badge-${estado}`}>
    {ESTADOS.find((e) => e.valor === estado)?.etiqueta || estado}
  </span>
);

const LinkAdjunto = ({ url }) =>
  url ? (
    <a href={url} target="_blank" rel="noopener noreferrer" className="ina-link">
      <i className="bi bi-paperclip"></i> Ver
    </a>
  ) : (
    <span className="ina-muted">—</span>
  );

const VistaTrabajador = () => {
  const [form, setForm] = useState(FORM_INICIAL);
  const [inputKey, setInputKey] = useState(0);
  const [avisos, setAvisos] = useState([]);
  const [enviando, setEnviando] = useState(false);
  const [error, setError] = useState('');
  const [mensaje, setMensaje] = useState('');
  const [bloques, setBloques] = useState([]);
  const [errorBloques, setErrorBloques] = useState('');

  useEffect(() => {
    horarioService
      .listarBloques()
      .then(setBloques)
      .catch(() => setErrorBloques('No se pudieron cargar los turnos; el aviso se enviará por todo el día.'));
  }, []);

  const toggleBloque = (id) =>
    setForm((f) => ({
      ...f,
      bloques: f.bloques.includes(id) ? f.bloques.filter((b) => b !== id) : [...f.bloques, id],
    }));

  const cargar = useCallback(async () => {
    try {
      setAvisos(await inasistenciasService.listarMios());
    } catch (err) {
      setError(mensajeError(err, 'No se pudieron cargar tus avisos.'));
    }
  }, []);

  useEffect(() => {
    cargar();
  }, [cargar]);

  const handleChange = (e) => {
    const { name, value, files } = e.target;
    setForm((f) => ({ ...f, [name]: files ? files[0] || null : value }));
  };

  const handleSubmit = async (e) => {
    e.preventDefault();
    setError('');
    setMensaje('');

    if (!form.motivo.trim() || !form.fecha_inicio || !form.adjunto) {
      setError('Completa el motivo, la fecha de inicio y adjunta un respaldo (JPG, PNG o PDF).');
      return;
    }
    if (form.fecha_fin && form.fecha_fin < form.fecha_inicio) {
      setError('La fecha de término no puede ser anterior a la de inicio.');
      return;
    }

    setEnviando(true);
    try {
      await inasistenciasService.crear(form);
      setMensaje('Aviso enviado. Quedó en estado pendiente de revisión.');
      setForm(FORM_INICIAL);
      setInputKey((k) => k + 1);
      cargar();
    } catch (err) {
      setError(mensajeError(err, 'No se pudo enviar el aviso.'));
    } finally {
      setEnviando(false);
    }
  };

  return (
    <div className="ina-layout">
      <form className="ina-panel" onSubmit={handleSubmit}>
        <h2 className="ina-panel-titulo">Nuevo aviso</h2>

        {error && <div className="alert alert-danger p-2">{error}</div>}
        {mensaje && <div className="alert alert-success p-2">{mensaje}</div>}

        <label className="ina-label" htmlFor="motivo">Motivo *</label>
        <textarea
          id="motivo"
          name="motivo"
          className="form-control ina-input"
          rows={3}
          maxLength={255}
          placeholder="Ej: licencia médica, trámite personal..."
          value={form.motivo}
          onChange={handleChange}
          disabled={enviando}
          required
        />

        <div className="ina-fila">
          <div>
            <label className="ina-label" htmlFor="fecha_inicio">Fecha inicio *</label>
            <input
              id="fecha_inicio"
              name="fecha_inicio"
              type="date"
              className="form-control ina-input"
              value={form.fecha_inicio}
              onChange={handleChange}
              disabled={enviando}
              required
            />
          </div>
          <div>
            <label className="ina-label" htmlFor="fecha_fin">Fecha término</label>
            <input
              id="fecha_fin"
              name="fecha_fin"
              type="date"
              className="form-control ina-input"
              min={form.fecha_inicio || undefined}
              value={form.fecha_fin}
              onChange={handleChange}
              disabled={enviando}
            />
          </div>
        </div>

        <fieldset className="ina-turnos">
          <legend className="ina-label">Turnos que no trabajarás</legend>
          {bloques.length > 0 ? (
            <div className="ina-turnos-opciones">
              {bloques.map((b) => (
                <label key={b.id_bloque} className="ina-turno-opcion">
                  <input
                    type="checkbox"
                    checked={form.bloques.includes(b.id_bloque)}
                    onChange={() => toggleBloque(b.id_bloque)}
                    disabled={enviando}
                  />
                  <span>
                    <strong>{b.orden_secuencia}° turno</strong> · {horarioBloque(b)}
                  </span>
                </label>
              ))}
            </div>
          ) : (
            !errorBloques && <p className="ina-muted">Cargando turnos...</p>
          )}
          {errorBloques && <p className="ina-muted">{errorBloques}</p>}
          <p className="ina-ayuda">
            <i className="bi bi-info-circle"></i> Si no marcas ninguno, el aviso es por todo el día.
          </p>
          <p className="ina-ayuda">
            <i className="bi bi-moon"></i> El 3° turno pertenece al día en que empieza (23:00). Si
            tampoco puedes trabajar el turno nocturno de la noche anterior, incluye ese día y marca
            el 3° turno.
          </p>
        </fieldset>

        <label className="ina-label" htmlFor="adjunto">Respaldo * (JPG, PNG o PDF, máx. 5 MB)</label>
        <input
          key={inputKey}
          id="adjunto"
          name="adjunto"
          type="file"
          accept=".jpg,.jpeg,.png,.pdf"
          className="form-control ina-input"
          onChange={handleChange}
          disabled={enviando}
          required
        />

        <BotonCargando type="submit" className="ina-btn" cargando={enviando} textoCargando="Enviando...">
          Enviar aviso
        </BotonCargando>
      </form>

      <div className="ina-panel">
        <h2 className="ina-panel-titulo">Mis avisos</h2>
        {avisos.length === 0 ? (
          <p className="ina-muted">Aún no has registrado avisos.</p>
        ) : (
          <ul className="ina-lista">
            {avisos.map((a) => (
              <li key={a.id_notificacion} className="ina-item">
                <div className="ina-item-top">
                  <span className="ina-fechas">{rangoFechas(a)}</span>
                  <BadgeEstado estado={a.estado} />
                </div>
                <div className="ina-turnos-aviso">
                  <i className="bi bi-clock"></i> {a.todo_el_dia ? '' : 'Turnos: '}
                  {textoTurnos(a)}
                </div>
                <div className="ina-motivo">{a.motivo}</div>
                <div className="ina-item-pie">
                  <span>Enviado {formatearFecha(a.fecha_registro)}</span>
                  <LinkAdjunto url={a.url_adjunto} />
                </div>
              </li>
            ))}
          </ul>
        )}
      </div>
    </div>
  );
};

// Turnos en que el trabajador ya estaba asignado al aprobar su aviso.
const PanelConflictos = ({ resultado, puedePlanificar, onCerrar }) => {
  const { aviso, conflictos } = resultado;
  return (
    <div className="ina-conflictos" role="alert">
      <div className="ina-conflictos-cabecera">
        <strong>
          <i className="bi bi-exclamation-triangle"></i> {aviso.usuario.nombres} {aviso.usuario.apellidos}{' '}
          ya está asignado en {conflictos.length} turno(s) que cubre el aviso aprobado
        </strong>
        <button type="button" className="ina-conflictos-cerrar" onClick={onCerrar} aria-label="Cerrar">
          <i className="bi bi-x-lg"></i>
        </button>
      </div>
      <p className="ina-muted">
        La aprobación quedó registrada. Reemplázalo en la malla para cubrir esos turnos.
      </p>
      <ul className="ina-conflictos-lista">
        {conflictos.map((c) => {
          const texto = `${formatearFecha(c.fecha)} · ${c.turno} (${c.horario}) · ${c.faena ? `${c.faena} · ` : ''}${c.area && c.area !== c.faena ? `${c.area} · ` : ''}${c.puesto}`;
          return (
            <li key={c.id_asignacion}>
              <span className={`ina-badge ina-badge-malla-${c.estado_malla}`}>
                {c.estado_malla === 'publicada' ? 'Publicada' : 'Borrador'}
              </span>
              {puedePlanificar ? (
                <Link to={`/malla/gestion?fecha=${c.fecha}&turno=${c.orden_turno}`} className="ina-link">
                  {texto} <i className="bi bi-box-arrow-up-right"></i>
                </Link>
              ) : (
                <span>{texto}</span>
              )}
            </li>
          );
        })}
      </ul>
      {!puedePlanificar && (
        <p className="ina-muted">Pide al encargado de planificación que haga el reemplazo.</p>
      )}
    </div>
  );
};

const VistaEncargado = ({ puedePlanificar }) => {
  const [filtro, setFiltro] = useState('pendiente');
  const [avisos, setAvisos] = useState([]);
  const [cargando, setCargando] = useState(true);
  const [actualizando, setActualizando] = useState(null);
  // Cambio pendiente de confirmar: { aviso, estado } o null.
  const [porConfirmar, setPorConfirmar] = useState(null);
  const [error, setError] = useState('');
  // Último aviso aprobado con conflictos: { aviso, conflictos } o null.
  const [conflictos, setConflictos] = useState(null);

  const cargar = useCallback(async () => {
    setCargando(true);
    setError('');
    try {
      setAvisos(await inasistenciasService.listar(filtro));
    } catch (err) {
      setError(mensajeError(err, 'No se pudieron cargar los avisos.'));
    } finally {
      setCargando(false);
    }
  }, [filtro]);

  useEffect(() => {
    cargar();
  }, [cargar]);

  const handleEstado = async (aviso, estado) => {
    if (estado === aviso.estado) return;
    setActualizando({ id: aviso.id_notificacion, estado });
    setError('');
    setConflictos(null);
    try {
      const { conflictos: lista = [], ...actualizado } = await inasistenciasService.cambiarEstado(
        aviso.id_notificacion,
        estado,
      );
      if (lista.length > 0) setConflictos({ aviso: actualizado, conflictos: lista });
      setAvisos((lista) =>
        lista
          .map((a) => (a.id_notificacion === actualizado.id_notificacion ? actualizado : a))
          .filter((a) => !filtro || a.estado === filtro),
      );
    } catch (err) {
      setError(mensajeError(err, 'No se pudo actualizar el estado.'));
    } finally {
      setActualizando(null);
    }
  };

  const pedirConfirmacion = (aviso, estado) => {
    if (estado === aviso.estado) return;
    setPorConfirmar({ aviso, estado });
  };

  const cancelarConfirmacion = useCallback(() => setPorConfirmar(null), []);

  const confirmarCambio = async () => {
    await handleEstado(porConfirmar.aviso, porConfirmar.estado);
    setPorConfirmar(null);
  };

  const confirmacion = porConfirmar && CONFIRMACIONES[porConfirmar.estado];

  return (
    <div className="ina-panel">
      <ModalConfirmacion
        abierto={Boolean(porConfirmar)}
        variante={confirmacion?.variante}
        titulo={
          porConfirmar &&
          `¿${confirmacion.verbo} el aviso de ${porConfirmar.aviso.usuario.nombres} ${porConfirmar.aviso.usuario.apellidos} del ${rangoFechas(porConfirmar.aviso)} (${textoTurnos(porConfirmar.aviso).toLowerCase()})?`
        }
        mensaje={porConfirmar && `Motivo: ${porConfirmar.aviso.motivo}`}
        textoConfirmar="Confirmar"
        cargando={Boolean(porConfirmar) && actualizando?.id === porConfirmar.aviso.id_notificacion}
        onConfirmar={confirmarCambio}
        onCancelar={cancelarConfirmacion}
      />

      <div className="ina-filtros">
        {[{ valor: '', etiqueta: 'Todos' }, ...ESTADOS].map((e) => (
          <button
            key={e.valor || 'todos'}
            type="button"
            className={`ina-chip ${filtro === e.valor ? 'activo' : ''}`}
            onClick={() => setFiltro(e.valor)}
          >
            {e.etiqueta}
          </button>
        ))}
      </div>

      {error && <div className="alert alert-danger p-2">{error}</div>}
      {conflictos && (
        <PanelConflictos
          resultado={conflictos}
          puedePlanificar={puedePlanificar}
          onCerrar={() => setConflictos(null)}
        />
      )}

      {cargando ? (
        <p className="ina-muted">Cargando...</p>
      ) : avisos.length === 0 ? (
        <p className="ina-muted">No hay avisos en esta categoría.</p>
      ) : (
        <div className="table-responsive">
          <table className="ina-tabla">
            <thead>
              <tr>
                <th>Trabajador</th>
                <th>Fechas</th>
                <th>Turnos</th>
                <th>Motivo</th>
                <th>Respaldo</th>
                <th>Enviado</th>
                <th>Estado</th>
                <th>Acciones</th>
              </tr>
            </thead>
            <tbody>
              {avisos.map((a) => (
                <tr key={a.id_notificacion}>
                  <td>
                    <div>{a.usuario.nombres} {a.usuario.apellidos}</div>
                    <div className="ina-muted">{a.usuario.rut}</div>
                    {a.usuario.telefono && (
                      <div className="ina-muted">
                        <i className="bi bi-telephone"></i> {a.usuario.telefono}
                      </div>
                    )}
                  </td>
                  <td className="ina-nowrap">{rangoFechas(a)}</td>
                  <td className="ina-nowrap">{textoTurnos(a)}</td>
                  <td className="ina-motivo">{a.motivo}</td>
                  <td><LinkAdjunto url={a.url_adjunto} /></td>
                  <td className="ina-nowrap">{formatearFecha(a.fecha_registro)}</td>
                  <td><BadgeEstado estado={a.estado} /></td>
                  <td>
                    <div className="ina-acciones">
                      <BotonCargando
                        className="ina-accion aprobar"
                        cargando={actualizando?.id === a.id_notificacion && actualizando.estado === 'aprobado'}
                        disabled={actualizando?.id === a.id_notificacion || a.estado === 'aprobado'}
                        textoCargando={null}
                        onClick={() => pedirConfirmacion(a, 'aprobado')}
                        title="Aprobar"
                      >
                        <i className="bi bi-check-lg"></i>
                      </BotonCargando>
                      <BotonCargando
                        className="ina-accion rechazar"
                        cargando={actualizando?.id === a.id_notificacion && actualizando.estado === 'rechazado'}
                        disabled={actualizando?.id === a.id_notificacion || a.estado === 'rechazado'}
                        textoCargando={null}
                        onClick={() => pedirConfirmacion(a, 'rechazado')}
                        title="Rechazar"
                      >
                        <i className="bi bi-x-lg"></i>
                      </BotonCargando>
                      <BotonCargando
                        className="ina-accion"
                        cargando={actualizando?.id === a.id_notificacion && actualizando.estado === 'pendiente'}
                        disabled={actualizando?.id === a.id_notificacion || a.estado === 'pendiente'}
                        textoCargando={null}
                        onClick={() => handleEstado(a, 'pendiente')}
                        title="Volver a pendiente"
                      >
                        <i className="bi bi-arrow-counterclockwise"></i>
                      </BotonCargando>
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
};

const NotificarInasistencia = () => {
  const [usuario, setUsuario] = useState(null);
  const navigate = useNavigate();

  useEffect(() => {
    const currentUser = authService.getCurrentUser();
    if (currentUser) {
      setUsuario(currentUser);
    } else {
      navigate('/login');
    }
  }, [navigate]);

  const handleLogout = async () => {
    await authService.logout();
    navigate('/login');
  };

  const handleVolver = () => {
    navigate(RUTA_HOME);
  };

  const esEncargado = ROLES_GESTION.includes(usuario?.id_rol);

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
        <button onClick={handleVolver} className="up-back">
          <i className="bi bi-arrow-left"></i>
          Volver
        </button>
      </div>

      <div className="up-hero">
        <h1>{esEncargado ? 'Gestión de Avisos de Inasistencia' : 'Notificar Inasistencia'}</h1>
        <p>
          {esEncargado
            ? 'Revisa los avisos enviados y apruébalos o recházalos'
            : 'Informa tu no disponibilidad y revisa el estado de tus avisos'}
        </p>
      </div>

      {usuario &&
        (esEncargado ? (
          <VistaEncargado puedePlanificar={usuario.id_rol === ROLES.PLANIFICADOR} />
        ) : (
          <VistaTrabajador />
        ))}
    </div>
  );
};

export default NotificarInasistencia;
