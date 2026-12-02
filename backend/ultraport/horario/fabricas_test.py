"""Fábricas para tests: faenas y turnos (puestos) con el modelo de faenas."""
from .models import Faena, Turno

FAENA_POR_DEFECTO = 'General'
ORDEN_SIN_AREA = 99


def faena_de(malla, bloque, nombre=None, area=None, orden=None):
    """La faena (malla, bloque, nombre); la crea si no existe."""
    nombre = nombre or (area.nombre_area if area else FAENA_POR_DEFECTO)
    if orden is None:
        orden = area.pk if area else ORDEN_SIN_AREA
    return Faena.objects.get_or_create(
        id_malla=malla, id_bloque=bloque, nombre=nombre,
        defaults={'id_area': area, 'orden': orden},
    )[0]


def turno_de(malla, bloque, puesto, faena=None, area=None, cupos=1, **extra):
    """
    Crea un turno (puesto con cupos). Sin faena, usa la del área (o "General");
    si esa faena ya tiene el puesto, usa "General 2", "General 3"... para que
    cada llamada siga creando un turno independiente, como antes de las faenas.
    """
    if faena is None:
        base = area.nombre_area if area else FAENA_POR_DEFECTO
        faena, n = faena_de(malla, bloque, base, area), 1
        while faena.turnos.filter(id_puesto=puesto).exists():
            n += 1
            faena = faena_de(malla, bloque, f'{base} {n}', area)
    return Turno.objects.create(id_faena=faena, id_puesto=puesto, cupos=cupos, **extra)
