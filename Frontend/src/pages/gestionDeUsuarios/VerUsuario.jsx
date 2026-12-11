import { useState, useEffect } from 'react';
import { useNavigate, useParams } from 'react-router-dom';
import userService, { competenciaService, rolService } from '../../services/userService';
import TextoRol from '../../components/TextoRol';
import { esTimeout, MENSAJE_TIMEOUT } from '../../services/api';
import './GestionDeUsuarios.css';
import BotonTema from '../../components/tema/BotonTema';
import LogoUltraport from '../../components/tema/LogoUltraport';

// "2026-11-20" -> "20-11-2026" sin pasar por Date (evita el desfase de zona horaria).
const formatoFecha = (iso) => (iso ? iso.split('-').reverse().join('-') : 'Sin vencimiento');

const VerUsuario = () => {
  const navigate = useNavigate();
  const { id } = useParams();
  const [competencias, setCompetencias] = useState(null);
  const [roles, setRoles] = useState([]);
  const [usuarioData, setUsuarioData] = useState(null);
  const [error, setError] = useState(null);

  const [cargando, setCargando] = useState(true);
  useEffect(() => {
    cargarDatosUsuario(id);
  }, [id]);

  const cargarDatosUsuario = async (userId) => {
    try {
      setCargando(true);
      const data = await userService.getUsuarioById(userId);
      setUsuarioData(data);

      setCompetencias(await competenciaService.getCompetencias(userId));

      const respuestaRoles = await rolService.getRoles();
      const listaRoles = Array.isArray(respuestaRoles)
        ? respuestaRoles
        : respuestaRoles.results ?? [];
      setRoles(listaRoles);
    } catch (error) {
      setError(esTimeout(error) ? MENSAJE_TIMEOUT : "No se pudo cargar la información del usuario.");
    } finally {
      setCargando(false);
    }
  };

  const contratoAsignado = competencias?.contrato;

const obtenerNombreRol = (idRol) => {
  const rol = roles.find(
    (rol) => Number(rol.id_rol) === Number(idRol)
  );
  return rol?.nombre_rol ?? 'Rol no asignado';
};
  
  return (
    <div className="up-shell">
      <div className="up-topbar">
        <div className="up-brand">
          <LogoUltraport />
          <span className="sub">Panel de Turnos<TextoRol /></span>
        </div>
        <div className="up-user">
          <BotonTema />
        </div>
      </div>
      <div className="up-subbar">
        <button onClick={() => navigate('/usuarios')} className="up-back">
          <i className="bi bi-arrow-left"></i> Volver a Usuarios
        </button>
      </div>
      <div className="up-hero mb-4">
        <h1>Detalles del Usuario </h1>
        <p>Información completa registrada en el sistema</p>
      </div>
      <div className="up-dashboard-container" style={{maxWidth: '800px'}}>
        <div className="up-table-wrapper p-4 p-md-5" style={{textAlign: 'left'}}>
          {error && (
            <div className="alert alert-danger up-alerta-error">
              {error}
            </div>
          )}
          {cargando ? (
            <div className="text-center py-5 text-light">
              <div className="spinner-border text-warning mb-3" role="status"></div>
              <div>Cargando información...</div>
            </div>
          ) : usuarioData && (
            <div>
              <div className="d-flex flex-column flex-md-row align-items-center align-items-md-start gap-4 mb-5 pb-4 up-separador-abajo">
                <div className="d-flex align-items-center justify-content-center flex-shrink-0 up-avatar">
                  <i className="bi bi-person-fill"></i>
                </div>
                <div className="text-center text-md-start">
                  <h3 className="text-light mb-1" style={{fontSize: '24px', fontWeight: 'bold'}}>
                    {usuarioData.nombres} {usuarioData.apellidos}
                  </h3>
                  <p className="up-txt-suave" style={{fontSize: '16px', margin: 0}}>
                    {obtenerNombreRol(usuarioData.id_rol)}
                  </p>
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
                  <div className="up-valor">
                    <i className="bi bi-shield-check me-2 text-warning"></i>
                    {obtenerNombreRol(usuarioData.id_rol)}
                  </div>
                </div>
                <div className="col-md-6 mt-3 mt-md-0">
                  <label className="up-etiqueta d-block">Contrato Asignado</label>
                  <div className="up-valor">
                    {contratoAsignado ? 
                    (
                      <>
                        <i className="bi bi-file-earmark-text me-2 up-txt-info"/>
                        {contratoAsignado.tipo_display}
                        {contratoAsignado.modalidad && ` · ${contratoAsignado.modalidad}`}
                        <div className="up-txt-suave" style={{ fontSize: '13px', marginTop: '4px' }}>
                          Turno {contratoAsignado.turno_habitual} · {contratoAsignado.horas_semanales_pactadas} h/semana
                          {contratoAsignado.fecha_termino && ` · termina ${formatoFecha(contratoAsignado.fecha_termino)}`}
                        </div>
                        </>
                    ) :
                    (
                      <span className="up-txt-peligro">
                        <i className="bi bi-exclamation-circle me-2" />
                        Sin contrato asignado
                      </span>
                    )}
                  </div>
                </div>
              </div>
              <div className="row mb-4">
                <div className="col-md-6">
                  <label className="up-etiqueta d-block">Estado de Cuenta</label>
                  <div className="up-valor d-flex align-items-center" style={{minHeight: '52px'}}>
                    <span className={`badge rounded-pill up-status-badge ${usuarioData.estado === 'activo' ? 'active' : 'inactive'}`}>
                      {usuarioData.estado}
                    </span>
                  </div>
                </div>
                <div className="col-md-6 mt-3 mt-md-0">
                  <label className="up-etiqueta d-block">Fecha de Registro</label>
                  <div className="up-valor">
                    <i className="bi bi-calendar3 me-2" ></i>
                    {usuarioData.fecha_creacion ? new Date(usuarioData.fecha_creacion).toLocaleDateString('es-CL', {
                      year: 'numeric', month: 'long', day: 'numeric', hour: '2-digit', minute: '2-digit'
                    }) : 'No disponible'}
                  </div>
                </div>
              </div>

              {competencias && (
                <div className="mt-5 pt-4 up-separador-arriba">
                  <h5 className="text-light mb-4">Competencias</h5>

                  <div className="mb-4">
                    <label className="up-etiqueta d-block">Puestos</label>
                    <div className="up-valor">
                      {competencias.puestos.length === 0 ? (
                        <span className="up-txt-suave">Sin puestos asignados</span>
                      ) : (
                        <div className="d-flex flex-wrap gap-2">
                          {competencias.puestos.map((p) => (
                            <span key={p.id_puesto} className="badge rounded-pill up-puesto-badge">
                              {p.nombre_puesto}
                            </span>
                          ))}
                        </div>
                      )}
                    </div>
                  </div>

                  <div className="mb-4">
                    <label className="up-etiqueta d-block">Licencias</label>
                    {competencias.licencias.length === 0 ? (
                      <div className="up-valor up-txt-suave">Sin licencias registradas</div>
                    ) : (
                      <div className="up-valor">
                        <table className="table table-sm table-borderless mb-0 up-ficha-tabla">
                          <thead>
                            <tr>
                              <th>Tipo</th>
                              <th>Emisión</th>
                              <th>Vencimiento</th>
                            </tr>
                          </thead>
                          <tbody>
                            {competencias.licencias.map((l) => {
                              return (
                                <tr key={l.id_usuario_licencia} className={l.vencida ? 'vencida' : undefined}>
                                  <td>
                                    {l.vencida && <i className="bi bi-exclamation-circle me-2" />}
                                    {l.nombre_licencia}
                                  </td>
                                  <td>{formatoFecha(l.fecha_emision)}</td>
                                  <td className={l.vencida ? 'fw-semibold' : undefined}>
                                    {formatoFecha(l.fecha_vencimiento)}{l.vencida && ' · Vencida'}
                                  </td>
                                </tr>
                              );
                            })}
                          </tbody>
                        </table>
                      </div>
                    )}
                  </div>

                  <div className="mb-2">
                    <label className="up-etiqueta d-block">Maquinaria certificada</label>
                    {competencias.maquinarias.length === 0 ? (
                      <div className="up-valor up-txt-suave">Sin certificaciones registradas</div>
                    ) : (
                      <div className="up-valor">
                        <table className="table table-sm table-borderless mb-0 up-ficha-tabla">
                          <thead>
                            <tr>
                              <th>Máquina</th>
                              <th>Vencimiento</th>
                            </tr>
                          </thead>
                          <tbody>
                            {competencias.maquinarias.map((m) => {
                              return (
                                <tr key={m.id_usuario_maquinaria} className={m.vencida ? 'vencida' : undefined}>
                                  <td>
                                    {m.vencida && <i className="bi bi-exclamation-circle me-2" />}
                                    {m.nombre_maquinaria}
                                  </td>
                                  <td className={m.vencida ? 'fw-semibold' : undefined}>
                                    {formatoFecha(m.fecha_vencimiento)}{m.vencida && ' · Vencida'}
                                  </td>
                                </tr>
                              );
                            })}
                          </tbody>
                        </table>
                      </div>
                    )}
                  </div>
                </div>
              )}
            </div>
          )}
        </div>
      </div>
    </div>
  );
};
export default VerUsuario;