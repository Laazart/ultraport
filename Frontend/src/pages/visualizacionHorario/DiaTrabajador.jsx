import TicketTurno from './TicketTurno';

// Estados de un día del trabajador (los define el backend).
const ESTADOS_DIA = {
  descanso: { icono: 'bi-cup-hot', texto: 'Descanso' },
  no_publicada: { icono: 'bi-hourglass-split', texto: 'No publicado' },
  sin_malla: { icono: 'bi-calendar-x', texto: 'Sin horario' },
};

// Contenido de un día del trabajador: sus tickets o "Descanso", "No publicado"
// o "Sin horario"; y la salida del nocturno que empezó el día anterior.
const DiaTrabajador = ({ dia, bloques, compacto = false }) => {
  if (!dia) return null;
  const estado = ESTADOS_DIA[dia.estado];
  return (
    <div className={`hor-dia-contenido ${compacto ? 'compacto' : ''}`}>
      {dia.sale_de_nocturno && (
        <div className="hor-dia-nota" title={`Sales del turno nocturno a las ${dia.sale_de_nocturno}`}>
          <i className="bi bi-moon-stars"></i>{' '}
          {compacto ? `Sales ${dia.sale_de_nocturno}` : `Sales del turno nocturno a las ${dia.sale_de_nocturno}`}
        </div>
      )}
      {dia.turnos.length > 0 ? (
        dia.turnos.map((t) => (
          <TicketTurno
            key={`${t.id_bloque}-${t.faena}-${t.funcion}`}
            orden={t.orden}
            bloque={bloques[t.id_bloque] ?? t}
            faena={t.faena}
            area={t.area}
            funcion={t.funcion}
            maquina={t.maquina}
            compacto={compacto}
          />
        ))
      ) : (
        <div className={`hor-dia-estado ${dia.estado}`}>
          <i className={`bi ${estado?.icono ?? 'bi-dash-circle'}`}></i>
          <span>{estado?.texto ?? dia.estado}</span>
        </div>
      )}
    </div>
  );
};

export default DiaTrabajador;
