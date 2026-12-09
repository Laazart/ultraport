"""Normalización de texto para búsquedas que ignoran tildes y mayúsculas."""
import unicodedata


def normalizar_texto(texto):
    """
    Minúsculas, sin tildes ni diacríticos y con un solo espacio entre palabras.

    'MARÍA  Núñez' -> 'maria nunez'. La ñ queda como n (NFKD la separa en n + ~),
    así "nunez" encuentra "Núñez". Se calcula en Python para que la búsqueda
    se comporte igual en SQLite y PostgreSQL.
    """
    if not texto:
        return ''
    descompuesto = unicodedata.normalize('NFKD', str(texto))
    sin_marcas = ''.join(c for c in descompuesto if not unicodedata.combining(c))
    return ' '.join(sin_marcas.casefold().split())
