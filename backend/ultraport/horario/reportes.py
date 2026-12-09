"""Reportes exportables (RF-19, RF-20, RF-21) en PDF y Excel.

Los datos de cada reporte se arman una sola vez (columnas + filas) y luego se
renderizan a PDF (ReportLab) o a Excel (openpyxl), para que ambos formatos
muestren exactamente lo mismo.
"""
from io import BytesIO
from xml.sax.saxutils import escape

from django.db.models import Q
from django.http import HttpResponse
from django.utils import timezone
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import cm
from reportlab.platypus import (
    KeepTogether, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle,
)

from usuarios.texto import normalizar_texto

from .models import ESTADOS_ACTIVOS, NotificacionInasistencia
from .serializers import texto_turnos_aviso

CONTENT_TYPE_PDF = 'application/pdf'
CONTENT_TYPE_XLSX = 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'

AZUL = colors.HexColor('#0A1420')
ACENTO = colors.HexColor('#F2A63D')
GRIS = colors.HexColor('#7E90A8')
FILA_ALTA = colors.HexColor('#F4F6F9')
LINEA = colors.HexColor('#D5DCE6')

ETIQUETA_BLOQUE = {
    'primer_turno': '1° turno',
    'segundo_turno': '2° turno',
    'tercer_turno': '3° turno',
}

SIN_ASIGNAR = 'Sin trabajadores asignados'

_ESTILOS = getSampleStyleSheet()
ESTILO_TITULO = ParagraphStyle('titulo', parent=_ESTILOS['Title'], fontSize=16, textColor=AZUL, alignment=TA_LEFT, spaceAfter=4)
ESTILO_SUB = ParagraphStyle('sub', parent=_ESTILOS['Normal'], fontSize=9, textColor=GRIS, spaceAfter=10)
ESTILO_SUB_PERIODO = ParagraphStyle('sub_periodo', parent=ESTILO_SUB, fontSize=10, textColor=AZUL, spaceAfter=2)
ESTILO_BLOQUE = ParagraphStyle('bloque', parent=_ESTILOS['Heading2'], fontSize=12, textColor=AZUL, spaceBefore=12, spaceAfter=6)
ESTILO_AREA = ParagraphStyle('area', parent=_ESTILOS['Heading3'], fontSize=10, textColor=ACENTO, spaceBefore=8, spaceAfter=4)
ESTILO_PUESTO = ParagraphStyle('puesto', parent=_ESTILOS['Normal'], fontSize=9, textColor=AZUL, spaceBefore=4, spaceAfter=2)
ESTILO_CELDA = ParagraphStyle('celda', parent=_ESTILOS['Normal'], fontSize=8, leading=10)

# Columnas y anchos (cm) de las tablas. Ancho útil de A4 apaisado: 26,7 cm.
COLUMNAS_MALLA_COMPLETA = [
    ('Código', 1.5), ('Nombre', 4.5), ('RUT', 2.5), ('Correo', 5.5),
    ('Contrato', 3), ('Función', 4.5), ('Máquina', 3.2), ('Estado', 2),
]
# Lo que puede descargar un trabajador: sin RUT ni correo de otros.
COLUMNAS_MALLA_RESTRINGIDA = [
    ('Código', 2), ('Nombre', 8), ('Función', 8), ('Máquina', 8.7),
]
COLUMNAS_INASISTENCIAS = [
    ('Fecha registro', 2.8), ('Nombre', 4), ('RUT', 2.3), ('Correo', 4.5),
    ('Motivo', 5.2), ('Desde', 2), ('Hasta', 2), ('Turnos', 1.9), ('Estado', 2),
]
# Sin VER_DATOS_PERSONALES: sin RUT ni correo (mismo ancho total de página).
COLUMNAS_INASISTENCIAS_RESTRINGIDA = [
    ('Fecha registro', 3), ('Nombre', 5.5), ('Motivo', 8.6),
    ('Desde', 2.5), ('Hasta', 2.5), ('Turnos', 2.4), ('Estado', 2.2),
]


def columnas_malla(completo):
    return COLUMNAS_MALLA_COMPLETA if completo else COLUMNAS_MALLA_RESTRINGIDA


def _nombre(usuario):
    return f'{usuario.nombres} {usuario.apellidos}'


# ---------------------------------------------------------------- datos

def _area_de(faena):
    """Área general de la faena, o '' si no tiene (no se muestra encabezado de área)."""
    return faena.id_area.nombre_area if faena.id_area else ''


