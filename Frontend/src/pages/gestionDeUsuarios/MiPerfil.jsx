import { useEffect, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import authService from '../../services/auth';
import userService from '../../services/userService';
import TextoRol from '../../components/TextoRol';
import { esTimeout, MENSAJE_TIMEOUT } from '../../services/api';
import './GestionDeUsuarios.css';
import BotonTema from '../../components/tema/BotonTema';
import LogoUltraport from '../../components/tema/LogoUltraport';

const formatoFecha = (iso) => (iso ? iso.split('-').reverse().join('-') : 'Sin vencimiento');

const MiPerfil = () => {
  const navigate = useNavigate();
  const [usuarioData, setUsuarioData] = useState(null);
  const [competencias, setCompetencias] = useState(null);
  const [error, setError] = useState(null);
  const [cargando, setCargando] = useState(true);

  useEffect(() => {
    const cargarPerfil = async () => {
      const usuarioActual = authService.getCurrentUser();
      if (!usuarioActual) {
        navigate('/login');
        return;
      }

      try {
        const perfil = await userService.getMiPerfil();
        setUsuarioData(perfil.usuario);
        setCompetencias(perfil.competencias);
      } catch (err) {
        setError(esTimeout(err) ? MENSAJE_TIMEOUT : 'No se pudo cargar la información de tu perfil.');
      } finally {
        setCargando(false);
      }
    };
    cargarPerfil();
  }, [navigate]);

  const nombreRol = usuarioData?.nombre_rol ?? 'Rol no asignado';
  const contrato = competencias?.contrato;

  return (
    <div className="up-shell">
      <div className="up-topbar">
        <div className="up-brand">
          <LogoUltraport />
          <span className="sub">Panel de Turnos<TextoRol /></span>
        </div>
        <div className="up-user"><BotonTema /></div>
      </div>
      <div className="up-subbar">
        <button onClick={() => navigate('/home')} className="up-back">
          <i className="bi bi-arrow-left"></i> Volver al inicio
        </button>
      </div>
      <div className="up-hero mb-4">
        <h1>Mi Perfil</h1>
        <p>Información de tu cuenta y competencias registradas</p>
      </div>
      <div className="up-dashboard-container" style={{ maxWidth: '800px' }}>
        <div className="up-table-wrapper p-4 p-md-5" style={{ textAlign: 'left' }}>
          {error && <div className="alert alert-danger up-alerta-error">{error}</div>}
          {cargando ? (
            <div className="text-center py-5 text-light">
              <div className="spinner-border text-warning mb-3" role="status"></div>
              <div>Cargando tu perfil...</div>
            </div>
          ) : usuarioData && (
            <>
              <div className="d-flex flex-column flex-md-row align-items-center align-items-md-start gap-4 mb-5 pb-4 up-separador-abajo">
                <div className="d-flex align-items-center justify-content-center flex-shrink-0 up-avatar">
                  <i className="bi bi-person-fill"></i>
                </div>
                <div className="text-center text-md-start">
                  <h3 className="text-light mb-1" style={{ fontSize: '24px', fontWeight: 'bold' }}>
                    {usuarioData.nombres} {usuarioData.apellidos}
                  </h3>
                  <p className="up-txt-suave" style={{ fontSize: '16px', margin: 0 }}>{nombreRol}</p>
                </div>
              </div>
              <div className="row mb-4">
                <div className="col-md-6">
                  <label className="up-etiqueta d-block">RUT</label>
                  <div className="up-valor">{usuarioData.rut}</div>
                </div>
                <div className="col-md-6 mt-3 mt-md-0">
                  <label className="up-etiqueta d-block">Correo Electrónico</label>
                  <div className="up-valor">{usuarioData.correo}</div>
                </div>
              </div>
              <div className="row mb-4">
                <div className="col-md-6">
                  <label className="up-etiqueta d-block">Rol del Sistema</label>
                  <div className="up-valor"><i className="bi bi-shield-check me-2 text-warning"></i>{nombreRol}</div>
                </div>
                <div className="col-md-6 mt-3 mt-md-0">
                  <label className="up-etiqueta d-block">Contrato Asignado</label>
                  <div className="up-valor">
                    {contrato ? <>
                      <i className="bi bi-file-earmark-text me-2 up-txt-info" />
                      {contrato.tipo_display}{contrato.modalidad && ` · ${contrato.modalidad}`}
                      <div className="up-txt-suave" style={{ fontSize: '13px', marginTop: '4px' }}>
                        Turno {contrato.turno_habitual} · {contrato.horas_semanales_pactadas} h/semana
                        {contrato.fecha_termino && ` · termina ${formatoFecha(contrato.fecha_termino)}`}
                      </div>
                    </> : <span className="up-txt-peligro"><i className="bi bi-exclamation-circle me-2" />Sin contrato asignado</span>}
                  </div>
                </div>
              </div>
              {competencias && <div className="mt-5 pt-4 up-separador-arriba">
                <h5 className="text-light mb-4">Competencias</h5>
                <div className="mb-4">
                  <label className="up-etiqueta d-block">Puestos</label>
                  <div className="up-valor">{competencias.puestos.length === 0 ? <span className="up-txt-suave">Sin puestos asignados</span> : <div className="d-flex flex-wrap gap-2">{competencias.puestos.map((puesto) => <span key={puesto.id_puesto} className="badge rounded-pill up-puesto-badge">{puesto.nombre_puesto}</span>)}</div>}</div>
                </div>
                <div className="mb-4">
                  <label className="up-etiqueta d-block">Licencias</label>
                  {competencias.licencias.length === 0 ? <div className="up-valor up-txt-suave">Sin licencias registradas</div> : <div className="up-valor"><table className="table table-sm table-borderless mb-0 up-ficha-tabla"><thead><tr><th>Tipo</th><th>Emisión</th><th>Vencimiento</th></tr></thead><tbody>{competencias.licencias.map((licencia) => <tr key={licencia.id_usuario_licencia} className={licencia.vencida ? 'vencida' : undefined}><td>{licencia.vencida && <i className="bi bi-exclamation-circle me-2" />}{licencia.nombre_licencia}</td><td>{formatoFecha(licencia.fecha_emision)}</td><td>{formatoFecha(licencia.fecha_vencimiento)}{licencia.vencida && ' · Vencida'}</td></tr>)}</tbody></table></div>}
                </div>
                <div className="mb-2">
                  <label className="up-etiqueta d-block">Maquinaria certificada</label>
                  {competencias.maquinarias.length === 0 ? <div className="up-valor up-txt-suave">Sin certificaciones registradas</div> : <div className="up-valor"><table className="table table-sm table-borderless mb-0 up-ficha-tabla"><thead><tr><th>Máquina</th><th>Vencimiento</th></tr></thead><tbody>{competencias.maquinarias.map((maquinaria) => <tr key={maquinaria.id_usuario_maquinaria} className={maquinaria.vencida ? 'vencida' : undefined}><td>{maquinaria.vencida && <i className="bi bi-exclamation-circle me-2" />}{maquinaria.nombre_maquinaria}</td><td>{formatoFecha(maquinaria.fecha_vencimiento)}{maquinaria.vencida && ' · Vencida'}</td></tr>)}</tbody></table></div>}
                </div>
              </div>}
            </>
          )}
        </div>
      </div>
    </div>
  );
};

export default MiPerfil;
