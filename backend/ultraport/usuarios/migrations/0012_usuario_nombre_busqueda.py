import unicodedata

from django.db import migrations, models


def _normalizar(texto):
    # Copia congelada de usuarios.texto.normalizar_texto: la migración no debe
    # cambiar de comportamiento si esa función se modifica más adelante.
    if not texto:
        return ''
    descompuesto = unicodedata.normalize('NFKD', str(texto))
    sin_marcas = ''.join(c for c in descompuesto if not unicodedata.combining(c))
    return ' '.join(sin_marcas.casefold().split())


def rellenar_nombre_busqueda(apps, schema_editor):
    Usuario = apps.get_model('usuarios', 'Usuario')
    pendientes = []
    for usuario in Usuario.objects.only('id_usuario', 'nombres', 'apellidos').iterator():
        usuario.nombre_busqueda = _normalizar(f'{usuario.nombres} {usuario.apellidos}')
        pendientes.append(usuario)
    Usuario.objects.bulk_update(pendientes, ['nombre_busqueda'], batch_size=500)


class Migration(migrations.Migration):

    dependencies = [
        ('usuarios', '0011_historialpassword'),
    ]

    operations = [
        migrations.AddField(
            model_name='usuario',
            name='nombre_busqueda',
            field=models.CharField(db_index=True, default='', editable=False, max_length=201),
        ),
        # Al revertir se elimina la columna (AddField), así que no hay nada que deshacer.
        migrations.RunPython(rellenar_nombre_busqueda, migrations.RunPython.noop),
    ]
