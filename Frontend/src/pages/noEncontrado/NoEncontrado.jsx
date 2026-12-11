import '../home/home.css'
import { Link } from 'react-router-dom'
import BotonTema from '../../components/tema/BotonTema'
import LogoUltraport from '../../components/tema/LogoUltraport'

export default function NoEncontrado() {
  return (
    <div className="up-shell">
      <div className="up-topbar">
        <div className="up-brand">
          <LogoUltraport />
          <span className="sub">Panel de Turnos</span>
        </div>
        <div className="up-user">
          <BotonTema />
        </div>
      </div>

      <div className="up-hero">
        <h1>Página no encontrada</h1>
        <p>La dirección que intentaste abrir no existe o fue movida.</p>
      </div>

      <div className="up-subbar">
        <Link to="/home" className="up-back">
          <i className="bi bi-arrow-left"></i>
          Volver al inicio
        </Link>
      </div>
    </div>
  )
}