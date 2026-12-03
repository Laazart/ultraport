import { useCallback, useState } from 'react';
import { mensajeError } from '../../services/api';
import BotonCargando from '../../components/BotonCargando';
import ModalConfirmacion from '../../components/ModalConfirmacion';

// Ejecuta una operación de la faena y deja su error junto a ella (no arriba de
// la página, que puede estar lejos al editar una malla larga).
const useOperacion = () => {
  const [ocupado, setOcupado] = useState(null);
  const [error, setError] = useState('');
  const correr = async (clave, fn) => {
    setOcupado(clave);
    setError('');
    try {
      await fn();
      return true;
    } catch (err) {
      setError(mensajeError(err));
      return false;
    } finally {
      setOcupado(null);
    }
  };
  return { ocupado, error, setError, correr };
};

const SelectorArea = ({ areas, valor, onChange, disabled, etiqueta = 'Área general' }) => (
  <select
    className="gm-input gm-input-chico"
    aria-label={etiqueta}
    value={valor ?? ''}
    onChange={(e) => onChange(e.target.value ? Number(e.target.value) : null)}
    disabled={disabled}
  >
    <option value="">Sin área general</option>
    {areas.map((a) => (
      <option key={a.id_area} value={a.id_area}>
        {a.nombre_area}
      </option>
    ))}
  </select>
);

/** Cupos editables y quitar puesto, en la cabecera de cada puesto. */
export const EdicionPuesto = ({ turno, deshabilitado, onCupos, onQuitar }) => {
  const [cupos, setCupos] = useState(String(turno.cupos));
  const [confirmando, setConfirmando] = useState(false);
  const { ocupado, error, correr } = useOperacion();
  const cambiado = Number(cupos) !== turno.cupos && cupos !== '';

  const guardar = () => correr('cupos', () => onCupos(turno, Number(cupos)));
  const quitar = async () => {
    const ok = await correr('quitar', () => onQuitar(turno));
    if (!ok) setConfirmando(false);
  };

  return (
    <div className="gm-puesto-edicion" onClick={(e) => e.stopPropagation()}>
      <label className="gm-cupos-edicion">
        <span>Cupos</span>
        <input
          type="number"
          min={1}
          max={999}
          className="gm-input gm-input-cupos"
          value={cupos}
          onChange={(e) => setCupos(e.target.value)}
          onKeyDown={(e) => e.key === 'Enter' && cambiado && guardar()}
          disabled={deshabilitado || Boolean(ocupado)}
          aria-label={`Cupos de ${turno.puesto}`}
        />
      </label>
      {cambiado && (
        <BotonCargando
          className="gm-btn-icono"
          title="Guardar cupos"
          cargando={ocupado === 'cupos'}
          textoCargando={null}
          disabled={deshabilitado}
          onClick={guardar}
        >
          <i className="bi bi-check-lg"></i>
        </BotonCargando>
      )}
      {confirmando ? (
        <>
          <BotonCargando
            className="gm-btn gm-btn-peligro"
            cargando={ocupado === 'quitar'}
            textoCargando="Quitando..."
            disabled={deshabilitado}
            onClick={quitar}
          >
            Quitar puesto
          </BotonCargando>
          <button type="button" className="gm-btn" onClick={() => setConfirmando(false)}>
            Cancelar
          </button>
        </>
      ) : (
        <button
          type="button"
          className="gm-btn-icono"
          title="Quitar este puesto de la faena"
          disabled={deshabilitado}
          onClick={() => setConfirmando(true)}
        >
          <i className="bi bi-trash"></i>
        </button>
      )}
      {error && <span className="gm-error-local">{error}</span>}
    </div>
  );
};

