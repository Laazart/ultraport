import { useCallback, useEffect, useRef, useState } from 'react';
import horarioService from '../../services/horario';
import { mensajeError } from '../../services/api';
import { ETIQUETA_ESTADO, resumenDeFilas } from './formato';

/**
 * Carga la vista previa del reporte de inasistencias (GET reportes/inasistencias/datos/)
 * para un rango y estado. `activo` en false (filtros inválidos) no pide nada.
 *
 * - recargar({ silencioso }): vuelve a pedir los datos; silencioso no muestra "Cargando"
 *   ni borra la vista actual (se usa tras aprobar o rechazar).
 * - aplicarCambioEstado(id, estado): actualiza la fila y el resumen al instante,
 *   sin esperar al servidor. Si la fila deja de cumplir el filtro de estado, sale.
 */
const useReporteInasistencias = ({ desde, hasta, estado, activo }) => {
  const [vista, setVista] = useState(null);
  const [cargando, setCargando] = useState(false);
  const [error, setError] = useState('');
  const [version, setVersion] = useState(0);
  const silencioso = useRef(false);

  useEffect(() => {
    if (!activo) return undefined;
    // Si llega la respuesta de un rango anterior, se descarta.
    let vigente = true;
    const esSilenciosa = silencioso.current;
    silencioso.current = false;
    const cargar = async () => {
      if (!esSilenciosa) setCargando(true);
      setError('');
      try {
        const datos = await horarioService.previsualizarInasistencias({ desde, hasta, estado });
        if (vigente) setVista(datos);
      } catch (err) {
        if (!vigente) return;
        if (!esSilenciosa) setVista(null);
        setError(mensajeError(err, 'No se pudo cargar el reporte de inasistencias.'));
      } finally {
        if (vigente && !esSilenciosa) setCargando(false);
      }
    };
    cargar();
    return () => {
      vigente = false;
    };
  }, [desde, hasta, estado, activo, version]);

  const recargar = useCallback(({ silencioso: sinAviso = false } = {}) => {
    silencioso.current = sinAviso;
    setVersion((v) => v + 1);
  }, []);

  const aplicarCambioEstado = useCallback((idNotificacion, nuevoEstado) => {
    setVista((actual) => {
      if (!actual) return actual;
      let filas = actual.filas.map((f) => (
        f.id_notificacion === idNotificacion
          ? { ...f, Estado: ETIQUETA_ESTADO[nuevoEstado], aviso: { ...f.aviso, estado: nuevoEstado } }
          : f
      ));
      if (actual.estado) filas = filas.filter((f) => f.aviso.estado === actual.estado);
      return { ...actual, filas, resumen: resumenDeFilas(filas) };
    });
  }, []);

  return { vista: activo ? vista : null, cargando, error, recargar, aplicarCambioEstado };
};

export default useReporteInasistencias;
