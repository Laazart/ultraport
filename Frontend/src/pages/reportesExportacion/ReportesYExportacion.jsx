import { useEffect, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import authService from '../../services/auth';
import TextoRol from '../../components/TextoRol';
import PanelReporteInasistencias from '../../components/reporteInasistencias/PanelReporteInasistencias';
import PanelReporteMalla from '../../components/reporteMalla/PanelReporteMalla';
import '../home/home.css';
import '../mallaDeTurnos/gestionMalla.css';
import './ReportesYExportacion.css';
import BotonTema from '../../components/tema/BotonTema';
import LogoUltraport from '../../components/tema/LogoUltraport';

const RUTA_HOME = '/home';
// Mismos roles que muestran el módulo en Home.
const ROLES_REPORTES = [1, 2]; // Administrador, Planificador

const ReportesYExportacion = () => {
  const [usuario, setUsuario] = useState(null);
  const navigate = useNavigate();

  useEffect(() => {
    const currentUser = authService.getCurrentUser();
    if (!currentUser) {
      navigate('/login');
      return;
    }
    if (!ROLES_REPORTES.includes(Number(currentUser.id_rol))) {
      navigate(RUTA_HOME);
      return;
    }
    setUsuario(currentUser);
  }, [navigate]);

  const handleLogout = async () => {
    await authService.logout();
    navigate('/login');
  };

  return (
    <div className="up-shell">
      <div className="up-topbar">
        <div className="up-brand">
          <LogoUltraport />
          <span className="sub">Panel de Turnos<TextoRol /></span>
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

      <div className="up-subbar">
        <button onClick={() => navigate(RUTA_HOME)} className="up-back">
          <i className="bi bi-arrow-left"></i>
          Volver
        </button>
      </div>

      <div className="up-hero">
        <h1>Reportes y Exportación</h1>
        <p>Exporta horarios publicados e historial de inasistencias en PDF o Excel</p>
      </div>

      <div className="gm-contenedor">
        <section className="gm-panel rep-panel">
          <div className="gm-panel-titulo">
            <i className="bi bi-calendar3"></i> Horario publicado
          </div>
          <p className="gm-muted rep-descripcion">
            Malla definitiva agrupada por bloque, faena y puesto. La vista muestra lo
            mismo que el PDF y el Excel.
          </p>
          {usuario && <PanelReporteMalla />}
        </section>

        <section className="gm-panel rep-panel">
          <div className="gm-panel-titulo">
            <i className="bi bi-person-x"></i> Reporte de inasistencias
          </div>
          <p className="gm-muted rep-descripcion">
            Historial de ausencias registradas, filtrado por rango de fechas y estado.
            La tabla muestra lo mismo que el PDF y el Excel.
          </p>
          {usuario && <PanelReporteInasistencias />}
        </section>
      </div>
    </div>
  );
};

export default ReportesYExportacion;