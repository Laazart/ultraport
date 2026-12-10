from rest_framework import serializers

FORMATO_HORA = '%H:%M'


class FiltroFechaSerializer(serializers.Serializer):
    fecha = serializers.DateField(required=False)


class RangoFechasSerializer(serializers.Serializer):
    """Filtros opcionales ?desde=&hasta= (AAAA-MM-DD, ambos inclusive)."""
    desde = serializers.DateField(required=False)
    hasta = serializers.DateField(required=False)

    def validate(self, attrs):
        desde, hasta = attrs.get('desde'), attrs.get('hasta')
        if desde and hasta and desde > hasta:
            raise serializers.ValidationError('La fecha "desde" no puede ser posterior a "hasta".')
        return attrs


MAX_DIAS_RANGO = 62


class RangoLimitadoSerializer(serializers.Serializer):
    """?desde=&hasta= obligatorios (AAAA-MM-DD, ambos inclusive), de a lo más
    MAX_DIAS_RANGO días: alcanza para la grilla de un mes y para unos dos meses."""
    desde = serializers.DateField(error_messages={'required': 'Indica la fecha "desde".'})
    hasta = serializers.DateField(error_messages={'required': 'Indica la fecha "hasta".'})

    def validate(self, attrs):
        desde, hasta = attrs['desde'], attrs['hasta']
        if desde > hasta:
            raise serializers.ValidationError('La fecha "desde" no puede ser posterior a "hasta".')
        if (hasta - desde).days + 1 > MAX_DIAS_RANGO:
            raise serializers.ValidationError(f'El rango no puede superar los {MAX_DIAS_RANGO} días.')
        return attrs


class TrabajadorHorarioSerializer(serializers.Serializer):
    codigo = serializers.CharField()
    nombre = serializers.CharField()
    funcion = serializers.CharField()
    maquina = serializers.CharField(allow_null=True)
    es_mio = serializers.BooleanField()


class FaenaHorarioSerializer(serializers.Serializer):
    faena = serializers.CharField()
    trabajadores = TrabajadorHorarioSerializer(many=True)


class AreaHorarioSerializer(serializers.Serializer):
    # None: faenas sin área general (se muestran sin encabezado de área).
    area = serializers.CharField(allow_null=True)
    faenas = FaenaHorarioSerializer(many=True)


class BloqueBaseSerializer(serializers.Serializer):
    id_bloque = serializers.IntegerField()
    orden = serializers.IntegerField()
    hora_inicio = serializers.TimeField(format=FORMATO_HORA)
    hora_termino = serializers.TimeField(format=FORMATO_HORA)
    cruza_medianoche = serializers.BooleanField()


class BloqueHorarioSerializer(BloqueBaseSerializer):
    nombre = serializers.CharField()
    total = serializers.IntegerField()
    areas = AreaHorarioSerializer(many=True)


class MiTurnoSerializer(BloqueBaseSerializer):
    faena = serializers.CharField()
    area = serializers.CharField(allow_null=True)
    funcion = serializers.CharField()
    maquina = serializers.CharField(allow_null=True)


class MallaResumenSerializer(serializers.Serializer):
    id_malla = serializers.IntegerField()
    estado = serializers.CharField()


class HorarioDiaSerializer(serializers.Serializer):
    fecha = serializers.DateField()
    generado_en = serializers.DateTimeField(format=FORMATO_HORA)
    malla = MallaResumenSerializer(allow_null=True)
    publicada = serializers.BooleanField()
    puede_editar = serializers.BooleanField()
    mis_turnos = MiTurnoSerializer(many=True)
    bloques = BloqueHorarioSerializer(many=True)


# ------------------------------------------------------------------ semana

class FiltroSemanaSerializer(serializers.Serializer):
    desde = serializers.DateField(required=False)


class BloqueSemanaSerializer(BloqueBaseSerializer):
    nombre = serializers.CharField()


class DiaSemanaSerializer(serializers.Serializer):
    fecha = serializers.DateField()
    malla = MallaResumenSerializer(allow_null=True)
    publicada = serializers.BooleanField()
    visible = serializers.BooleanField()


class MiTurnoSemanaSerializer(MiTurnoSerializer):
    fecha_termino = serializers.DateField()


class MiDiaSerializer(serializers.Serializer):
    fecha = serializers.DateField()
    estado = serializers.CharField()
    turnos = MiTurnoSemanaSerializer(many=True)
    sale_de_nocturno = serializers.TimeField(format=FORMATO_HORA, allow_null=True)


class TicketMatrizSerializer(serializers.Serializer):
    """Un turno en la celda de un día: bloque (sus horas van en `bloques`) y faena."""
    id_bloque = serializers.IntegerField()
    orden = serializers.IntegerField()
    faena = serializers.CharField()
    area = serializers.CharField(allow_null=True)
    maquina = serializers.CharField(allow_null=True)


class FilaMatrizSerializer(serializers.Serializer):
    """Solo código y nombre: sin RUT, correo ni teléfono."""
    codigo = serializers.CharField()
    nombre = serializers.CharField()
    # Una lista de tickets por día del período.
    turnos = serializers.ListField(child=TicketMatrizSerializer(many=True))


class FuncionMatrizSerializer(serializers.Serializer):
    funcion = serializers.CharField()
    sin_turnos = serializers.BooleanField()
    trabajadores = FilaMatrizSerializer(many=True)


class HorarioRangoSerializer(serializers.Serializer):
    """Semana, mes o rango: `mis_dias` para el trabajador, `matriz` para encargado y admin."""
    desde = serializers.DateField()
    hasta = serializers.DateField()
    generado_en = serializers.DateTimeField(format=FORMATO_HORA)
    puede_editar = serializers.BooleanField()
    bloques = BloqueSemanaSerializer(many=True)
    dias = DiaSemanaSerializer(many=True)
    mis_dias = MiDiaSerializer(many=True, allow_null=True)
    matriz = FuncionMatrizSerializer(many=True, allow_null=True)