def _agrupar_turnos(malla, bloque_filtro=None):
    """{bloque: {faena: [turnos]}}: bloques en secuencia y faenas en el orden de la malla."""
    turnos = (
        malla.turnos
        .select_related('id_bloque', 'id_faena__id_area', 'id_puesto', 'id_maquinaria_req')
        .prefetch_related('asignaciones__id_usuario__id_contrato')
        .order_by(
            'id_bloque__orden_secuencia', 'id_faena__orden', 'id_faena_id', 'id_puesto__nombre_puesto',
        )
    )
    if bloque_filtro:
        turnos = turnos.filter(id_bloque__nombre_bloque=bloque_filtro)

    bloques = {}
    for t in turnos:
        bloques.setdefault(t.id_bloque, {}).setdefault(t.id_faena, []).append(t)
    return bloques


def _asignaciones_activas(turno):
    """Asignaciones vigentes del turno por apellidos y nombres, sin importar tildes ni mayúsculas."""
    activas = [a for a in turno.asignaciones.all() if a.estado in ESTADOS_ACTIVOS]
    return sorted(activas, key=lambda a: (
        normalizar_texto(a.id_usuario.apellidos), normalizar_texto(a.id_usuario.nombres), a.id_usuario_id,
    ))


def _datos_asignacion(turno, asignacion):
    u = asignacion.id_usuario
    return {
        'Código': str(u.pk),
        'Nombre': _nombre(u),
        'RUT': u.rut,
        'Correo': u.correo,
        'Contrato': u.id_contrato.get_tipo_display() if u.id_contrato else '—',
        'Función': turno.id_puesto.nombre_puesto,
        'Máquina': turno.id_maquinaria_req.nombre_maquinaria if turno.id_maquinaria_req else '—',
        'Estado': asignacion.get_estado_display(),
    }


def _fila(datos, columnas):
    return [datos.get(nombre, '') for nombre, _ in columnas]


def reporte_malla(malla, bloque_filtro=None, completo=True):
    """
    Datos del reporte de la malla (RF-19): única fuente para la vista previa
    (JSON), el PDF y el Excel. Estructura bloques -> faenas -> puestos (turnos),
    cada puesto con sus trabajadores asignados y cupos.

    `completo=False` (sin VER_DATOS_PERSONALES) usa las columnas sin RUT ni correo.
    """
    columnas = columnas_malla(completo)
    bloques = []
    cupos = asignados = puestos = 0
    for bloque, faenas in _agrupar_turnos(malla, bloque_filtro).items():
        grupo_bloque = {
            'bloque': bloque,
            'etiqueta': _etiqueta_bloque(bloque),
            'horario': _horario_bloque(bloque),
            'faenas': [],
        }
        for faena, turnos in faenas.items():
            grupo_faena = {'faena': faena, 'nombre': faena.nombre, 'area': _area_de(faena), 'puestos': []}
            for turno in turnos:
                activas = _asignaciones_activas(turno)
                grupo_faena['puestos'].append({
                    'turno': turno,
                    'puesto': turno.id_puesto.nombre_puesto,
                    'maquina': turno.id_maquinaria_req.nombre_maquinaria if turno.id_maquinaria_req else None,
                    'cupos': turno.cupos,
                    'asignados': len(activas),
                    'datos': [_datos_asignacion(turno, a) for a in activas],
                })
                puestos += 1
                cupos += turno.cupos
                # Un puesto sobreasignado no compensa otro sin cubrir.
                asignados += min(len(activas), turno.cupos)
            grupo_bloque['faenas'].append(grupo_faena)
        bloques.append(grupo_bloque)

    resumen = {
        'puestos': puestos,
        'cupos': cupos,
        'asignados': asignados,
        'sin_cubrir': cupos - asignados,
    }
    return {
        'malla': malla,
        'bloque': bloque_filtro,
        'columnas': columnas,
        'bloques': bloques,
        'resumen': resumen,
        # Líneas de encabezado comunes al PDF y al Excel.
        'titulo': f'Horario de turnos · {malla.fecha:%d-%m-%Y}',
        'linea_estado': f'Estado de la malla: {malla.get_estado_display()}' + (
            f' · Bloque: {ETIQUETA_BLOQUE.get(bloque_filtro, bloque_filtro)}' if bloque_filtro else ''),
        'linea_resumen': (
            f"Puestos: {resumen['puestos']} · Cupos: {resumen['cupos']} · "
            f"Asignados: {resumen['asignados']} · Sin cubrir: {resumen['sin_cubrir']}"
        ),
    }


