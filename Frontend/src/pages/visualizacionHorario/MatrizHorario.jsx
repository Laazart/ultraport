import { Fragment, useState } from 'react';
import { diaCorto } from '../../utils/fechas';
import TicketTurno from './TicketTurno';
import { claseTurno, indexarBloques, normalizar } from './horarioUtil';

// Matriz del encargado y el administrador (RF-14): una fila por (función,
// trabajador), una columna por día y los tickets de cada turno en la celda.
// Solo código y nombre: el backend no envía otros datos personales.

const DIAS_TICKET_COMPLETO = 7;

const MarcaDia = ({ dia }) => {
  if (!dia.malla) return <span className="hor-matriz-marca muted">Sin malla</span>;
  if (dia.publicada) return null;
  return dia.visible
    ? <span className="hor-matriz-marca borrador">Borrador</span>
    : <span className="hor-matriz-marca muted">No publicada</span>;
};

// Filtro en el navegador: por turno (solo sus tickets) y por nombre o código.
const filtrar = (matriz, turno, texto) => {
  const q = normalizar(texto);
  const coincide = (t) => !q || normalizar(t.nombre).includes(q) || t.codigo.includes(q);
  return matriz
    .map((grupo) => ({
      ...grupo,
      trabajadores: grupo.trabajadores
        .filter(coincide)
        .map((t) => (turno ? { ...t, turnos: t.turnos.map((dia) => dia.filter((x) => x.orden === turno)) } : t))
        .filter((t) => !turno || t.turnos.some((dia) => dia.length > 0)),
    }))
    .filter((grupo) => grupo.trabajadores.length > 0);
};

// Total por día y turno de lo que se muestra (respeta el filtro).
const totales = (grupos, cantidadDias) =>
  Array.from({ length: cantidadDias }, (_, i) => {
    const porOrden = {};
    grupos
      .filter((g) => !g.sin_turnos)
      .forEach((g) =>
        g.trabajadores.forEach((t) =>
          t.turnos[i].forEach((ticket) => {
            porOrden[ticket.orden] = (porOrden[ticket.orden] ?? 0) + 1;
          }),
        ),
      );
    return porOrden;
  });

