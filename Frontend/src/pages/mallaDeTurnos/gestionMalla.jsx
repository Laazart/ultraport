import { useEffect, useEffectEvent, useRef, useState } from 'react';
import { Link, useNavigate, useSearchParams } from 'react-router-dom';
import authService from '../../services/auth';
import TextoRol from '../../components/TextoRol';
import horarioService from '../../services/horario';
import { mensajeError } from '../../services/api';
import BotonCargando from '../../components/BotonCargando';
import { catalogoService } from '../../services/userService';
import FaenaMalla, { EdicionPuesto, NuevaFaena } from './FaenaMalla';
import CopiarFaenas from './CopiarFaenas';
import '../home/home.css';
import './gestionMalla.css';

const RUTA_HOME = '/home';
const RUTA_AVISOS = '/notificaciones';
// Roles que revisan avisos de inasistencia (Administrador y Encargado de Planificación).
const ROLES_GESTION_AVISOS = [1, 2];
const FECHA_ISO = /^\d{4}-\d{2}-\d{2}$/;
const TURNO_POR_DEFECTO = 1;
// La franja de "Mallas existentes" muestra desde N días antes de hoy en adelante.
const DIAS_ATRAS_FRANJA = 2;
const DIAS_SEMANA = ['Dom', 'Lun', 'Mar', 'Mié', 'Jue', 'Vie', 'Sáb'];

const ETIQUETAS_ESTADO = {
  borrador: 'Borrador',
  publicada: 'Publicada',
  confirmado: 'Confirmado',
  rechazado: 'Rechazado',
  reemplazado: 'Reemplazado',
};

const agruparPor = (lista, clave) =>
  lista.reduce((acc, item) => {
    const k = clave(item);
    (acc[k] ||= []).push(item);
    return acc;
  }, {});

const formatearFecha = (iso) => {
  const [a, m, d] = iso.split('-');
  return `${d}-${m}-${a}`;
};