const AgregarPuesto = ({ faena, puestos, maquinarias, ocupados, deshabilitado, onAgregar }) => {
  const [abierto, setAbierto] = useState(false);
  const [form, setForm] = useState({ id_puesto: '', cupos: '1', id_maquinaria_req: '' });
  const { ocupado, error, correr } = useOperacion();
  const libres = puestos.filter((p) => !ocupados.has(p.id_puesto));

  const enviar = async (e) => {
    e.preventDefault();
    const ok = await correr('agregar', () =>
      onAgregar({
        id_faena: faena.id_faena,
        id_puesto: Number(form.id_puesto),
        cupos: Number(form.cupos),
        id_maquinaria_req: form.id_maquinaria_req ? Number(form.id_maquinaria_req) : null,
      })
    );
    if (ok) {
      setForm({ id_puesto: '', cupos: '1', id_maquinaria_req: '' });
      setAbierto(false);
    }
  };

  if (!abierto) {
    return (
      <button
        type="button"
        className="gm-btn gm-btn-agregar"
        disabled={deshabilitado}
        onClick={() => setAbierto(true)}
      >
        <i className="bi bi-plus-lg"></i> Agregar puesto
      </button>
    );
  }

  return (
    <form className="gm-form-linea" onSubmit={enviar}>
      <select
        className="gm-input"
        aria-label="Puesto"
        value={form.id_puesto}
        onChange={(e) => setForm({ ...form, id_puesto: e.target.value })}
        required
      >
        <option value="">Puesto…</option>
        {libres.map((p) => (
          <option key={p.id_puesto} value={p.id_puesto}>
            {p.nombre_puesto}
          </option>
        ))}
      </select>
      <input
        type="number"
        min={1}
        max={999}
        className="gm-input gm-input-cupos"
        aria-label="Cupos"
        value={form.cupos}
        onChange={(e) => setForm({ ...form, cupos: e.target.value })}
        required
      />
      <select
        className="gm-input gm-input-chico"
        aria-label="Máquina requerida"
        value={form.id_maquinaria_req}
        onChange={(e) => setForm({ ...form, id_maquinaria_req: e.target.value })}
      >
        <option value="">Sin máquina</option>
        {maquinarias.map((m) => (
          <option key={m.id_maquinaria} value={m.id_maquinaria}>
            {m.nombre_maquinaria}
          </option>
        ))}
      </select>
      <BotonCargando
        type="submit"
        className="gm-btn gm-btn-primario"
        cargando={ocupado === 'agregar'}
        textoCargando="Agregando..."
        disabled={deshabilitado || !form.id_puesto}
      >
        Agregar
      </BotonCargando>
      <button type="button" className="gm-btn" onClick={() => setAbierto(false)}>
        Cancelar
      </button>
      {error && <span className="gm-error-local">{error}</span>}
    </form>
  );
};

/**
 * Una faena del turno: cabecera editable (nombre, área, orden, eliminar), sus
 * puestos (children) y "Agregar puesto".
 */