const MatrizHorario = ({ data, hoy }) => {
  const { dias, bloques, matriz } = data;
  const [turno, setTurno] = useState(null);
  const [texto, setTexto] = useState('');
  const porBloque = indexarBloques(bloques);
  const borradores = dias.filter((d) => d.malla && !d.publicada && d.visible);
  const grupos = filtrar(matriz, turno, texto);
  const sumas = totales(grupos, dias.length);
  const total = matriz.reduce((n, g) => n + g.trabajadores.length, 0);
  const mostrados = grupos.reduce((n, g) => n + g.trabajadores.length, 0);
  const hayFiltro = Boolean(turno) || texto.trim() !== '';
  // Hasta una semana caben tickets completos; en el mes o rangos largos, compactos.
  const compacta = dias.length > DIAS_TICKET_COMPLETO;

  const claseDia = (dia) =>
    [dia.fecha === hoy ? 'hoy' : '', dia.visible ? '' : 'oculta'].filter(Boolean).join(' ');

  return (
    <>
      {data.puede_editar && borradores.length > 0 && (
        <div className="hor-aviso">
          <i className="bi bi-exclamation-triangle"></i>
          <span>
            <strong>Borrador:</strong> {borradores.map((d) => diaCorto(d.fecha)).join(', ')}{' '}
            {borradores.length === 1 ? 'aún no está publicado' : 'aún no están publicados'}. Los trabajadores todavía no lo ven.
          </span>
        </div>
      )}

      <div className="hor-filtros" role="search">
        <div className="hor-filtro-turnos" role="group" aria-label="Filtrar por turno">
          <button
            type="button"
            className={`hor-chip ${turno === null ? 'activo' : ''}`}
            aria-pressed={turno === null}
            onClick={() => setTurno(null)}
          >
            Todos
          </button>
          {bloques.map((b) => (
            <button
              key={b.id_bloque}
              type="button"
              className={`hor-chip hor-chip-turno ${claseTurno(b.orden)} ${turno === b.orden ? 'activo' : ''}`}
              aria-pressed={turno === b.orden}
              onClick={() => setTurno(turno === b.orden ? null : b.orden)}
            >
              {b.orden}° turno
            </button>
          ))}
        </div>
        <input
          type="search"
          className="form-control hor-input hor-buscar"
          placeholder="Buscar por nombre o código"
          aria-label="Buscar trabajador por nombre o código"
          value={texto}
          onChange={(e) => setTexto(e.target.value)}
        />
        <span className="hor-muted hor-filtro-cuenta">
          {hayFiltro ? `${mostrados} de ${total} trabajadores` : `${total} trabajadores`}
        </span>
      </div>

      {grupos.length === 0 ? (
        <div className="hor-panel">
          <div className="hor-vacio">
            <i className="bi bi-people"></i>
            <p>{hayFiltro ? 'Ningún trabajador coincide con el filtro.' : 'No hay trabajadores para mostrar en este período.'}</p>
            {hayFiltro && (
              <button
                type="button"
                className="hor-chip"
                onClick={() => {
                  setTurno(null);
                  setTexto('');
                }}
              >
                Limpiar filtro
              </button>
            )}
          </div>
        </div>
      ) : (
        <div className="hor-matriz-scroll">
          <table className={`hor-matriz hor-matriz-tickets ${compacta ? 'compacta' : 'completa'}`}>
            <thead>
              <tr>
                <th className="fija codigo">Código</th>
                <th className="fija nombre">Nombre</th>
                {dias.map((d) => (
                  <th key={d.fecha} className={`dia ${claseDia(d)}`}>
                    <div>{diaCorto(d.fecha)}</div>
                    <MarcaDia dia={d} />
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {grupos.map((grupo) => (
                <Fragment key={grupo.funcion}>
                  <tr className={`grupo ${grupo.sin_turnos ? 'sin-turnos' : ''}`}>
                    <th colSpan={2 + dias.length}>
                      <span className="hor-matriz-grupo">
                        {grupo.funcion}
                        <span className="hor-matriz-cuenta">{grupo.trabajadores.length}</span>
                      </span>
                    </th>
                  </tr>
                  {grupo.trabajadores.map((t) => (
                    <tr key={`${grupo.funcion}-${t.codigo}`} className={grupo.sin_turnos ? 'sin-turnos' : ''}>
                      <td className="fija codigo">{t.codigo}</td>
                      <td className="fija nombre">{t.nombre}</td>
                      {t.turnos.map((tickets, i) => (
                        <td key={dias[i].fecha} className={`celda ${claseDia(dias[i])}`}>
                          {tickets.map((ticket) => (
                            <TicketTurno
                              key={`${ticket.id_bloque}-${ticket.faena}`}
                              orden={ticket.orden}
                              bloque={porBloque[ticket.id_bloque]}
                              faena={ticket.faena}
                              area={ticket.area}
                              maquina={ticket.maquina}
                              compacto={compacta}
                            />
                          ))}
                        </td>
                      ))}
                    </tr>
                  ))}
                </Fragment>
              ))}
            </tbody>
            <tfoot>
              <tr>
                <th className="fija codigo"></th>
                <th className="fija nombre">Total por turno</th>
                {sumas.map((porOrden, i) => (
                  <td key={dias[i].fecha} className={`celda total ${claseDia(dias[i])}`}>
                    <div className="hor-totales">
                      {bloques
                        .filter((b) => porOrden[b.orden])
                        .map((b) => (
                          <span key={b.id_bloque} className={`hor-total ${claseTurno(b.orden)}`} title={`${b.orden}° turno`}>
                            {b.orden}° · {porOrden[b.orden]}
                          </span>
                        ))}
                    </div>
                  </td>
                ))}
              </tr>
            </tfoot>
          </table>
        </div>
      )}
    </>
  );
};

export default MatrizHorario;