def json_malla(malla, bloque_filtro=None, completo=True):
    """Vista previa del reporte de malla: mismos grupos, columnas y filas que el PDF y el Excel."""
    reporte = reporte_malla(malla, bloque_filtro, completo)
    nombres = [nombre for nombre, _ in reporte['columnas']]
    return {
        'malla': {
            'id_malla': malla.pk, 'fecha': malla.fecha.isoformat(),
            'estado': malla.estado, 'estado_texto': malla.get_estado_display(),
        },
        'bloque': bloque_filtro,
        'resumen': reporte['resumen'],
        'columnas': nombres,
        'bloques': [
            {
                'nombre_bloque': b['bloque'].nombre_bloque,
                'etiqueta': b['etiqueta'],
                'horario': b['horario'],
                'faenas': [
                    {
                        'nombre': f['nombre'],
                        'area': f['area'] or None,
                        'puestos': [
                            {
                                'id_turno': p['turno'].pk,
                                'puesto': p['puesto'],
                                'maquina': p['maquina'],
                                'cupos': p['cupos'],
                                'asignados': p['asignados'],
                                'trabajadores': [
                                    {nombre: datos.get(nombre, '') for nombre in nombres}
                                    for datos in p['datos']
                                ],
                            }
                            for p in f['puestos']
                        ],
                    }
                    for f in b['faenas']
                ],
            }
            for b in reporte['bloques']
        ],
    }


def _etiqueta_bloque(bloque):
    return ETIQUETA_BLOQUE.get(bloque.nombre_bloque, bloque.nombre_bloque)


def _horario_bloque(bloque):
    return f'{bloque.hora_inicio:%H:%M} a {bloque.hora_termino:%H:%M}'


def _cruza_rango(desde, hasta):
    """Condición: el período [fecha_inicio, fecha_fin] del aviso se cruza con [desde, hasta]."""
    return Q(fecha_inicio__lte=hasta) & (
        Q(fecha_fin__gte=desde) | Q(fecha_fin__isnull=True, fecha_inicio__gte=desde)
    )


def inasistencias_en_rango(desde, hasta, estado=None):
    """Avisos cuyo período [fecha_inicio, fecha_fin] se cruza con [desde, hasta]."""
    qs = (
        NotificacionInasistencia.objects
        .select_related('id_usuario')
        .prefetch_related('bloques')
        .filter(_cruza_rango(desde, hasta))
        .order_by('fecha_inicio', 'id_notificacion')
    )
    if estado:
        qs = qs.filter(estado=estado)
    return list(qs)


def pendientes_fuera_del_periodo(desde, hasta):
    """
    Avisos pendientes que NO se cruzan con [desde, hasta], para que la bandeja
    avise que hay trabajo fuera del período. Devuelve la cantidad y el período
    mínimo que los incluye a todos (para "Ampliar período").
    """
    fuera = NotificacionInasistencia.objects.filter(
        estado=NotificacionInasistencia.PENDIENTE,
    ).exclude(_cruza_rango(desde, hasta))
    fechas = list(fuera.values_list('fecha_inicio', 'fecha_fin'))
    if not fechas:
        return {'cantidad': 0, 'desde_mas_antiguo': None, 'hasta_mas_reciente': None}
    return {
        'cantidad': len(fechas),
        'desde_mas_antiguo': min(inicio for inicio, _ in fechas).isoformat(),
        'hasta_mas_reciente': max(fin or inicio for inicio, fin in fechas).isoformat(),
    }


def _datos_inasistencia(n):
    u = n.id_usuario
    return {
        'Fecha registro': timezone.localtime(n.fecha_registro).replace(tzinfo=None) if n.fecha_registro else None,
        'Nombre': _nombre(u),
        'RUT': u.rut,
        'Correo': u.correo,
        'Motivo': n.motivo,
        'Desde': n.fecha_inicio,
        'Hasta': n.fecha_fin or n.fecha_inicio,
        'Turnos': texto_turnos_aviso(n),
        'Estado': n.get_estado_display(),
    }


