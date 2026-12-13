import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { BrowserRouter, Routes, Route } from 'react-router-dom'
import NoEncontrado from './pages/noEncontrado/NoEncontrado.jsx'
import App from './App.jsx'
import Login from './pages/login/Login'
import Home from './pages/home/Home'
import NotificarInasistencia from './pages/notificarInasistencia/notificarInasistencia'
import MallaDeTurnos from './pages/mallaDeTurnos/mallaDeTurnos'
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
        <Route path="/home" element={<Home />} />
        <Route path="/notificaciones" element={<NotificarInasistencia />} />
        <Route path="/malla" element={<MallaDeTurnos />} />
        <Route path="/usuarios" element={<GestionDeUsuarios />} />
        <Route path="/reportes" element={<ReportesYExportacion />} />
        <Route path="/olvide-contrasena" element={<SolicitarRecuperacion />} />
        <Route path="/resetear-password" element={<RestablecerPassword />} />
        <Route path="/usuarios/ver/:id" element={<VerUsuario />} />
        <Route path="/mi-perfil" element={<MiPerfil />} />
        <Route path="/usuarios/nuevo" element={<FormularioUsuario />} />
        <Route path="/usuarios/editar/:id" element={<FormularioUsuario />} />
        <Route path="/malla/gestion" element={<GestionMalla />} />
        <Route path="/horario" element={<VisualizacionHorario />} />
        <Route path="/auditoria" element={<Auditoria />} />
        <Route path="*" element={<NoEncontrado />} />
      </Routes>
    </BrowserRouter>
  </StrictMode>,
)
