from django import forms
from django.utils import timezone
from registro_asistencia.servicios.disponibilidad import empleados_disponibles_en
from datetime import datetime
from .models import MedicionCuadrilla
from personal.models import Empleado
from .models import Cumplimiento,HistorialCambiosCuadrilla, ConfiguracionAlerta

class MedicionInicioForm(forms.ModelForm):
    class Meta:
        model = MedicionCuadrilla
        fields = [
            'empleados',
            'actividad',
            'foto_inicio',
            'hora_inicio',
        ]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Solo se elige a quien no se ha retirado (la medición se crea con la fecha de hoy)
        self.fields['empleados'].queryset = empleados_disponibles_en(timezone.localdate())


class MedicionFinForm(forms.ModelForm):
    class Meta:
        model = MedicionCuadrilla
        fields = [
            'hora_fin',
            'cantidad_producida',
            'ubicacion',
        ]

class HistorialCambiosCuadrillaForm(forms.ModelForm):
    class Meta:
        model = HistorialCambiosCuadrilla
        fields = [
            'quien_salida',
            'quien_entro',
            'hora_salida',
            'hora_entrada'
        ]

class ConfiguracionAlertaForm(forms.ModelForm):

    class Meta:
        model = ConfiguracionAlerta
        fields = [
            'tipo_alerta', 
            'destinatarios',
            'nombre_usuario',
            'correo',
            ]