def reporte_inasistencias(desde, hasta, estado=None, completo=True):
    """
    Datos del reporte de inasistencias (RF-20, RF-21): única fuente para la vista
    previa (JSON), el PDF y el Excel, así los tres muestran exactamente lo mismo.

    `completo=False` (sin VER_DATOS_PERSONALES) quita RUT y correo.
    El resumen cuenta las filas del reporte, es decir, ya filtradas por estado.
    """
    registros = inasistencias_en_rango(desde, hasta, estado)
    columnas = COLUMNAS_INASISTENCIAS if completo else COLUMNAS_INASISTENCIAS_RESTRINGIDA
    por_estado = {clave: 0 for clave, _ in NotificacionInasistencia.ESTADOS}
    for n in registros:
        por_estado[n.estado] = por_estado.get(n.estado, 0) + 1
    periodo = f'{desde:%d-%m-%Y} al {hasta:%d-%m-%Y}'
    estado_texto = dict(NotificacionInasistencia.ESTADOS).get(estado) if estado else None
    resumen = {
        'total': len(registros),
        'aprobados': por_estado[NotificacionInasistencia.APROBADO],
        'pendientes': por_estado[NotificacionInasistencia.PENDIENTE],
        'rechazados': por_estado[NotificacionInasistencia.RECHAZADO],
    }
    return {
        'desde': desde,
        'hasta': hasta,
        'periodo': periodo,
        'estado': estado,
        'estado_texto': estado_texto,
        'columnas': columnas,
        'registros': registros,
        'datos': [_datos_inasistencia(n) for n in registros],
        'resumen': resumen,
        # Líneas de encabezado comunes al PDF y al Excel.
        'linea_periodo': f'Período: {periodo}' + (f' · Estado: {estado_texto}' if estado_texto else ''),
        'linea_resumen': (
            f"Total de avisos: {resumen['total']} · Aprobados: {resumen['aprobados']} · "
            f"Pendientes: {resumen['pendientes']} · Rechazados: {resumen['rechazados']}"
        ),
    }


def _valor_json(valor):
    if valor is None:
        return None
    if hasattr(valor, 'isoformat'):
        return valor.isoformat()
    return valor


def _datos_aviso(n, completo, request=None):
    """Lo que la bandeja necesita para actuar sobre la fila (no va al PDF ni al Excel)."""
    url = None
    if n.url_adjunto:
        # Igual que el serializer de avisos: URL absoluta si hay request.
        url = request.build_absolute_uri(n.url_adjunto.url) if request else n.url_adjunto.url
    return {
        'estado': n.estado,
        'url_adjunto': url,
        'telefono': n.id_usuario.telefono if completo else None,
    }


def json_inasistencias(desde, hasta, estado=None, completo=True, request=None):
    """
    Vista previa en pantalla (Reportes y bandeja de inasistencias): mismas filas y
    columnas que el PDF y el Excel, más el bloque `aviso` de cada fila para las
    acciones de la bandeja y los pendientes que quedan fuera del período.
    """
    reporte = reporte_inasistencias(desde, hasta, estado, completo)
    nombres = [nombre for nombre, _ in reporte['columnas']]
    return {
        'periodo': {'desde': desde.isoformat(), 'hasta': hasta.isoformat(), 'texto': reporte['periodo']},
        'estado': estado,
        'resumen': reporte['resumen'],
        'pendientes_fuera_del_periodo': pendientes_fuera_del_periodo(desde, hasta),
        'columnas': nombres,
        'filas': [
            {
                'id_notificacion': n.pk,
                **{nombre: _valor_json(datos.get(nombre)) for nombre in nombres},
                'aviso': _datos_aviso(n, completo, request),
            }
            for n, datos in zip(reporte['registros'], reporte['datos'])
        ],
    }


# ---------------------------------------------------------------- PDF

def _pie(canvas, doc, titulo):
    canvas.saveState()
    canvas.setFont('Helvetica', 8)
    canvas.setFillColor(GRIS)
    canvas.drawString(1.5 * cm, 1 * cm, f'{titulo} · Ultraport')
    canvas.drawRightString(doc.pagesize[0] - 1.5 * cm, 1 * cm, f'Página {doc.page}')
    canvas.restoreState()


def _estilo_tabla(filas):
    estilo = [
        ('BACKGROUND', (0, 0), (-1, 0), AZUL),
        ('TEXTCOLOR', (0, 0), (-1, 0), colors.white),
        ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
        ('FONTSIZE', (0, 0), (-1, 0), 8),
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('LINEBELOW', (0, 0), (-1, -1), 0.25, LINEA),
        ('TOPPADDING', (0, 0), (-1, -1), 4),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 4),
    ]
    for i in range(2, len(filas), 2):
        estilo.append(('BACKGROUND', (0, i), (-1, i), FILA_ALTA))
    return TableStyle(estilo)


