"""Faenas por turno (bloque) de cada malla.

Cada turno existente pasa a una faena por (malla, bloque, área) con el nombre
del área. No se toca ninguna asignación. Reversible: al volver, Turno.id_area
se recupera desde la faena.
"""
import django.db.models.deletion
from django.db import migrations, models
from django.db.models.functions import Lower

SIN_AREA = 'Sin área'
ORDEN_SIN_AREA = 99


class MigracionFaenasFallida(RuntimeError):
    pass


def crear_faenas(apps, schema_editor):
    Turno = apps.get_model('horario', 'Turno')
    Faena = apps.get_model('horario', 'Faena')
    Area = apps.get_model('horario', 'Area')
    Asignacion = apps.get_model('horario', 'Asignacion')

    asignaciones_antes = Asignacion.objects.count()
    nombres = dict(Area.objects.values_list('id_area', 'nombre_area'))
    # order_by() vacío: el ordering de Turno (que incluye el puesto) se colaría
    # en el SELECT DISTINCT y repetiría grupos.
    grupos = (
        Turno.objects
        .order_by()
        .values_list('id_malla_id', 'id_bloque_id', 'id_area_id')
        .distinct()
    )
    for id_malla, id_bloque, id_area in list(grupos):
        faena = Faena.objects.create(
            id_malla_id=id_malla,
            id_bloque_id=id_bloque,
            id_area_id=id_area,
            nombre=nombres.get(id_area, SIN_AREA),
            orden=id_area if id_area is not None else ORDEN_SIN_AREA,
        )
        Turno.objects.filter(
            id_malla_id=id_malla, id_bloque_id=id_bloque, id_area_id=id_area,
        ).update(id_faena=faena)

    vacias = Faena.objects.filter(turnos__isnull=True).count()
    if vacias:
        raise MigracionFaenasFallida(f'{vacias} faena(s) quedaron sin turnos (grupos repetidos).')
    sin_faena = Turno.objects.filter(id_faena__isnull=True).count()
    if sin_faena:
        raise MigracionFaenasFallida(f'{sin_faena} turno(s) quedaron sin faena.')
    if Asignacion.objects.count() != asignaciones_antes:
        raise MigracionFaenasFallida('Cambió el número de asignaciones durante la migración.')


def restaurar_areas(apps, schema_editor):
    Turno = apps.get_model('horario', 'Turno')
    for turno in Turno.objects.select_related('id_faena'):
        turno.id_area_id = turno.id_faena.id_area_id
        turno.save(update_fields=['id_area'])


class Migration(migrations.Migration):

    dependencies = [
        ('horario', '0005_inasistencia_bloques'),
    ]

    operations = [
        migrations.CreateModel(
            name='Faena',
            fields=[
                ('id_faena', models.AutoField(primary_key=True, serialize=False)),
                ('nombre', models.CharField(max_length=100)),
                ('orden', models.PositiveSmallIntegerField(default=0)),
                ('id_area', models.ForeignKey(
                    blank=True, null=True, on_delete=django.db.models.deletion.PROTECT,
                    related_name='faenas', to='horario.area',
                )),
                ('id_bloque', models.ForeignKey(
                    on_delete=django.db.models.deletion.PROTECT, related_name='faenas',
                    to='horario.bloqueturno',
                )),
                ('id_malla', models.ForeignKey(
                    on_delete=django.db.models.deletion.CASCADE, related_name='faenas',
                    to='horario.malla',
                )),
            ],
            options={
                'db_table': 'faena',
                'ordering': ['orden', 'id_faena'],
            },
        ),
        migrations.AddField(
            model_name='turno',
            name='id_faena',
            field=models.ForeignKey(
                null=True, on_delete=django.db.models.deletion.PROTECT,
                related_name='turnos', to='horario.faena',
            ),
        ),
        migrations.RunPython(crear_faenas, restaurar_areas),
        migrations.AlterField(
            model_name='turno',
            name='id_faena',
            field=models.ForeignKey(
                on_delete=django.db.models.deletion.PROTECT, related_name='turnos',
                to='horario.faena',
            ),
        ),
        migrations.AlterModelOptions(
            name='turno',
            options={'ordering': ['id_faena__orden', 'id_faena_id', 'id_puesto_id']},
        ),
        migrations.RemoveField(
            model_name='turno',
            name='id_area',
        ),
        migrations.AddConstraint(
            model_name='faena',
            constraint=models.UniqueConstraint(
                Lower('nombre'), 'id_malla', 'id_bloque', name='uniq_faena_nombre_por_bloque',
            ),
        ),
        migrations.AddConstraint(
            model_name='turno',
            constraint=models.UniqueConstraint(
                fields=('id_faena', 'id_puesto'), name='uniq_puesto_por_faena',
            ),
        ),
    ]
