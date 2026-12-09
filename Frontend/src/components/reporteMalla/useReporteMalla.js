import { useEffect, useState } from 'react';
import horarioService from '../../services/horario';
import { mensajeError } from '../../services/api';

/**
 * Carga la vista previa del reporte de una malla (GET reportes/malla/<id>/datos/).
 * Sin `idMalla` no pide nada. Si llega la respuesta de una selección anterior,
 * se descarta.
 */
const useReporteMalla = ({ idMalla, bloque }) => {
  const [vista, setVista] = useState(null);
  const [cargando, setCargando] = useState(false);
  const [error, setError] = useState('');

  useEffect(() => {
    if (!idMalla) return undefined;
    let vigente = true;
    const cargar = async () => {
      setCargando(true);
      setError('');
      try {
        const datos = await horarioService.previsualizarMalla(idMalla, { bloque });
        if (vigente) setVista(datos);
      } catch (err) {
        if (!vigente) return;
        setVista(null);
        setError(mensajeError(err, 'No se pudo cargar el reporte de la malla.'));
      } finally {
        if (vigente) setCargando(false);
      }
    };
    cargar();
    return () => {
      vigente = false;
    };
  }, [idMalla, bloque]);

  return { vista: idMalla ? vista : null, cargando, error };
};

export default useReporteMalla;
