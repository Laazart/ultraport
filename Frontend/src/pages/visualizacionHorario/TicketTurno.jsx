import { claseTurno, horasBloque } from './horarioUtil';

// Un turno asignado (RF-14). La hora no se muestra (todos la conocen): queda en
// el tooltip, en el aria-label y en la leyenda de colores.
// Completa: círculo con el turno, faena en negrita, área y, si llegan, función
// y máquina. Compacta (mes, celdas angostas): círculo y faena con "…".
const TicketTurno = ({ orden, bloque, faena, area, funcion, maquina, compacto = false }) => {
  const areaVisible = area && area !== faena ? area : null;
  const extra = [funcion, maquina].filter(Boolean).join(' · ');
  const partes = [`${orden}° turno`, horasBloque(bloque), faena, areaVisible && `área ${areaVisible}`, funcion, maquina]
    .filter(Boolean);

  return (
    <div
      role="group"
      aria-label={partes.join(', ')}
      title={partes.join(' · ')}
      className={`hor-ticket ${claseTurno(orden)} ${compacto ? 'compacto' : ''}`}
    >
      <span className="hor-ticket-numero" aria-hidden="true">{orden}°</span>
      <span className="hor-ticket-cuerpo" aria-hidden="true">
        <span className="hor-ticket-faena">{faena}</span>
        {!compacto && areaVisible && <span className="hor-ticket-area">{areaVisible}</span>}
        {!compacto && extra && <span className="hor-ticket-extra">{extra}</span>}
      </span>
    </div>
  );
};

export default TicketTurno;