const FaenaMalla = ({
  faena,
  areas,
  puestos,
  maquinarias,
  puestosOcupados,
  esPrimera,
  esUltima,
  deshabilitado,
  onEditar,
  onMover,
  onEliminar,
  onAgregarPuesto,
  children,
}) => {
  const [editando, setEditando] = useState(false);
  const [nombre, setNombre] = useState(faena.nombre);
  const [confirmarEliminar, setConfirmarEliminar] = useState(false);
  const { ocupado, error, setError, correr } = useOperacion();
  const bloqueado = deshabilitado || Boolean(ocupado);

  const guardarNombre = async (e) => {
    e.preventDefault();
    if (nombre.trim() === faena.nombre) {
      setEditando(false);
      return;
    }
    if (await correr('nombre', () => onEditar(faena, { nombre }))) setEditando(false);
  };

  const cancelarEliminar = useCallback(() => setConfirmarEliminar(false), []);
  const eliminar = async () => {
    await correr('eliminar', () => onEliminar(faena));
    // Si el backend lo bloquea (asignaciones), el mensaje queda en la faena.
    setConfirmarEliminar(false);
  };

  return (
    <div className="gm-area gm-faena">
      <ModalConfirmacion
        abierto={confirmarEliminar}
        variante="rechazar"
        titulo={`¿Eliminar la faena "${faena.nombre}"?`}
        mensaje="Se eliminan también sus puestos. Solo es posible si no tiene asignaciones."
        textoConfirmar="Eliminar"
        cargando={ocupado === 'eliminar'}
        onConfirmar={eliminar}
        onCancelar={cancelarEliminar}
      />

      <div className="gm-faena-cabecera">
        {editando ? (
          <form className="gm-form-linea" onSubmit={guardarNombre}>
            <input
              className="gm-input"
              aria-label="Nombre de la faena"
              maxLength={100}
              value={nombre}
              onChange={(e) => setNombre(e.target.value)}
              autoFocus
            />
            <BotonCargando
              type="submit"
              className="gm-btn gm-btn-primario"
              cargando={ocupado === 'nombre'}
              textoCargando="Guardando..."
              disabled={bloqueado || !nombre.trim()}
            >
              Guardar
            </BotonCargando>
            <button
              type="button"
              className="gm-btn"
              onClick={() => {
                setNombre(faena.nombre);
                setEditando(false);
                setError('');
              }}
            >
              Cancelar
            </button>
          </form>
        ) : (
          <h3 className="gm-area-titulo gm-faena-nombre">
            {faena.nombre}
            <button
              type="button"
              className="gm-btn-icono"
              title="Renombrar faena"
              disabled={bloqueado}
              onClick={() => {
                setNombre(faena.nombre);
                setEditando(true);
              }}
            >
              <i className="bi bi-pencil"></i>
            </button>
          </h3>
        )}

        <div className="gm-faena-acciones">
          <SelectorArea
            areas={areas}
            valor={faena.id_area}
            disabled={bloqueado}
            etiqueta={`Área general de ${faena.nombre}`}
            onChange={(id_area) => correr('area', () => onEditar(faena, { id_area }))}
          />
          <button
            type="button"
            className="gm-btn-icono"
            title="Subir faena"
            disabled={bloqueado || esPrimera}
            onClick={() => correr('mover', () => onMover(faena, -1))}
          >
            <i className="bi bi-arrow-up"></i>
          </button>
          <button
            type="button"
            className="gm-btn-icono"
            title="Bajar faena"
            disabled={bloqueado || esUltima}
            onClick={() => correr('mover', () => onMover(faena, 1))}
          >
            <i className="bi bi-arrow-down"></i>
          </button>
          <button
            type="button"
            className="gm-btn-icono gm-btn-icono-peligro"
            title="Eliminar faena"
            disabled={bloqueado}
            onClick={() => setConfirmarEliminar(true)}
          >
            <i className="bi bi-trash"></i>
          </button>
        </div>
      </div>

      {error && (
        <div className="gm-alerta gm-alerta-local">
          <i className="bi bi-exclamation-octagon"></i> {error}
        </div>
      )}

      {children}

      <AgregarPuesto
        faena={faena}
        puestos={puestos}
        maquinarias={maquinarias}
        ocupados={puestosOcupados}
        deshabilitado={deshabilitado}
        onAgregar={onAgregarPuesto}
      />
    </div>
  );
};

/** "+ Agregar faena" al final del turno: nombre y área general opcional. */
export const NuevaFaena = ({ areas, deshabilitado, onCrear }) => {
  const [abierto, setAbierto] = useState(false);
  const [nombre, setNombre] = useState('');
  const [idArea, setIdArea] = useState(null);
  const { ocupado, error, correr } = useOperacion();

  const enviar = async (e) => {
    e.preventDefault();
    if (await correr('crear', () => onCrear({ nombre, id_area: idArea }))) {
      setNombre('');
      setIdArea(null);
      setAbierto(false);
    }
  };

  if (!abierto) {
    return (
      <button
        type="button"
        className="gm-btn gm-btn-agregar"
        disabled={deshabilitado}
        onClick={() => setAbierto(true)}
      >
        <i className="bi bi-plus-circle"></i> Agregar faena
      </button>
    );
  }

  return (
    <form className="gm-form-linea gm-nueva-faena" onSubmit={enviar}>
      <input
        className="gm-input"
        aria-label="Nombre de la nueva faena"
        placeholder='Ej: "Buque María", "Terminal 1"'
        maxLength={100}
        value={nombre}
        onChange={(e) => setNombre(e.target.value)}
        autoFocus
        required
      />
      <SelectorArea areas={areas} valor={idArea} onChange={setIdArea} />
      <BotonCargando
        type="submit"
        className="gm-btn gm-btn-primario"
        cargando={ocupado === 'crear'}
        textoCargando="Creando..."
        disabled={deshabilitado || !nombre.trim()}
      >
        Crear faena
      </BotonCargando>
      <button type="button" className="gm-btn" onClick={() => setAbierto(false)}>
        Cancelar
      </button>
      {error && <span className="gm-error-local">{error}</span>}
    </form>
  );
};

export default FaenaMalla;