def _texto_pdf(valor):
    if valor is None:
        return ''
    if hasattr(valor, 'hour'):
        return valor.strftime('%d-%m-%Y %H:%M')
    if hasattr(valor, 'strftime'):
        return valor.strftime('%d-%m-%Y')
    return str(valor)


def _tabla_pdf(columnas, filas_datos, texto_vacio):
    filas = [[nombre for nombre, _ in columnas]]
    for fila in filas_datos:
        filas.append([Paragraph(_texto_pdf(v), ESTILO_CELDA) for v in fila])
    if not filas_datos:
        filas.append([Paragraph(texto_vacio, ESTILO_CELDA)] + [''] * (len(columnas) - 1))
    tabla = Table(filas, colWidths=[ancho * cm for _, ancho in columnas], repeatRows=1)
    tabla.setStyle(_estilo_tabla(filas))
    return tabla


def _documento(buffer, titulo):
    return SimpleDocTemplate(
        buffer, pagesize=landscape(A4),
        leftMargin=1.5 * cm, rightMargin=1.5 * cm, topMargin=1.5 * cm, bottomMargin=1.8 * cm,
        title=titulo, author='Ultraport',
    )


def _respuesta(contenido, content_type, nombre):
    respuesta = HttpResponse(contenido, content_type=content_type)
    respuesta['Content-Disposition'] = f'attachment; filename="{nombre}"'
    return respuesta


def _construir_pdf(titulo, elementos):
    buffer = BytesIO()
    _documento(buffer, titulo).build(
        elementos,
        onFirstPage=lambda c, d: _pie(c, d, titulo),
        onLaterPages=lambda c, d: _pie(c, d, titulo),
    )
    return buffer.getvalue()


def _nombre_archivo_malla(malla, bloque_filtro, extension):
    sufijo = f'_{bloque_filtro}' if bloque_filtro else ''
    return f'horario_{malla.fecha}{sufijo}.{extension}'


def pdf_malla(malla, bloque_filtro=None, completo=True):
    reporte = reporte_malla(malla, bloque_filtro, completo)
    columnas = reporte['columnas']
    titulo = f'Horario {malla.fecha:%d-%m-%Y}'
    elementos = [
        Paragraph(escape(reporte['titulo']), ESTILO_TITULO),
        Paragraph(escape(reporte['linea_estado']), ESTILO_SUB_PERIODO),
        Paragraph(escape(reporte['linea_resumen']), ESTILO_SUB),
    ]

    for grupo_bloque in reporte['bloques']:
        elementos.append(Paragraph(
            escape(f"{grupo_bloque['etiqueta']} · {grupo_bloque['horario']}"), ESTILO_BLOQUE))
        for grupo_faena in grupo_bloque['faenas']:
            elementos.append(Paragraph(
                ' · '.join(escape(t) for t in (grupo_faena['nombre'].upper(), grupo_faena['area']) if t),
                ESTILO_AREA,
            ))
            for puesto in grupo_faena['puestos']:
                filas = [_fila(datos, columnas) for datos in puesto['datos']]
                encabezado = Paragraph(
                    f"<b>{escape(puesto['puesto'])}</b> · {puesto['asignados']}/{puesto['cupos']} cupos",
                    ESTILO_PUESTO,
                )
                tabla = _tabla_pdf(columnas, filas, SIN_ASIGNAR)
                elementos.append(KeepTogether([encabezado, tabla, Spacer(1, 6)]))

    return _respuesta(
        _construir_pdf(titulo, elementos), CONTENT_TYPE_PDF,
        _nombre_archivo_malla(malla, bloque_filtro, 'pdf'),
    )


def pdf_inasistencias(desde, hasta, estado=None, completo=True):
    reporte = reporte_inasistencias(desde, hasta, estado, completo)
    columnas = reporte['columnas']
    filas = [_fila(datos, columnas) for datos in reporte['datos']]
    # El pie de cada página repite el título, que incluye el período.
    titulo = f"Reporte de inasistencias · Período: {reporte['periodo']}"
    elementos = [
        Paragraph('Reporte de inasistencias', ESTILO_TITULO),
        Paragraph(escape(reporte['linea_periodo']), ESTILO_SUB_PERIODO),
        Paragraph(escape(reporte['linea_resumen']), ESTILO_SUB),
        _tabla_pdf(columnas, filas, 'Sin avisos en el período'),
    ]
    return _respuesta(
        _construir_pdf(titulo, elementos), CONTENT_TYPE_PDF,
        f'inasistencias_{desde}_{hasta}.pdf',
    )


# ---------------------------------------------------------------- Excel

