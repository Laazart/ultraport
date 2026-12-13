import { useEffect, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import authService from '../../services/auth';
import './home.css';
import BotonTema from '../../components/tema/BotonTema';
import LogoUltraport from '../../components/tema/LogoUltraport';

const ROLES = {
  ADMINISTRADOR: 1,
  PLANIFICADOR: 2,
  TRABAJADOR: 3,
};

const MODULOS = [
  {
    id: 'notificaciones',
    icon: 'bi-calendar-x',
    titulo: 'Notificar Inasistencia',
    desc: 'Registrar aviso de no disponibilidad',
    ruta: '/notificaciones',
    rolesPermitidos: [ROLES.TRABAJADOR],
  },
  {
    id: 'gestion-inasistencias',
    icon: 'bi-clipboard-check',
    titulo: 'Gestión de Inasistencias',
    desc: 'Aprobar o rechazar avisos',
    ruta: '/notificaciones',
    rolesPermitidos: [ROLES.ADMINISTRADOR, ROLES.PLANIFICADOR],
  },
  {
    id: 'malla-gestion',
    icon: 'bi-calendar-plus',
    titulo: 'Gestión de Malla',
    desc: 'Crear y organizar la cuadrilla para los turnos del día',
    ruta: '/malla/gestion',
    rolesPermitidos: [ROLES.PLANIFICADOR],
  },
  {
    id: 'usuarios',
    icon: 'bi-people',
    titulo: 'Gestión de Usuarios',
    desc: 'Altas, bajas y roles del personal',
    ruta: '/usuarios',
    rolesPermitidos: [ROLES.ADMINISTRADOR, ROLES.PLANIFICADOR], 
  },
  {
    id: 'mi-perfil',
    icon: 'bi bi-person-circle',
    titulo: 'Mi Perfil',
    desc: 'Ver tu Perfil',
    ruta: "/mi-perfil",
    rolesPermitidos: [ROLES.ADMINISTRADOR, ROLES.PLANIFICADOR, ROLES.TRABAJADOR], 
  },
  {
    id: 'reportes',
    icon: 'bi-file-earmark-bar-graph',
    titulo: 'Reportes y Exportación',
    desc: 'Ausentismo y mallas históricas',
    ruta: '/reportes',
    rolesPermitidos: [ROLES.ADMINISTRADOR, ROLES.PLANIFICADOR],
  },
  {
    id: 'horario',
    icon: 'bi-calendar3',
    titulo: 'Horario del Día',
    desc: 'Asignaciones por turno y área',
    ruta: '/horario',
    rolesPermitidos: [ROLES.ADMINISTRADOR, ROLES.PLANIFICADOR, ROLES.TRABAJADOR],
  },
  {
    id: 'auditoria',
    icon: 'bi-shield-check',
    titulo: 'Auditoría',
    desc: 'Quién hizo qué y cuándo',
    ruta: '/auditoria',
    rolesPermitidos: [ROLES.ADMINISTRADOR, ROLES.PLANIFICADOR],
  },
];

const Home = () => {
  const [usuario, setUsuario] = useState(null);
  const navigate = useNavigate();

  useEffect(() => {
    const currentUser = authService.getCurrentUser();
    if (currentUser) {
      setUsuario(currentUser);
    } else {
      navigate('/login');
    }
  }, [navigate]);

  const handleLogout = async () => {
    await authService.logout();
    navigate('/login');
  };
  const handleModuloClick = (modulo) => {
    navigate(modulo.ruta);
  };
  const modulosDisponibles = usuario?.id_rol != null
    ? MODULOS.filter((modulo) =>
        modulo.rolesPermitidos.includes(Number(usuario.id_rol))
      )
    : [];

  return (
    <div className="up-shell">
      <div className="up-topbar">
        <div className="up-brand">
          <LogoUltraport />
          <span className="sub">Panel de Turnos{usuario?.rol ? `: ${usuario.rol}` : ''}</span>
        </div>

        <div className="up-user">
          {usuario && (
            <div className="who">
              <div className="name">{usuario.nombres} {usuario.apellidos}</div>
              <div className="rol">{usuario.rut}</div>
            </div>
          )}
          <BotonTema />
          <button onClick={handleLogout} className="up-logout">
            <i className="bi bi-box-arrow-right"></i>
            Cerrar sesión
          </button>
        </div>
      </div>

      <div className="up-hero">
        <h1>{usuario ? `Hola, ${usuario.nombres}` : 'Panel Principal'}</h1>
        <p>Selecciona un módulo para continuar</p>
      </div>

      <div className="up-grid">
        {modulosDisponibles.map((m) => (
          <div
            key={m.id}
            className="up-card"
            role="button"
            tabIndex={0}
            onClick={() => handleModuloClick(m)}
            onKeyDown={(e) => e.key === 'Enter' && handleModuloClick(m)}
          >
            <div className="icon">
              <i className={`bi ${m.icon}`}></i>
            </div>
            <div className="titulo">{m.titulo}</div>
            <div className="desc">{m.desc}</div>
          </div>
        ))}
      </div>
      {modulosDisponibles.length === 0 && usuario && (
        <div className="text-center mt-5 text-muted">
          <i className="bi bi-shield-lock" style={{fontSize: '2rem'}}></i>
          <p className="mt-3">Tu rol actual no tiene módulos asignados.</p>
        </div>
      )}
    </div>
  );
};

export default Home;