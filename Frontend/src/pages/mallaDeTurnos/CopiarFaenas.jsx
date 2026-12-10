import { useState } from 'react';
import horarioService from '../../services/horario';
import { mensajeError } from '../../services/api';
import BotonCargando from '../../components/BotonCargando';

const DIAS_SEMANA = ['Dom', 'Lun', 'Mar', 'Mié', 'Jue', 'Vie', 'Sáb'];
export const MENSAJE_YA_TIENE_FAENAS = (n) =>
  `Solo se puede copiar en una malla sin faenas; esta ya tiene ${n}.`;

const etiquetaFecha = ({ fecha, faenas, estado }) => {
  const [a, m, d] = fecha.split('-');
  const dia = DIAS_SEMANA[new Date(Number(a), Number(m) - 1, Number(d)).getDay()];
  const publicada = estado === 'publicada' ? ' · Publicada' : '';
  return `${dia} ${d}-${m}-${a} · ${faenas} faena${faenas === 1 ? '' : 's'}${publicada}`;
};

/**
 * "Copiar faenas de otro día" (RF-15): propone el día anterior más cercano con
 * faenas y permite elegir otro. Copia faenas, puestos, cupos y maquinaria de
 * los 3 turnos, sin trabajadores; solo en una malla sin faenas.
 *
 * enLinea: el selector se abre debajo del botón (malla vacía) en vez de como
 * menú desplegable (cabecera de la malla).
 */
const CopiarFaenas = ({ malla, deshabilitado, enLinea = false, onCopiada }) => {
  const [abierto, setAbierto] = useState(false);
  const [opciones, setOpciones] = useState(null);
  const [fechaOrigen, setFechaOrigen] = useState('');
  const [cargando, setCargando] = useState(false);
  const [copiando, setCopiando] = useState(false);
  const [error, setError] = useState('');

  const totalFaenas = malla.faenas.length;
  const motivoBloqueo = totalFaenas > 0 ? MENSAJE_YA_TIENE_FAENAS(totalFaenas) : '';

  const abrir = async () => {
    setAbierto(true);
    setError('');
    setCargando(true);
    try {
      const datos = await horarioService.opcionesCopiaFaenas(malla.id_malla);
      setOpciones(datos);
      setFechaOrigen(datos.sugerida ?? datos.fechas[0]?.fecha ?? '');
    } catch (err) {
      setError(mensajeError(err, 'No se pudieron cargar los días con faenas.'));
    } finally {
      setCargando(false);
    }
  };

  const copiar = async (e) => {
    e.preventDefault();
    setError('');
    setCopiando(true);
    try {
      const resultado = await horarioService.copiarFaenas(malla.id_malla, fechaOrigen);
      setAbierto(false);
      onCopiada(resultado);
    } catch (err) {
      setError(mensajeError(err));
    } finally {
      setCopiando(false);
    }
  };

  return (
    <div className={`gm-copiar ${enLinea ? 'gm-copiar-en-linea' : ''}`}>
      {/* El title va en el contenedor: un botón desactivado no siempre muestra el suyo. */}
      <span title={motivoBloqueo || undefined}>
        <button
          type="button"
          className="gm-btn"
          disabled={deshabilitado || totalFaenas > 0}
          aria-expanded={abierto}
          aria-describedby={motivoBloqueo ? `copiar-motivo-${malla.id_malla}` : undefined}
          onClick={() => (abierto ? setAbierto(false) : abrir())}
        >
          <i className="bi bi-copy"></i> Copiar faenas de otro día
        </button>
      </span>
      {motivoBloqueo && (
        <span id={`copiar-motivo-${malla.id_malla}`} className="visually-hidden">
          {motivoBloqueo}
        </span>
      )}

      {abierto && (
        <form className="gm-copiar-panel" onSubmit={copiar}>
          {cargando && <p className="gm-muted">Buscando días con faenas...</p>}
          {!cargando && opciones && opciones.fechas.length === 0 && (
            <p className="gm-muted">No hay otros días con faenas para copiar.</p>
          )}
          {!cargando && opciones && opciones.fechas.length > 0 && (
            <>
              <label className="gm-copiar-campo">
                <span>Copiar desde</span>
                <select
                  className="gm-input"
                  value={fechaOrigen}
                  onChange={(e) => setFechaOrigen(e.target.value)}
                >
                  {opciones.fechas.map((f) => (
                    <option key={f.id_malla} value={f.fecha}>
                      {etiquetaFecha(f)}
                      {f.fecha === opciones.sugerida ? ' (sugerido)' : ''}
                    </option>
                  ))}
                </select>
              </label>
              <p className="gm-copiar-nota">
                Se copian las faenas, puestos, cupos y maquinaria de los 3 turnos, cada una en su
                mismo turno. No se copian los trabajadores asignados.
              </p>
            </>
          )}
          {error && <p className="gm-error-local">{error}</p>}
          <div className="gm-copiar-botones">
            <button type="button" className="gm-btn" onClick={() => setAbierto(false)}>
              Cancelar
            </button>
            {opciones && opciones.fechas.length > 0 && (
              <BotonCargando
                type="submit"
                className="gm-btn gm-btn-primario"
                cargando={copiando}
                textoCargando="Copiando..."
                disabled={deshabilitado || !fechaOrigen || cargando}
              >
                Copiar
              </BotonCargando>
            )}
          </div>
        </form>
      )}
    </div>
  );
};

export default CopiarFaenas;
