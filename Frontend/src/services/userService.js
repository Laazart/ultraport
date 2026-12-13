import authService from './auth';
import http, { API_BASE } from './api';

const API_URL = `${API_BASE}usuarios/`;
const getAuthHeaders = () => {
  const token = authService.getAccessToken();

  return {
    headers: {
      'Authorization': `Bearer ${token}`
    }
  };
};

const userService = {
  // Perfil y competencias del usuario autenticado (endpoint de solo lectura).
  getMiPerfil: async () => {
    const response = await http.get(`${API_URL}mi-perfil/`, getAuthHeaders());
    return response.data;
  },

  // Listado paginado (20 por página). Devuelve
  // { count, next, previous, results, pagina, total_paginas }.
  // Filtros en el servidor (vacíos = sin filtro):
  // - `busqueda`: nombre completo (sin importar tildes ni mayúsculas) o RUT.
  // - `puestos`: ids de cargo; usuarios con al menos uno.
  // - `contrato`: id de contrato o 'ninguno' (sin contrato).
  // - `rol`: id de rol.
  getUsuarios: async ({ pagina = 1, busqueda = '', puestos = [], contrato = '', rol = '' } = {}) => {
    // URLSearchParams y no un objeto: axios enviaría un arreglo como puesto[]=1,
    // que Django no lee; así sale ?puesto=1&puesto=3.
    const params = new URLSearchParams({ page: String(pagina) });
    if (busqueda.trim()) params.append('search', busqueda.trim());
    puestos.forEach((id) => params.append('puesto', String(id)));
    if (contrato) params.append('contrato', String(contrato));
    if (rol) params.append('rol', String(rol));
    const response = await http.get(API_URL, { ...getAuthHeaders(), params });
    return response.data;
  },

  // Obtener un usuario por su ID
  getUsuarioById: async (id) => {
    const response = await http.get(`${API_URL}${id}/`, getAuthHeaders());
    return response.data;
  },

  // Crear un nuevo usuario (POST)
  crearUsuario: async (usuarioData) => {
    const response = await http.post(API_URL, usuarioData, getAuthHeaders());
    return response.data;
  },

  // Actualizar un usuario existente (PUT o PATCH)
  actualizarUsuario: async (id, usuarioData) => {
    // Usamos PATCH por si no enviamos todos los datos (ej: el password vacío)
    const response = await http.patch(`${API_URL}${id}/`, usuarioData, getAuthHeaders());
    return response.data;
  },

  // Eliminar usuario (Soft delete del backend)
  eliminarUsuario: async (id) => {
    const response = await http.delete(`${API_URL}${id}/`, getAuthHeaders());
    return response.data;
  }
};

const CONTRATOS_URL = `${API_BASE}contratos/`;
const contratoService = { 

  getContratos: async () => {
    const response = await http.get(CONTRATOS_URL , getAuthHeaders());
    return response.data;
  },
};

const ROLES_URL = `${API_BASE}roles/`;
const rolService = { 

  getRoles: async () => {
    const response = await http.get(ROLES_URL , getAuthHeaders());
    return response.data;
  },
};
// Contrato, puestos, licencias y maquinaria certificada de un usuario.
// guardarCompetencias reemplaza las listas enviadas y devuelve { ..., advertencias }.
const competenciaService = {
  getCompetencias: async (id) => {
    const response = await http.get(`${API_URL}${id}/competencias/`, getAuthHeaders());
    return response.data;
  },

  guardarCompetencias: async (id, datos) => {
    const response = await http.put(`${API_URL}${id}/competencias/`, datos, getAuthHeaders());
    return response.data;
  },
};

const comoLista = (data) => (Array.isArray(data) ? data : data?.results ?? []);

// Catálogos para los selects de competencias.
const catalogoService = {
  getPuestos: async () => comoLista((await http.get(`${API_BASE}puestos/`, getAuthHeaders())).data),
  getTiposLicencia: async () => comoLista((await http.get(`${API_BASE}tipos-licencia/`, getAuthHeaders())).data),
  getMaquinarias: async () => comoLista((await http.get(`${API_BASE}maquinarias/`, getAuthHeaders())).data),
};

const TIPOS_CONTRATO = { bono_turno: 'Bono turno', cppt: 'CPPT', eventual: 'Eventual' };

// Nombre del tipo de contrato: "Bono turno", "CPPT", "Eventual".
export const nombreTipoContrato = (contrato) => TIPOS_CONTRATO[contrato.tipo] ?? contrato.tipo;

// Texto legible de un contrato: "CPPT · 7x7". Hay un contrato por tipo.
export const etiquetaContrato = (contrato) => {
  const tipo = TIPOS_CONTRATO[contrato.tipo] ?? contrato.tipo;
  return contrato.modalidad ? `${tipo} · ${contrato.modalidad}` : tipo;
};

// Une en un texto los mensajes de un error de validación de DRF, incluidos
// los de listas anidadas ({ licencias: [{ fecha_vencimiento: [...] }] }).
export const aplanarErrores = (data) => {
  if (data == null) return [];
  if (typeof data === 'string') return [data];
  if (Array.isArray(data)) return data.flatMap(aplanarErrores);
  if (typeof data === 'object') return Object.values(data).flatMap(aplanarErrores);
  return [String(data)];
};

export { contratoService , rolService, competenciaService, catalogoService };
export default userService;