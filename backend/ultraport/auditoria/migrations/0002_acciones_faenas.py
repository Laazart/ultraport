# Acciones y entidades de faenas y puestos (solo cambian las opciones, no la tabla).

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('auditoria', '0001_initial'),
    ]

    operations = [
        migrations.AlterField(
            model_name='registroauditoria',
            name='accion',
            field=models.CharField(choices=[('usuario.crear', 'Crear usuario'), ('usuario.editar', 'Editar usuario'), ('usuario.desactivar', 'Desactivar usuario'), ('usuario.reactivar', 'Reactivar usuario'), ('usuario.contrato', 'Cambiar contrato'), ('usuario.competencias', 'Editar competencias'), ('usuario.password', 'Cambiar contraseña'), ('malla.iniciar', 'Iniciar malla'), ('malla.autocompletar', 'Autocompletar malla'), ('malla.publicar', 'Publicar malla'), ('faena.crear', 'Crear faena'), ('faena.renombrar', 'Editar faena'), ('faena.reordenar', 'Reordenar faena'), ('faena.eliminar', 'Eliminar faena'), ('turno.agregar', 'Agregar puesto a faena'), ('turno.cupos', 'Cambiar cupos'), ('turno.quitar', 'Quitar puesto de faena'), ('asignacion.asignar', 'Asignar trabajador'), ('asignacion.quitar', 'Quitar asignación'), ('asignacion.mover', 'Mover asignación'), ('asignacion.reemplazar', 'Reemplazar trabajador'), ('inasistencia.crear', 'Enviar aviso de inasistencia'), ('inasistencia.estado', 'Cambiar estado de inasistencia')], max_length=50),
        ),
        migrations.AlterField(
            model_name='registroauditoria',
            name='entidad',
            field=models.CharField(choices=[('usuario', 'Usuario'), ('malla', 'Malla'), ('faena', 'Faena'), ('turno', 'Puesto de faena'), ('asignacion', 'Asignación'), ('inasistencia', 'Inasistencia')], max_length=30),
        ),
    ]
