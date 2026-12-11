import useTema from './useTema';
import './BotonTema.css';

/**
 * Botón para alternar entre tema claro y oscuro. Muestra el ícono del tema al
 * que se cambia. `className` permite ubicarlo (p. ej. fijo en el login).
 */
const BotonTema = ({ className = '' }) => {
  const { tema, alternar } = useTema();
  const etiqueta = tema === 'claro' ? 'Cambiar a modo oscuro' : 'Cambiar a modo claro';

  return (
    <button
      type="button"
      className={`up-tema ${className}`.trim()}
      onClick={alternar}
      aria-label={etiqueta}
      title={etiqueta}
    >
      <i className={`bi ${tema === 'claro' ? 'bi-moon-stars' : 'bi-sun'}`} aria-hidden="true"></i>
    </button>
  );
};

export default BotonTema;
