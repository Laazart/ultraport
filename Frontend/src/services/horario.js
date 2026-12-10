import authService from './auth';
import http, { API_BASE, TIMEOUT_ARCHIVOS_MS } from './api';

const API_URL = API_BASE;

const getAuthHeaders = () => {
  const token = authService.getAccessToken();
  return {
    headers: {
      'Authorization': `Bearer ${token}`
    }
  };
};

const horarioService = {
  // Filtros opcionales { desde, hasta } (AAAA-MM-DD, inclusive). Sin filtros: todas.
  listarMallas: async ({ desde, hasta } = {}) => {
    const params = {};
    if (desde) params.desde = desde;
    if (hasta) params.hasta = hasta;
    const response = await http.get(`${API_URL}mallas/`, { ...getAuthHeaders(), params });
    return response.data;
  },

  // Calendario de gestión: [{ id_malla, fecha, estado }] de desde a hasta
  // (ambos obligatorios, máx. 62 días), sin turnos.
  calendarioMallas: async ({ desde, hasta }) => {
    const response = await http.get(`${API_URL}mallas/calendario/`, {
      ...getAuthHeaders(),
      params: { desde, hasta },
    });
    return response.data;
  },

  // { id_malla, fecha, estado } de una fecha concreta, o null si no existe.
  buscarMallaPorFecha: async (fecha) => {
    const lista = await horarioService.calendarioMallas({ desde: fecha, hasta: fecha });
    return lista[0] ?? null;
  },

  // Vista previa del reporte de inasistencias (RF-20, RF-21): mismos datos que el
  // PDF y el Excel. Devuelve { periodo, estado, resumen, columnas, filas }.
  previsualizarInasistencias: async ({ desde, hasta, estado }) => {
    const params = { desde, hasta };
    if (estado) params.estado = estado;
    const response = await http.get(`${API_URL}reportes/inasistencias/datos/`, {
      ...getAuthHeaders(),
      params,
      timeout: TIMEOUT_ARCHIVOS_MS,
    });
    return response.data;
  },

  // Vista previa del reporte de una malla publicada (RF-19): mismos datos que el
  // PDF y el Excel. Devuelve { malla, bloque, resumen, columnas, bloques }.
  previsualizarMalla: async (idMalla, { bloque } = {}) => {
    const response = await http.get(`${API_URL}reportes/malla/${idMalla}/datos/`, {
      ...getAuthHeaders(),
      params: bloque ? { bloque } : {},
      timeout: TIMEOUT_ARCHIVOS_MS,
    });
    return response.data;
  },

  // Solo lectura: mallas publicadas exportables (no requiere permiso de planificar).
  listarMallasPublicadas: async () => {
    const response = await http.get(`${API_URL}reportes/mallas/`, getAuthHeaders());
    return response.data;
  },

  obtenerMalla: async (id) => {
    const response = await http.get(`${API_URL}mallas/${id}/`, getAuthHeaders());
    return response.data;
  },

  autocompletarMalla: async (id) => {
    const response = await http.post(`${API_URL}mallas/${id}/autocompletar/`, {}, getAuthHeaders());
    return response.data;
  },

  publicarMalla: async (id) => {
    const response = await http.post(`${API_URL}mallas/${id}/publicar/`, {}, getAuthHeaders());
    return response.data;
  },

  candidatosTurno: async (idTurno) => {
    const response = await http.get(`${API_URL}turnos/${idTurno}/candidatos/`, getAuthHeaders());
    return response.data;
  },

  asignar: async (idTurno, idUsuario) => {
    const response = await http.post(
      `${API_URL}asignaciones/`,
      { id_turno: idTurno, id_usuario: idUsuario },
      getAuthHeaders()
    );
    return response.data;
  },

  quitarAsignacion: async (idAsignacion) => {
    const response = await http.delete(`${API_URL}asignaciones/${idAsignacion}/`, getAuthHeaders());
    return response.data;
  },

  reemplazarAsignacion: async (idAsignacion, idUsuario) => {
    const response = await http.post(
      `${API_URL}asignaciones/${idAsignacion}/reemplazar/`,
      { id_usuario: idUsuario },
      getAuthHeaders()
    );
    return response.data;
  },

  moverAsignacion: async (idAsignacion, idTurno) => {
    const response = await http.post(
      `${API_URL}asignaciones/${idAsignacion}/mover/`,
      { id_turno: idTurno },
      getAuthHeaders()
    );
    return response.data;
  },

  // Catálogo de turnos (1°, 2°, 3°) con sus horarios.
  listarBloques: async () => {
    const response = await http.get(`${API_URL}bloques/`, getAuthHeaders());
    return response.data;
  },

  // --- Faenas de cada turno de la malla y sus puestos (cupos) ---

  listarAreas: async () => {
    const response = await http.get(`${API_URL}areas/`, getAuthHeaders());
    return response.data;
  },

  crearFaena: async ({ id_malla, id_bloque, nombre, id_area = null }) => {
    const response = await http.post(
      `${API_URL}faenas/`,
      { id_malla, id_bloque, nombre, id_area },
      getAuthHeaders()
    );
    return response.data;
  },

  // cambios: { nombre?, id_area? } (id_area null = sin área general).
  editarFaena: async (idFaena, cambios) => {
    const response = await http.patch(`${API_URL}faenas/${idFaena}/`, cambios, getAuthHeaders());
    return response.data;
  },

  // sentido: -1 sube, 1 baja.
  moverFaena: async (idFaena, sentido) => {
    const response = await http.post(`${API_URL}faenas/${idFaena}/mover/`, { sentido }, getAuthHeaders());
    return response.data;
  },

  eliminarFaena: async (idFaena) => {
    await http.delete(`${API_URL}faenas/${idFaena}/`, getAuthHeaders());
  },

  agregarPuesto: async ({ id_faena, id_puesto, cupos, id_maquinaria_req = null }) => {
    const response = await http.post(
      `${API_URL}turnos/`,
      { id_faena, id_puesto, cupos, id_maquinaria_req },
      getAuthHeaders()
    );
    return response.data;
  },

  cambiarCupos: async (idTurno, cupos) => {
    const response = await http.patch(`${API_URL}turnos/${idTurno}/`, { cupos }, getAuthHeaders());
    return response.data;
  },

  quitarPuesto: async (idTurno) => {
    await http.delete(`${API_URL}turnos/${idTurno}/`, getAuthHeaders());
  },

  // Crea la malla del día en blanco (201) o devuelve la existente (200).
  iniciarMallaDelDia: async (fecha) => {
    const body = fecha ? { fecha } : {};
    const response = await http.post(`${API_URL}mallas/iniciar-dia/`, body, getAuthHeaders());
    return { malla: response.data, creada: response.status === 201 };
  },

  // Días con faenas que se pueden copiar en la malla y el sugerido.
  opcionesCopiaFaenas: async (idMalla) => {
    const response = await http.get(`${API_URL}mallas/${idMalla}/copiar-faenas/`, getAuthHeaders());
    return response.data;
  },

  // Copia faenas y puestos de la malla de `fechaOrigen` (sin trabajadores).
  copiarFaenas: async (idMalla, fechaOrigen) => {
    const response = await http.post(
      `${API_URL}mallas/${idMalla}/copiar-faenas/`,
      { fecha_origen: fechaOrigen },
      getAuthHeaders()
    );
    return response.data;
  },

descargarArchivo: async (url, params, nombre) => {
  try {
    const response = await http.get(`${API_URL}${url}`, {
      ...getAuthHeaders(),
      params,
      responseType: 'blob',
      timeout: TIMEOUT_ARCHIVOS_MS,
    });
    const href = URL.createObjectURL(response.data);
    const enlace = document.createElement('a');
    enlace.href = href;
    enlace.download = nombre;
    enlace.click();
    URL.revokeObjectURL(href);
  } catch (err) {
    if (err.response?.data instanceof Blob) {
      const texto = await err.response.data.text();
      try {
        err.response.data = JSON.parse(texto);
      } catch {
        err.response.data = { detail: 'No se pudo generar el archivo.' };
      }
    }
    throw err;
  }
},
};

export default horarioService;

