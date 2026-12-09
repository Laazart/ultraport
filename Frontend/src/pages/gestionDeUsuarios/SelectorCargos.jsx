import { useEffect, useId, useRef, useState } from 'react';

/**
 * Desplegable con casillas para elegir varios cargos (puestos).
 * - `puestos`: [{ id_puesto, nombre_puesto }]
 * - `seleccionados`: ids elegidos (números). Vacío = todos los cargos.
 * - `onChange(ids)`: recibe la nueva lista de ids.
 * - `idEtiqueta`: id del texto visible que nombra el filtro (accesibilidad).
 */
const SelectorCargos = ({ puestos, seleccionados, onChange, idEtiqueta }) => {
  const [abierto, setAbierto] = useState(false);
  const contenedorRef = useRef(null);
  const botonRef = useRef(null);
  const idPanel = useId();
  const idBoton = useId();

  // Cierra al hacer clic fuera o con Escape (devolviendo el foco al botón).
  useEffect(() => {
    if (!abierto) return undefined;
    const alHacerClic = (e) => {
      if (!contenedorRef.current?.contains(e.target)) setAbierto(false);
    };
    const alPresionarTecla = (e) => {
      if (e.key === 'Escape') {
        setAbierto(false);
        botonRef.current?.focus();
      }
    };
    document.addEventListener('mousedown', alHacerClic);
    document.addEventListener('keydown', alPresionarTecla);
    return () => {
      document.removeEventListener('mousedown', alHacerClic);
      document.removeEventListener('keydown', alPresionarTecla);
    };
  }, [abierto]);

  const alternar = (id) => {
    onChange(seleccionados.includes(id)
      ? seleccionados.filter((s) => s !== id)
      : [...seleccionados, id]);
  };

  let texto = 'Todos los cargos';
  if (seleccionados.length === 1) {
    texto = puestos.find((p) => p.id_puesto === seleccionados[0])?.nombre_puesto ?? '1 cargo seleccionado';
  } else if (seleccionados.length > 1) {
    texto = `${seleccionados.length} cargos seleccionados`;
  }

  return (
    <div className="up-multiselect" ref={contenedorRef}>
      <button
        ref={botonRef}
        id={idBoton}
        type="button"
        aria-labelledby={idEtiqueta ? `${idEtiqueta} ${idBoton}` : undefined}
        className={`up-multiselect-boton form-select ${seleccionados.length ? 'activo' : ''}`}
        onClick={() => setAbierto((a) => !a)}
        aria-haspopup="true"
        aria-expanded={abierto}
        aria-controls={idPanel}
      >
        {texto}
      </button>
      {abierto && (
        <div id={idPanel} className="up-multiselect-panel" role="group" aria-label="Cargos">
          {puestos.length === 0 ? (
            <div className="up-multiselect-vacio">No hay cargos registrados.</div>
          ) : (
            puestos.map((p) => {
              const idCasilla = `${idPanel}-${p.id_puesto}`;
              return (
                <div className="form-check up-multiselect-opcion" key={p.id_puesto}>
                  <input
                    className="form-check-input"
                    type="checkbox"
                    id={idCasilla}
                    checked={seleccionados.includes(p.id_puesto)}
                    onChange={() => alternar(p.id_puesto)}
                  />
                  <label className="form-check-label" htmlFor={idCasilla}>{p.nombre_puesto}</label>
                </div>
              );
            })
          )}
          <button
            type="button"
            className="up-multiselect-limpiar"
            onClick={() => onChange([])}
            disabled={seleccionados.length === 0}
          >
            <i className="bi bi-x-circle me-1"></i> Limpiar selección
          </button>
        </div>
      )}
    </div>
  );
};

export default SelectorCargos;
