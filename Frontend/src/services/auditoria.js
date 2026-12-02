import authService from './auth';
import http, { API_BASE } from './api';

const URL = `${API_BASE}auditoria/`;

const authHeaders = () => ({ Authorization: `Bearer ${authService.getAccessToken()}` });

const auditoriaService = {
  // Página del registro (50 por página). Devuelve
  // { count, results, pagina, total_paginas }. Los filtros vacíos no se envían.
  listar: async ({ pagina = 1, desde = '', hasta = '', accion = '', actor = null } = {}) => {
    const params = { page: pagina };
    if (desde) params.desde = desde;
    if (hasta) params.hasta = hasta;
    if (accion) params.accion = accion;
    if (actor) params.actor = actor;
    const response = await http.get(URL, { headers: authHeaders(), params });
    return response.data;
  },

  // { acciones: [{ valor, etiqueta }], entidades: [{ valor, etiqueta }] }
  catalogo: async () => {
    const response = await http.get(`${URL}acciones/`, { headers: authHeaders() });
    return response.data;
  },
};

export default auditoriaService;