const aIso = (d) =>
  `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;

const desdeIso = (iso) => {
  const [a, m, d] = iso.split('-').map(Number);
  return new Date(a, m - 1, d);
};

// Fecha local (no UTC) para que "hoy" no se corra de día en la tarde-noche.
const hoyIso = () => aIso(new Date());

const sumarDias = (iso, n) => {
  const d = desdeIso(iso);
  d.setDate(d.getDate() + n);
  return aIso(d);
};

const diaSemana = (iso) => DIAS_SEMANA[desdeIso(iso).getDay()];

const ordenarPorFecha = (lista) => [...lista].sort((a, b) => a.fecha.localeCompare(b.fecha));

const hhmm = (hora) => (hora ? hora.slice(0, 5) : '');

// Horario del bloque según el API (cruza medianoche si termina antes de empezar).
const horarioBloque = (bloque) => {
  if (!bloque) return '';
  const cruza = bloque.hora_termino <= bloque.hora_inicio;
  return `${hhmm(bloque.hora_inicio)} – ${hhmm(bloque.hora_termino)}${cruza ? ' (+1 día)' : ''}`;
};

const nombreTurno = (bloque) => `${bloque.orden_secuencia}° turno`;

const estadoCupos = (asignados, cupos) => {
  if (asignados > cupos) return 'excedido';
  if (asignados === cupos) return 'completo';
  return '';
};

const bloqueInicialDe = (m) => {
  const con = m.turnos.find((t) => t.asignaciones.length < t.cupos);
  return (con ?? m.turnos[0])?.bloque.nombre_bloque ?? 'primer_turno';
};

// Turnos conocidos: el catálogo (incluye los que aún no tienen puestos) o, si
// todavía no carga, los que aparecen en la malla.
const bloquesConocidos = (m, catalogo) =>
  catalogo.length > 0 ? catalogo : m.turnos.map((t) => t.bloque);

// Pestaña (nombre_bloque) del turno N, aunque no tenga puestos; null si no existe.
const bloquePorOrden = (m, orden, catalogo) =>
  bloquesConocidos(m, catalogo).find((b) => b.orden_secuencia === orden)?.nombre_bloque ?? null;

const ordenDeBloque = (m, nombreBloque, catalogo) =>
  bloquesConocidos(m, catalogo).find((b) => b.nombre_bloque === nombreBloque)?.orden_secuencia ?? null;

// ?turno=N válido (entero positivo) o null.
const leerTurno = (valor) => {
  const n = Number(valor);
  return Number.isInteger(n) && n > 0 ? n : null;
};

const EstadoBadge = ({ estado }) => (
  <span className={`gm-badge gm-badge-${estado}`}>{ETIQUETAS_ESTADO[estado] ?? estado}</span>
);

const EstadoVacio = ({ icono, texto }) => (
  <div className="gm-vacio-bloque">
    <i className={`bi ${icono}`}></i>
    <p>{texto}</p>
  </div>
);

// Los cupos son referencia: se muestra "x / y" y un aviso si se exceden.
const Cupos = ({ asignados, cupos, sufijo = '' }) => {
  const estado = estadoCupos(asignados, cupos);
  return (
    <span
      className={`gm-cupos ${estado}`}
      title={estado === 'excedido' ? 'Supera los cupos de referencia' : undefined}
    >
      {estado === 'excedido' && <i className="bi bi-exclamation-triangle"></i>}
      {asignados} / {cupos}
      {sufijo}
    </span>
  );
};

const GestionMalla = () => {
  const [usuario, setUsuario] = useState(null);
  const [mallas, setMallas] = useState([]);
  const [cargandoMallas, setCargandoMallas] = useState(true);
  const [malla, setMalla] = useState(null);
  const [fecha, setFecha] = useState('');
  // Turno (orden_secuencia) que se abre al iniciar la malla; viene del enlace ?turno=N.
  const [turnoNuevo, setTurnoNuevo] = useState(TURNO_POR_DEFECTO);
  const [bloquesCatalogo, setBloquesCatalogo] = useState([]);
  // Copia del catálogo para abrir un ?turno=N tras una carga asíncrona (sin
  // depender del render en que se creó la función).
  const catalogoRef = useRef([]);
  // Catálogos para agregar puestos a las faenas.
  const [puestos, setPuestos] = useState([]);
  const [maquinarias, setMaquinarias] = useState([]);
  const [error, setError] = useState('');
  const [aviso, setAviso] = useState('');
  const [cargando, setCargando] = useState(false);
  // Qué botón disparó la operación en curso, para mostrar su spinner.
  const [accion, setAccion] = useState(null);
  const [bloqueActivo, setBloqueActivo] = useState('primer_turno');
  const [turnoSeleccionado, setTurnoSeleccionado] = useState(null);
  const [candidatos, setCandidatos] = useState([]);
  const [cargandoCandidatos, setCargandoCandidatos] = useState(false);
  // Asignación que se está moviendo: { id, destino }.
  const [moviendo, setMoviendo] = useState(null);
  // "Ver otra fecha": fecha elegida y resultado de la búsqueda.
  const [fechaBuscada, setFechaBuscada] = useState('');
  const [sinMallaBuscada, setSinMallaBuscada] = useState(false);
  const [buscandoFecha, setBuscandoFecha] = useState(false);
  // Franja con scroll: si se puede desplazar hacia cada lado.
  const [desplazable, setDesplazable] = useState({ izq: false, der: false });
  const franjaRef = useRef(null);
  const hoy = hoyIso();
  const inicioFranja = sumarDias(hoy, -DIAS_ATRAS_FRANJA);
  const [searchParams, setSearchParams] = useSearchParams();
  const navigate = useNavigate();

  const ejecutar = async (fn, clave = null) => {
    setError('');
    setCargando(true);
    setAccion(clave);
    try {
      await fn();
    } catch (err) {
      setError(mensajeError(err));
    } finally {
      setCargando(false);
      setAccion(null);
    }
  };

  // Refleja la malla y el turno abiertos en la URL (?fecha=...&turno=N).
  const sincronizarUrl = (fechaMalla, orden) => {
    const turno = orden ? String(orden) : null;
    if (searchParams.get('fecha') === fechaMalla && searchParams.get('turno') === turno) return;
    setSearchParams(turno ? { fecha: fechaMalla, turno } : { fecha: fechaMalla }, { replace: true });
  };

  // orden: turno a abrir (1, 2, 3). Sin orden, el primer bloque con cupos libres.
  const abrirMalla = (m, orden = null) => {
    const catalogo = catalogoRef.current;
    const bloque = (orden && bloquePorOrden(m, orden, catalogo)) || bloqueInicialDe(m);
    setMalla(m);
    setAviso('');
    setBloqueActivo(bloque);
    setTurnoSeleccionado(null);
    setCandidatos([]);
    setMoviendo(null);
    setMallas((prev) => prev.map((x) => (x.id_malla === m.id_malla ? { ...x, estado: m.estado } : x)));
    sincronizarUrl(m.fecha, ordenDeBloque(m, bloque, catalogo));
  };

  const cambiarBloque = (b) => {
    setBloqueActivo(b.nombre_bloque);
    sincronizarUrl(malla.fecha, b.orden_secuencia);
  };

  const seleccionarMalla = (id, orden = null) =>
    ejecutar(async () => abrirMalla(await horarioService.obtenerMalla(id), orden));

  // ?fecha=YYYY-MM-DD&turno=N (p. ej. desde Visualización de horario) abre la
  // malla de esa fecha en ese turno o, si no existe, deja fecha y turno listos
  // para iniciar la planificación.
  const abrirDesdeEnlace = useEffectEvent(async (lista) => {
    const fechaEnlace = searchParams.get('fecha');
    const turnoEnlace = leerTurno(searchParams.get('turno'));
    if (turnoEnlace) setTurnoNuevo(turnoEnlace);
    if (!fechaEnlace) return;
    if (!FECHA_ISO.test(fechaEnlace)) {
      setAviso('La fecha indicada en el enlace no es válida (AAAA-MM-DD).');
      return;
    }
    let encontrada = lista.find((m) => m.fecha === fechaEnlace);
    if (!encontrada && fechaEnlace < inicioFranja) {
      // Fuera de la franja: se consulta solo esa fecha.
      try {
        encontrada = await horarioService.buscarMallaPorFecha(fechaEnlace);
      } catch (err) {
        setError(mensajeError(err));
        return;
      }
    }
    if (encontrada) {
      seleccionarMalla(encontrada.id_malla, turnoEnlace);
    } else {
      setFecha(fechaEnlace);
      setAviso(`No hay malla para el ${formatearFecha(fechaEnlace)}; puedes iniciarla.`);
    }
  });

  useEffect(() => {
    const currentUser = authService.getCurrentUser();
    if (!currentUser) {
      navigate('/login');
      return;
    }
    setUsuario(currentUser);
    // El enlace ?turno=N se abre con el catálogo ya cargado, para poder abrir
    // un turno que aún no tiene puestos.
    const catalogoListo = horarioService
      .listarBloques()
      .then((lista) => {
        catalogoRef.current = lista;
        setBloquesCatalogo(lista);
      })
      .catch((err) => setError(mensajeError(err, 'No se pudieron cargar los turnos.')));
    horarioService
      .listarMallas({ desde: sumarDias(hoyIso(), -DIAS_ATRAS_FRANJA) })
      .then(async (lista) => {
        const ordenada = ordenarPorFecha(lista);
        setMallas(ordenada);
        await catalogoListo;
        abrirDesdeEnlace(ordenada);
      })
      .catch((err) => setError(mensajeError(err, 'No se pudieron cargar las mallas.')))
      .finally(() => setCargandoMallas(false));
    Promise.all([catalogoService.getPuestos(), catalogoService.getMaquinarias()])
      .then(([p, m]) => {
        setPuestos(p);
        setMaquinarias(m);
      })
      .catch((err) => setError(mensajeError(err, 'No se pudieron cargar los catálogos.')));
  }, [navigate]);

  const recargarCandidatos = async (idTurno) => {
    setCargandoCandidatos(true);
    try {
      setCandidatos(await horarioService.candidatosTurno(idTurno));
    } catch (err) {
      setError(mensajeError(err));
      setCandidatos([]);
    } finally {
      setCargandoCandidatos(false);
    }
  };

  // Recarga la malla tras un cambio y mantiene el turno seleccionado y sus candidatos.
  const refrescarMalla = async () => {
    const actualizada = await horarioService.obtenerMalla(malla.id_malla);
    setMalla(actualizada);
    if (turnoSeleccionado) {
      const idTurno = turnoSeleccionado.id_turno;
      setTurnoSeleccionado(actualizada.turnos.find((t) => t.id_turno === idTurno) ?? null);
      await recargarCandidatos(idTurno);
    }
  };

  // Crea la malla del día en blanco (sus 3 turnos, sin faenas) y la abre. Si
  // ya existe una malla para esa fecha, la abre en vez de fallar.
  const handleIniciarDia = () =>
    ejecutar(async () => {
      const yaListada = fecha ? mallas.find((m) => m.fecha === fecha) : null;
      let resultado;
      let existia = true;
      if (yaListada) {
        resultado = await horarioService.obtenerMalla(yaListada.id_malla);
      } else {
        const { malla: m, creada } = await horarioService.iniciarMallaDelDia(fecha);
        resultado = m;
        existia = !creada;
      }
      // Solo entra a la franja si cae dentro de su ventana y no estaba ya.
      if (resultado.fecha >= inicioFranja && !mallas.some((m) => m.id_malla === resultado.id_malla)) {
        setMallas((prev) => ordenarPorFecha([...prev, resultado]));
      }
      abrirMalla(resultado, turnoNuevo);
      if (existia) {
        setAviso(`Ya existía una malla para el ${formatearFecha(resultado.fecha)}; se abrió esa malla.`);
      }
    }, 'iniciar');

  // Tras copiar las faenas de otro día: muestra la malla copiada en el mismo turno.
  const handleFaenasCopiadas = ({ malla: actualizada, copiada_de: origen, faenas, puestos: total }) => {
    abrirMalla(actualizada, ordenDeBloque(actualizada, bloqueActivo, catalogoRef.current));
    setAviso(
      `Se copiaron ${faenas} faena(s) y ${total} puesto(s) del ${formatearFecha(origen)}, sin trabajadores asignados.`
    );
  };

  const handleAutocompletar = () =>
    ejecutar(async () => {
      await horarioService.autocompletarMalla(malla.id_malla);
      abrirMalla(await horarioService.obtenerMalla(malla.id_malla));
    }, 'autocompletar');

  const handlePublicar = () =>
    ejecutar(async () => abrirMalla(await horarioService.publicarMalla(malla.id_malla)), 'publicar');

  const handleQuitar = (idAsignacion) =>
    ejecutar(async () => {
      await horarioService.quitarAsignacion(idAsignacion);
      await refrescarMalla();
    }, `quitar-${idAsignacion}`);

  const handleAsignar = (idUsuario) =>
    ejecutar(async () => {
      await horarioService.asignar(turnoSeleccionado.id_turno, idUsuario);
      await refrescarMalla();
    }, `asignar-${idUsuario}`);

  const handleMover = () =>
    ejecutar(async () => {
      await horarioService.moverAsignacion(moviendo.id, Number(moviendo.destino));
      setMoviendo(null);
      await refrescarMalla();
    }, `mover-${moviendo.id}`);

  // --- Faenas y puestos: los errores los muestra cada faena junto a ella ---

  // Las faenas nuevas se crean sin área general.
  const handleCrearFaena = async ({ nombre }) => {
    await horarioService.crearFaena({
      id_malla: malla.id_malla,
      id_bloque: bloqueActivoObj.id_bloque,
      nombre,
    });
    await refrescarMalla();
  };

  const handleEditarFaena = async (faena, cambios) => {
    await horarioService.editarFaena(faena.id_faena, cambios);
    await refrescarMalla();
  };

  const handleMoverFaena = async (faena, sentido) => {
    await horarioService.moverFaena(faena.id_faena, sentido);
    await refrescarMalla();
  };

  const handleEliminarFaena = async (faena) => {
    await horarioService.eliminarFaena(faena.id_faena);
    await refrescarMalla();
  };

  const handleAgregarPuesto = async (datos) => {
    await horarioService.agregarPuesto(datos);
    await refrescarMalla();
  };

  const handleCambiarCupos = async (turno, cupos) => {
    await horarioService.cambiarCupos(turno.id_turno, cupos);
    await refrescarMalla();
  };

  const handleQuitarPuesto = async (turno) => {
    await horarioService.quitarPuesto(turno.id_turno);
    if (turnoSeleccionado?.id_turno === turno.id_turno) {
      setTurnoSeleccionado(null);
      setCandidatos([]);
    }
    await refrescarMalla();
  };

  const seleccionarTurno = (turno) => {
    setTurnoSeleccionado(turno);
    recargarCandidatos(turno.id_turno);
  };

  // "Ver otra fecha": abre la malla de esa fecha (esté o no en la franja).
  const handleVerFecha = async (valor) => {
    setFechaBuscada(valor);
    setSinMallaBuscada(false);
    if (!FECHA_ISO.test(valor)) return;
    const enFranja = mallas.find((m) => m.fecha === valor);
    if (enFranja) {
      seleccionarMalla(enFranja.id_malla);
      return;
    }
    setBuscandoFecha(true);
    try {
      const encontrada = await horarioService.buscarMallaPorFecha(valor);
      if (encontrada) seleccionarMalla(encontrada.id_malla);
      else setSinMallaBuscada(true);
    } catch (err) {
      setError(mensajeError(err));
    } finally {
      setBuscandoFecha(false);
    }
  };

  const actualizarDesplazable = () => {
    const el = franjaRef.current;
    if (!el) return;
    const izq = el.scrollLeft > 1;
    const der = el.scrollLeft + el.clientWidth < el.scrollWidth - 1;
    setDesplazable((prev) => (prev.izq === izq && prev.der === der ? prev : { izq, der }));
  };

  const desplazarFranja = (sentido) => {
    const el = franjaRef.current;
    if (el) el.scrollBy({ left: sentido * el.clientWidth * 0.8, behavior: 'smooth' });
  };

  // Recalcula las flechas al cambiar el tamaño de la franja o su contenido.
  useEffect(() => {
    const el = franjaRef.current;
    if (!el) return undefined;
    actualizarDesplazable();
    const observador = new ResizeObserver(actualizarDesplazable);
    observador.observe(el);
    return () => observador.disconnect();
  }, [mallas.length, cargandoMallas]);

  // Centra en la franja la malla abierta o, si no hay, el día de hoy.
  const idMallaAbierta = malla?.id_malla;
  useEffect(() => {
    const el = franjaRef.current;
    if (!el) return;
    const chip =
      el.querySelector('[data-activa="true"]') ??
      el.querySelector('[data-hoy="true"]') ??
      el.querySelector('[data-futura="true"]');
    if (!chip) return;
    el.scrollTo({ left: chip.offsetLeft - el.clientWidth / 2 + chip.offsetWidth / 2 });
  }, [idMallaAbierta, mallas.length, cargandoMallas]);

  const handleLogout = async () => {
    await authService.logout();
    navigate('/login');
  };

  const publicada = malla?.estado === 'publicada';
  const puedeRevisarAvisos = ROLES_GESTION_AVISOS.includes(usuario?.id_rol);
  const editable = Boolean(malla) && !cargando;
  const mallaSinFaenas = Boolean(malla) && malla.faenas.length === 0;

  // Pestañas: los 3 turnos del catálogo (aunque alguno aún no tenga faenas).
  const bloques =
    bloquesCatalogo.length > 0
      ? bloquesCatalogo
      : malla
        ? Object.values(
            Object.fromEntries(malla.turnos.map((t) => [t.bloque.nombre_bloque, t.bloque]))
          ).sort((a, b) => a.orden_secuencia - b.orden_secuencia)
        : [];
  const bloqueActivoObj = bloques.find((b) => b.nombre_bloque === bloqueActivo);

  const turnosDelBloque = malla
    ? malla.turnos.filter((t) => t.bloque.nombre_bloque === bloqueActivo)
    : [];

  // Faenas del turno activo, en su orden (incluye las que aún no tienen puestos).
  const faenasDelBloque = malla && bloqueActivoObj
    ? (malla.faenas ?? [])
        .filter((f) => f.id_bloque === bloqueActivoObj.id_bloque)
        .sort((a, b) => a.orden - b.orden || a.id_faena - b.id_faena)
    : [];
  const turnosPorFaena = agruparPor(turnosDelBloque, (t) => t.id_faena);

  const totalAsignados = malla ? malla.turnos.reduce((n, t) => n + t.asignaciones.length, 0) : 0;
  const totalCupos = malla ? malla.turnos.reduce((n, t) => n + t.cupos, 0) : 0;
  const turnosExcedidos = malla
    ? malla.turnos.filter((t) => t.asignaciones.length > t.cupos).length
    : 0;

  const disponibles = candidatos.filter((c) => c.asignable);
  const noAsignables = candidatos.filter((c) => !c.asignable);

  // Destinos posibles para mover: los demás turnos de la malla, agrupados por bloque.
  const destinosPorBloque = (idTurnoOrigen) =>
    bloques.map((b) => ({
      bloque: b,
      turnos: malla.turnos.filter(
        (t) => t.bloque.nombre_bloque === b.nombre_bloque && t.id_turno !== idTurnoOrigen
      ),
    }));

  // Un puesto (turno) con sus asignados; se muestra dentro de su faena.
  const renderTurno = (turno) => {
    const seleccionado = turnoSeleccionado?.id_turno === turno.id_turno;
    return (
      <div
        key={turno.id_turno}
        className={`gm-turno ${seleccionado ? 'seleccionado' : ''}`}
        onClick={() => seleccionarTurno(turno)}
      >
        <div className="gm-turno-cabecera">
          <span className="gm-turno-puesto">{turno.puesto}</span>
          <Cupos asignados={turno.asignaciones.length} cupos={turno.cupos} />
          <EdicionPuesto
            key={`${turno.id_turno}-${turno.cupos}`}
            turno={turno}
            deshabilitado={!editable}
            onCupos={handleCambiarCupos}
            onQuitar={handleQuitarPuesto}
          />
        </div>

        {turno.asignaciones.length === 0 ? (
          <p className="gm-vacio">Sin trabajadores asignados.</p>
        ) : (
          <div className="table-responsive">
            <table className="gm-tabla">
              <thead>
                <tr>
                  <th>Nombre</th>
                  <th>RUT</th>
                  <th>Correo</th>
                  <th>Contrato</th>
                  <th>Máquina</th>
                  <th>Especialidad</th>
                  <th>Estado</th>
                  <th className="gm-col-acciones"></th>
                </tr>
              </thead>
              <tbody>
                {turno.asignaciones.map((a) => {
                  const enMovimiento = moviendo?.id === a.id_asignacion;
                  return [
                    <tr
                      key={a.id_asignacion}
                      className={
                        a.aviso_aprobado
                          ? 'gm-fila-aviso'
                          : a.aviso_pendiente
                            ? 'gm-fila-aviso-pendiente'
                            : undefined
                      }
                    >
                      <td className="gm-nombre">
                        {a.usuario_nombre}
                        {a.aviso_aprobado && (
                          <span
                            className="gm-aviso-tag"
                            title="Tiene un aviso de inasistencia aprobado para este turno: reemplázalo."
                          >
                            <i className="bi bi-calendar-x"></i> Aviso de inasistencia aprobado
                          </span>
                        )}
                        {!a.aviso_aprobado && a.aviso_pendiente && (
                          <span
                            className="gm-aviso-tag gm-aviso-tag-pendiente"
                            title="Tiene un aviso de inasistencia para este turno que aún no se revisa."
                          >
                            <i className="bi bi-hourglass-split"></i> Aviso de inasistencia
                            pendiente de revisión
                            {puedeRevisarAvisos && (
                              <Link
                                to={RUTA_AVISOS}
                                className="gm-aviso-link"
                                onClick={(e) => e.stopPropagation()}
                              >
                                Revisar aviso
                              </Link>
                            )}
                          </span>
                        )}
                      </td>
                      <td className="gm-mono">{a.rut ?? '—'}</td>
                      <td>{a.correo ?? '—'}</td>
                      <td>{a.contrato ?? '—'}</td>
                      <td>{a.maquina ?? '—'}</td>
                      <td>{a.especialidad ?? '—'}</td>
                      <td>
                        <EstadoBadge estado={a.estado} />
                      </td>
                      <td className="gm-col-acciones">
                        <div className="gm-acciones-fila">
                          <BotonCargando
                            className={`gm-btn-icono ${enMovimiento ? 'activo' : ''}`}
                            title="Mover a otro turno"
                            disabled={!editable}
                            onClick={(e) => {
                              e.stopPropagation();
                              setMoviendo(
                                enMovimiento ? null : { id: a.id_asignacion, destino: '' }
                              );
                            }}
                          >
                            <i className="bi bi-arrow-left-right"></i>
                          </BotonCargando>
                          <BotonCargando
                            className="gm-btn-quitar"
                            title={
                              publicada
                                ? 'Quitar (quedará como reemplazado)'
                                : 'Quitar de este turno'
                            }
                            disabled={!editable}
                            cargando={accion === `quitar-${a.id_asignacion}`}
                            textoCargando={null}
                            onClick={(e) => {
                              e.stopPropagation();
                              handleQuitar(a.id_asignacion);
                            }}
                          >
                            <i className="bi bi-x-lg"></i>
                          </BotonCargando>
                        </div>
                      </td>
                    </tr>,
                    enMovimiento && (
                      <tr key={`mover-${a.id_asignacion}`} className="gm-fila-mover">
                        <td colSpan={8} onClick={(e) => e.stopPropagation()}>
                          <div className="gm-mover">
                            <span>
                              Mover a <strong>{a.usuario_nombre}</strong> a:
                            </span>
                            <select
                              className="gm-input"
                              value={moviendo.destino}
                              onChange={(e) =>
                                setMoviendo({ ...moviendo, destino: e.target.value })
                              }
                            >
                              <option value="">Selecciona un turno…</option>
                              {destinosPorBloque(turno.id_turno).map(({ bloque, turnos }) =>
                                turnos.length === 0 ? null : (
                                  <optgroup
                                    key={bloque.nombre_bloque}
                                    label={`${nombreTurno(bloque)} (${horarioBloque(bloque)})`}
                                  >
                                    {turnos.map((t) => (
                                      <option key={t.id_turno} value={t.id_turno}>
                                        {nombreTurno(bloque)} · {t.faena} · {t.puesto} (
                                        {t.asignaciones.length}/{t.cupos})
                                      </option>
                                    ))}
                                  </optgroup>
                                )
                              )}
                            </select>
                            <BotonCargando
                              className="gm-btn gm-btn-primario"
                              disabled={!editable || !moviendo.destino}
                              cargando={accion === `mover-${a.id_asignacion}`}
                              textoCargando="Moviendo..."
                              onClick={handleMover}
                            >
                              Confirmar
                            </BotonCargando>
                            <BotonCargando
                              className="gm-btn"
                              disabled={cargando}
                              onClick={() => setMoviendo(null)}
                            >
                              Cancelar
                            </BotonCargando>
                          </div>
                          {publicada && (
                            <p className="gm-mover-nota">
                              La asignación actual quedará como reemplazada.
                            </p>
                          )}
                        </td>
                      </tr>
                    ),
                  ];
                })}
              </tbody>
            </table>
          </div>
        )}
      </div>
    );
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
        <h1>Gestión de Malla de Turnos</h1>
        <p>Planifica, asigna y publica la dotación por turno</p>
      </div>

      <div className="gm-contenedor">
        {error && (
          <div className="gm-alerta">
            <i className="bi bi-exclamation-octagon"></i> {error}
          </div>
        )}
        {aviso && (
          <div className="gm-aviso">
            <i className="bi bi-info-circle"></i> {aviso}
          </div>
        )}

        <section className="gm-panel">
          <div className="gm-panel-titulo">
            <i className="bi bi-calendar-plus"></i> Nueva planificación
          </div>
          <div className="gm-row">
            <input
              type="date"
              className="gm-input"
              aria-label="Fecha de la malla"
              value={fecha}
              onChange={(e) => setFecha(e.target.value)}
            />
            <BotonCargando
              className="gm-btn gm-btn-primario"
              onClick={handleIniciarDia}
              disabled={cargando}
              cargando={accion === 'iniciar'}
              textoCargando="Iniciando..."
            >
              <i className="bi bi-plus-circle"></i> Iniciar planificación
            </BotonCargando>
          </div>
        </section>

        <section className="gm-panel">
          <div className="gm-panel-titulo">
            <i className="bi bi-list-ul"></i> Mallas existentes
          </div>

          <div className="gm-franja-cabecera">
            <span className="gm-muted">
              Desde el {formatearFecha(inicioFranja)} en adelante
            </span>
            <label className="gm-ver-fecha">
              <span>Ver otra fecha</span>
              <input
                type="date"
                className="gm-input"
                aria-label="Ver malla de otra fecha"
                value={fechaBuscada}
                onChange={(e) => handleVerFecha(e.target.value)}
                disabled={cargando || buscandoFecha}
              />
              {buscandoFecha && <span className="gm-spinner"></span>}
            </label>
          </div>
          {sinMallaBuscada && (
            <p className="gm-muted gm-sin-malla">
              <i className="bi bi-calendar-x"></i> No hay malla para esa fecha.
            </p>
          )}

          {cargandoMallas ? (
            <div className="gm-cargando">
              <span className="gm-spinner"></span> Cargando mallas...
            </div>
          ) : mallas.length === 0 ? (
            <p className="gm-muted">No hay mallas desde el {formatearFecha(inicioFranja)} en adelante.</p>
          ) : (
            <div className="gm-franja">
              <button
                type="button"
                className="gm-franja-flecha"
                aria-label="Mallas anteriores"
                onClick={() => desplazarFranja(-1)}
                disabled={!desplazable.izq}
                hidden={!desplazable.izq && !desplazable.der}
              >
                ‹
              </button>
              <div className="gm-franja-scroll" ref={franjaRef} onScroll={actualizarDesplazable}>
                {mallas.map((m) => {
                  const activa = malla?.id_malla === m.id_malla;
                  const esHoy = m.fecha === hoy;
                  return (
                    <button
                      key={m.id_malla}
                      type="button"
                      className={`gm-chip ${activa ? 'activa' : ''} ${esHoy ? 'hoy' : ''} ${m.fecha < hoy ? 'pasada' : ''}`}
                      aria-pressed={activa}
                      data-activa={activa}
                      data-hoy={esHoy}
                      data-futura={m.fecha > hoy}
                      onClick={() => {
                        setFechaBuscada('');
                        setSinMallaBuscada(false);
                        seleccionarMalla(m.id_malla);
                      }}
                    >
                      <span className="gm-chip-dia">{esHoy ? 'Hoy' : diaSemana(m.fecha)}</span>
                      <span className="gm-chip-fecha">{formatearFecha(m.fecha)}</span>
                      <EstadoBadge estado={m.estado} />
                    </button>
                  );
                })}
              </div>
              <button
                type="button"
                className="gm-franja-flecha"
                aria-label="Mallas siguientes"
                onClick={() => desplazarFranja(1)}
                disabled={!desplazable.der}
                hidden={!desplazable.izq && !desplazable.der}
              >
                ›
              </button>
            </div>
          )}
        </section>

        {malla && (
          <div className="gm-layout">
            <section className="gm-panel gm-principal">
              <div className="gm-cabecera-malla">
                <div>
                  <div className="gm-malla-titulo">
                    Malla del {formatearFecha(malla.fecha)} <EstadoBadge estado={malla.estado} />
                  </div>
                  <div className="gm-malla-sub">
                    {totalAsignados} de {totalCupos} cupos cubiertos
                    {turnosExcedidos > 0 && (
                      <span className="gm-texto-excedido">
                        {' '}· <i className="bi bi-exclamation-triangle"></i> {turnosExcedidos}{' '}
                        turno(s) sobre el cupo
                      </span>
                    )}
                  </div>
                </div>
                <div className="gm-acciones">
                  <CopiarFaenas
                    key={malla.id_malla}
                    malla={malla}
                    deshabilitado={!editable}
                    onCopiada={handleFaenasCopiadas}
                  />
                  <BotonCargando
                    className="gm-btn"
                    disabled={!editable}
                    cargando={accion === 'autocompletar'}
                    textoCargando="Autocompletando..."
                    onClick={handleAutocompletar}
                  >
                    <i className="bi bi-magic"></i> Autocompletar
                  </BotonCargando>
                  <BotonCargando
                    className="gm-btn gm-btn-primario"
                    disabled={!editable || publicada}
                    cargando={accion === 'publicar'}
                    textoCargando="Publicando..."
                    onClick={handlePublicar}
                    title={publicada ? 'La malla ya está publicada' : undefined}
                  >
                    <i className="bi bi-send"></i> Publicar
                  </BotonCargando>
                </div>
              </div>

              <div className="gm-tabs" role="tablist">
                {bloques.map((b) => {
                  const total = malla.turnos
                    .filter((t) => t.bloque.nombre_bloque === b.nombre_bloque)
                    .reduce((n, t) => n + t.asignaciones.length, 0);
                  return (
                    <button
                      key={b.nombre_bloque}
                      type="button"
                      role="tab"
                      aria-selected={b.nombre_bloque === bloqueActivo}
                      className={`gm-tab ${b.nombre_bloque === bloqueActivo ? 'activo' : ''}`}
                      onClick={() => cambiarBloque(b)}
                    >
                      <span className="gm-tab-nombre">{nombreTurno(b)}</span>
                      <span className="gm-tab-horario">{horarioBloque(b)}</span>
                      <span className="gm-tab-total">{total}</span>
                    </button>
                  );
                })}
              </div>

              {mallaSinFaenas ? (
                <div className="gm-vacio-bloque gm-malla-vacia">
                  <i className="bi bi-geo-alt"></i>
                  <p>Esta malla no tiene faenas. Agrega una o copia las de otro día.</p>
                  <div className="gm-malla-vacia-acciones">
                    <NuevaFaena deshabilitado={!editable || !bloqueActivoObj} onCrear={handleCrearFaena} />
                    <CopiarFaenas
                      key={`vacia-${malla.id_malla}`}
                      malla={malla}
                      deshabilitado={!editable}
                      enLinea
                      onCopiada={handleFaenasCopiadas}
                    />
                  </div>
                </div>
              ) : (
                faenasDelBloque.length === 0 && (
                  <EstadoVacio icono="bi-geo-alt" texto="No hay faenas en este turno. Agrega la primera." />
                )
              )}
              {faenasDelBloque.map((f, i) => {
                const turnosFaena = turnosPorFaena[f.id_faena] ?? [];
                return (
                  <FaenaMalla
                    key={f.id_faena}
                    faena={f}
                    puestos={puestos}
                    maquinarias={maquinarias}
                    puestosOcupados={new Set(turnosFaena.map((t) => t.id_puesto))}
                    esPrimera={i === 0}
                    esUltima={i === faenasDelBloque.length - 1}
                    deshabilitado={!editable}
                    onEditar={handleEditarFaena}
                    onMover={handleMoverFaena}
                    onEliminar={handleEliminarFaena}
                    onAgregarPuesto={handleAgregarPuesto}
                  >
                    {turnosFaena.length === 0 ? (
                      <p className="gm-vacio">Esta faena aún no tiene puestos.</p>
                    ) : (
                      turnosFaena.map(renderTurno)
                    )}
                  </FaenaMalla>
                );
              })}
              {bloqueActivoObj && !mallaSinFaenas && (
                <NuevaFaena deshabilitado={!editable} onCrear={handleCrearFaena} />
              )}
            </section>

            <aside className="gm-panel gm-candidatos">
              <div className="gm-panel-titulo">
                <i className="bi bi-person-plus"></i> Candidatos
              </div>

              {!turnoSeleccionado ? (
                <p className="gm-muted">Selecciona un turno para ver quién puede ocupar un cupo.</p>
              ) : (
                <>
                  <div className="gm-candidatos-turno">
                    <strong>{turnoSeleccionado.puesto}</strong>
                    <span>
                      {turnoSeleccionado.faena}
                      {turnoSeleccionado.area ? ` (${turnoSeleccionado.area})` : ''} ·{' '}
                      {horarioBloque(turnoSeleccionado.bloque)}
                    </span>
                    <Cupos
                      asignados={turnoSeleccionado.asignaciones.length}
                      cupos={turnoSeleccionado.cupos}
                      sufijo=" cupos"
                    />
                  </div>

                  {cargandoCandidatos ? (
                    <p className="gm-muted">Buscando candidatos...</p>
                  ) : candidatos.length === 0 ? (
                    <p className="gm-muted">No hay más trabajadores con este puesto.</p>
                  ) : (
                    <>
                      <h4 className="gm-candidatos-seccion">Disponibles ({disponibles.length})</h4>
                      {disponibles.length === 0 ? (
                        <p className="gm-muted">No hay trabajadores aptos para este turno.</p>
                      ) : (
                        <ul className="gm-lista-candidatos">
                          {disponibles.map((c) => (
                            <li key={c.id_usuario}>
                              <div className="gm-candidato-info">
                                <div className="gm-nombre">{c.nombre}</div>
                                <div className="gm-candidato-meta">
                                  <span className="gm-mono">{c.rut ?? '—'}</span>
                                  <span>{c.correo ?? '—'}</span>
                                  <span>{c.telefono ?? 'Sin teléfono'}</span>
                                </div>
                                <div className="gm-candidato-horas">
                                  <i className="bi bi-clock"></i> {c.horas_semana} h esta semana
                                </div>
                                {c.advertencias?.map((texto) => (
                                  <div key={texto} className="gm-candidato-advertencia">
                                    <i className="bi bi-exclamation-triangle"></i> {texto}
                                  </div>
                                ))}
                              </div>
                              <BotonCargando
                                className="gm-btn gm-btn-primario"
                                disabled={!editable}
                                cargando={accion === `asignar-${c.id_usuario}`}
                                onClick={() => handleAsignar(c.id_usuario)}
                              >
                                Asignar
                              </BotonCargando>
                            </li>
                          ))}
                        </ul>
                      )}

                      {noAsignables.length > 0 && (
                        <>
                          <h4 className="gm-candidatos-seccion">No asignables ({noAsignables.length})</h4>
                          <ul className="gm-lista-candidatos">
                            {noAsignables.map((c) => (
                              <li key={c.id_usuario} className="gm-candidato-bloqueado">
                                <div className="gm-candidato-info">
                                  <div className="gm-nombre">
                                    <i className="bi bi-slash-circle"></i> {c.nombre}
                                  </div>
                                  <div className="gm-candidato-meta">
                                    <span className="gm-mono">{c.rut ?? '—'}</span>
                                    <span>{c.horas_semana} h esta semana</span>
                                  </div>
                                  <ul className="gm-motivos">
                                    {c.motivos.map((motivo) => (
                                      <li key={motivo}>{motivo}</li>
                                    ))}
                                  </ul>
                                </div>
                              </li>
                            ))}
                          </ul>
                        </>
                      )}
                    </>
                  )}
                </>
              )}
            </aside>
          </div>
        )}
      </div>
    </div>
  );
};

export default GestionMalla;
