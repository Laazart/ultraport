import useTema from './useTema';

// El SVG del logo trae las letras en blanco fijo (no se pueden teñir con CSS
// dentro de un <img>): en el tema claro se usa la copia con letras azul marino.
const LOGOS = {
  oscuro: '/logo/logo-ultraport-color.svg',
  claro: '/logo/logo-ultraport-color-oscuro.svg',
};

const LogoUltraport = () => {
  const { tema } = useTema();
  return <img src={LOGOS[tema] ?? LOGOS.oscuro} alt="Ultraport" className="up-logo" />;
};

export default LogoUltraport;
