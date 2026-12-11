import { useCallback, useSyncExternalStore } from 'react';
import { cambiarTema, suscribirTema, temaActual } from './tema';

const useTema = () => {
  const tema = useSyncExternalStore(suscribirTema, temaActual);
  const alternar = useCallback(() => cambiarTema(tema === 'claro' ? 'oscuro' : 'claro'), [tema]);
  return { tema, alternar };
};

export default useTema;
