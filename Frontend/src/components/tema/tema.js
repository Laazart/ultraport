// Tema claro/oscuro. El valor inicial lo pone el script de index.html antes de
// pintar; aquí se lee, se cambia y se guarda. Las variables están en styles/tema.css.

const CLAVE = 'tema';
const TEMAS = ['claro', 'oscuro'];
const consulta = () => window.matchMedia?.('(prefers-color-scheme: light)');

const leerGuardado = () => {
  try {
    const valor = localStorage.getItem(CLAVE);
    return TEMAS.includes(valor) ? valor : null;
  } catch {
    return null; // localStorage bloqueado (modo privado, políticas del navegador)
  }
};

const temaDelSistema = () => (consulta()?.matches ? 'claro' : 'oscuro');

export const temaActual = () =>
  document.documentElement.getAttribute('data-tema') ?? leerGuardado() ?? temaDelSistema();

const suscriptores = new Set();

const aplicar = (tema) => {
  document.documentElement.setAttribute('data-tema', tema);
  suscriptores.forEach((fn) => fn());
};

export const cambiarTema = (tema) => {
  try {
    localStorage.setItem(CLAVE, tema);
  } catch {
    // Sin almacenamiento: el cambio vale solo para esta visita.
  }
  aplicar(tema);
};

// Mientras el usuario no elija, sigue la preferencia del sistema si cambia.
export const suscribirTema = (fn) => {
  suscriptores.add(fn);
  const mq = consulta();
  const alCambiarSistema = () => {
    if (!leerGuardado()) aplicar(temaDelSistema());
  };
  mq?.addEventListener?.('change', alCambiarSistema);
  return () => {
    suscriptores.delete(fn);
    mq?.removeEventListener?.('change', alCambiarSistema);
  };
};
