"""Avisos de inasistencia por turno.

Agrega la relación aviso ↔ turnos (sin turnos = todo el día, como los avisos
existentes) y elimina el campo provisional id_turno, que nunca se usó.
"""
from django.db import migrations, models


class IdTurnoConDatos(RuntimeError):
    pass


def verificar_id_turno_vacio(avisos):
    """Detiene la migración si algún aviso tiene id_turno, para no perder datos."""
    ids = list(avisos.filter(id_turno__isnull=False).values_list('pk', flat=True)[:20])
    if ids:
        raise IdTurnoConDatos(
            'No se puede eliminar notificacion_inasistencia.id_turno: los avisos '
            f'{ids} tienen un valor. Pase esos datos a "bloques" antes de continuar.'
        )


def _guarda(apps, schema_editor):
    verificar_id_turno_vacio(apps.get_model('horario', 'NotificacionInasistencia').objects)


class Migration(migrations.Migration):

    dependencies = [
        ('horario', '0004_horarios_oficiales_bloques'),
    ]

    operations = [
        migrations.AddField(
            model_name='notificacioninasistencia',
            name='bloques',
            field=models.ManyToManyField(
                blank=True, db_table='notificacion_inasistencia_bloque',
                related_name='avisos_inasistencia', to='horario.bloqueturno',
            ),
        ),
        migrations.RunPython(_guarda, migrations.RunPython.noop),
        migrations.RemoveField(
            model_name='notificacioninasistencia',
            name='id_turno',
        ),
    ]
