import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { BrowserRouter, Routes, Route } from 'react-router-dom'
import NoEncontrado from './pages/noEncontrado/NoEncontrado.jsx'
import App from './App.jsx'
import Login from './pages/login/Login'
import Home from './pages/home/Home'
import NotificarInasistencia from './pages/notificarInasistencia/notificarInasistencia'
import GestionDeUsuarios from './pages/gestionDeUsuarios/GestionDeUsuarios'
import ReportesYExportacion from './pages/reportesExportacion/ReportesYExportacion'
import VerUsuario from './pages/gestionDeUsuarios/VerUsuario'
import MiPerfil from './pages/gestionDeUsuarios/MiPerfil'
import FormularioUsuario from './pages/gestionDeUsuarios/FormularioUsuario'
import SolicitarRecuperacion from './pages/login/SolicitarRecuperacion';
import RestablecerPassword from './pages/login/RestablecerPassword';
import GestionMalla from './pages/mallaDeTurnos/gestionMalla';
import VisualizacionHorario from './pages/visualizacionHorario/visualizacionHorario';
import Auditoria from './pages/auditoria/Auditoria';
import RutaProtegida from './components/RutaProtegida.jsx';

import 'bootstrap/dist/css/bootstrap.min.css'
import 'bootstrap-icons/font/bootstrap-icons.css'
import './styles/tema.css'
import 'bootstrap/dist/js/bootstrap.bundle.min.js'

createRoot(document.getElementById('root')).render(
  <StrictMode>
    <BrowserRouter>
      <Routes>
        <Route path="/" element={<App />} />
        <Route path="/login" element={<Login />} />
        <Route path="/home" element={<RutaProtegida><Home /></RutaProtegida>} />
        <Route path="/notificaciones" element={<RutaProtegida><NotificarInasistencia /></RutaProtegida>} />
        <Route path="/usuarios" element={<RutaProtegida rolesPermitidos={[1, 2]}><GestionDeUsuarios /></RutaProtegida>} />
        <Route path="/reportes" element={<RutaProtegida rolesPermitidos={[1, 2]}><ReportesYExportacion /></RutaProtegida>} />
        <Route path="/olvide-contrasena" element={<SolicitarRecuperacion />} />
        <Route path="/resetear-password" element={<RestablecerPassword />} />
        <Route path="/usuarios/ver/:id" element={<RutaProtegida rolesPermitidos={[1, 2]}><VerUsuario /></RutaProtegida>} />
        <Route path="/mi-perfil" element={<RutaProtegida><MiPerfil /></RutaProtegida>} />
        <Route path="/usuarios/nuevo" element={<RutaProtegida rolesPermitidos={[1, 2]}><FormularioUsuario /></RutaProtegida>} />
        <Route path="/usuarios/editar/:id" element={<RutaProtegida rolesPermitidos={[1, 2]}><FormularioUsuario /></RutaProtegida>} />
        <Route path="/malla/gestion" element={<RutaProtegida rolesPermitidos={[2]}><GestionMalla /></RutaProtegida>} />
        <Route path="/horario" element={<RutaProtegida><VisualizacionHorario /></RutaProtegida>} />
        <Route path="/auditoria" element={<RutaProtegida rolesPermitidos={[1, 2]}><Auditoria /></RutaProtegida>} />
        <Route path="*" element={<NoEncontrado />} />
      </Routes>
    </BrowserRouter>
  </StrictMode>,
)