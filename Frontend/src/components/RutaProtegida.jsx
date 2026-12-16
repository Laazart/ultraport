import { useEffect } from 'react';
import { Navigate, useNavigate } from 'react-router-dom';
import authService from '../services/auth';

const tokenExpirado = (token) => {
  try {
    const parte = token.split('.')[1];
    if (!parte) return true;
    const base64 = parte.replace(/-/g, '+').replace(/_/g, '/');
    const conRelleno = base64.padEnd(Math.ceil(base64.length / 4) * 4, '=');
    const { exp } = JSON.parse(atob(conRelleno));
    return !Number.isFinite(exp) || exp * 1000 <= Date.now();
  } catch {
    return true;
  }
};

const leerUsuario = () => {
  try {
    return authService.getCurrentUser();
  } catch {
    return null;
  }
};

const limpiarSesion = () => {
  localStorage.removeItem('access_token');
  localStorage.removeItem('refresh_token');
  localStorage.removeItem('usuario');
};

const RutaProtegida = ({ children, rolesPermitidos }) => {
  const navigate = useNavigate();
  const token = authService.getAccessToken();
  const usuario = leerUsuario();
  const expiro = Boolean(token) && tokenExpirado(token);
  const sesionValida = Boolean(token && usuario && !expiro);

  useEffect(() => {
    if (!sesionValida) limpiarSesion();
  }, [sesionValida]);

  useEffect(() => {
    const alExpirarSesion = () => navigate('/login', { replace: true });
    window.addEventListener('auth:expired', alExpirarSesion);
    return () => window.removeEventListener('auth:expired', alExpirarSesion);
  }, [navigate]);

  if (!sesionValida) return <Navigate to="/login" replace />;

  if (
    rolesPermitidos &&
    !rolesPermitidos.includes(Number(usuario.id_rol))
  ) {
    return <Navigate to="/home" replace />;
  }

  return children;
};

export default RutaProtegida;