_XLSX_RELLENO_ENCABEZADO = PatternFill('solid', fgColor='0A1420')
_XLSX_FUENTE_ENCABEZADO = Font(bold=True, color='FFFFFF')
_XLSX_FILA_ENCABEZADO = 4
_XLSX_FORMATO = {'fecha': 'DD-MM-YYYY', 'fecha_hora': 'DD-MM-YYYY HH:MM'}


def _libro_xlsx(titulo_hoja, titulo, subtitulo, columnas, filas, nota=None):
    """Hoja con título (fila 1), subtítulo (fila 2), nota opcional (fila 3) y la tabla desde la fila 4."""
    libro = Workbook()
    hoja = libro.active
    hoja.title = titulo_hoja
    hoja['A1'] = titulo
    hoja['A1'].font = Font(bold=True, size=14, color='0A1420')
    hoja['A2'] = subtitulo
    hoja['A2'].font = Font(italic=True, color='7E90A8')
    if nota:
        hoja['A3'] = nota
        hoja['A3'].font = Font(color='7E90A8')

    for i, (nombre, ancho) in enumerate(columnas, start=1):
        celda = hoja.cell(row=_XLSX_FILA_ENCABEZADO, column=i, value=nombre)
        celda.fill = _XLSX_RELLENO_ENCABEZADO
        celda.font = _XLSX_FUENTE_ENCABEZADO
        celda.alignment = Alignment(vertical='center')
        hoja.column_dimensions[get_column_letter(i)].width = max(12, ancho * 5)

    for r, fila in enumerate(filas, start=_XLSX_FILA_ENCABEZADO + 1):
        for c, valor in enumerate(fila, start=1):
            celda = hoja.cell(row=r, column=c, value=valor)
            if hasattr(valor, 'hour'):
                celda.number_format = _XLSX_FORMATO['fecha_hora']
            elif hasattr(valor, 'strftime'):
                celda.number_format = _XLSX_FORMATO['fecha']

    ultima_fila = _XLSX_FILA_ENCABEZADO + max(len(filas), 1)
    hoja.auto_filter.ref = f'A{_XLSX_FILA_ENCABEZADO}:{get_column_letter(len(columnas))}{ultima_fila}'
    hoja.freeze_panes = f'A{_XLSX_FILA_ENCABEZADO + 1}'

    buffer = BytesIO()
    libro.save(buffer)
    return buffer.getvalue()


COLUMNAS_XLSX_MALLA_PREFIJO = [
    ('Bloque', 2), ('Horario', 2.5), ('Faena', 3.5), ('Área', 3), ('Cupos', 1.5),
]


def xlsx_malla(malla, bloque_filtro=None, completo=True):
    reporte = reporte_malla(malla, bloque_filtro, completo)
    columnas_persona = reporte['columnas']
    columnas = COLUMNAS_XLSX_MALLA_PREFIJO + columnas_persona
    filas = []
    for grupo_bloque in reporte['bloques']:
        for grupo_faena in grupo_bloque['faenas']:
            for puesto in grupo_faena['puestos']:
                prefijo = [
                    grupo_bloque['etiqueta'], grupo_bloque['horario'], grupo_faena['nombre'],
                    grupo_faena['area'] or None, f"{puesto['asignados']}/{puesto['cupos']}",
                ]
                if not puesto['datos']:
                    vacio = {'Nombre': SIN_ASIGNAR, 'Función': puesto['puesto']}
                    filas.append(prefijo + _fila(vacio, columnas_persona))
                for datos in puesto['datos']:
                    filas.append(prefijo + _fila(datos, columnas_persona))

    contenido = _libro_xlsx(
        'Horario',
        reporte['titulo'],
        reporte['linea_estado'],
        columnas, filas,
        nota=reporte['linea_resumen'],
    )
    return _respuesta(contenido, CONTENT_TYPE_XLSX, _nombre_archivo_malla(malla, bloque_filtro, 'xlsx'))


def xlsx_inasistencias(desde, hasta, estado=None, completo=True):
    reporte = reporte_inasistencias(desde, hasta, estado, completo)
    columnas = reporte['columnas']
    filas = [_fila(datos, columnas) for datos in reporte['datos']]
    contenido = _libro_xlsx(
        'Inasistencias',
        'Reporte de inasistencias',
        reporte['linea_periodo'],
        columnas, filas,
        nota=reporte['linea_resumen'],
    )
    return _respuesta(contenido, CONTENT_TYPE_XLSX, f'inasistencias_{desde}_{hasta}.xlsx')
