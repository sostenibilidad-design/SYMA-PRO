"""Base de los tests con base de datos del ítem 1 (historial, retiros y disponibilidad).

`TestCase` de Django crea una base de prueba aparte (test_<NOMBRE>) y la borra al terminar; cada test corre dentro de
una transacción que se deshace. `setUpClass` comprueba además que la conexión NO apunta a la base real.
Los festivos se cargan como copia en la base de prueba, así que ningún test llama a la API.
"""
from datetime import date, time
from decimal import Decimal

from django.db import connection
from django.test import TestCase
from django.utils import timezone

from personal.models import Empleado
from proyectos.models import Proyecto
from registro_asistencia import festivos
from registro_asistencia.models import AnioFestivos, Festivo, MaestroAsistencia, RegistroEntradaSalida
from usuario.models import Usuario

FESTIVOS_2026 = [date(2026, 10, 12)]


class BaseConBD(TestCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        nombre = connection.settings_dict['NAME']
        assert nombre.startswith('test_'), f"Los tests deben correr en una base de prueba, no en «{nombre}»."

    def setUp(self):
        # Copia de festivos «al día» para el año actual y los vecinos: el sistema no consulta la API
        festivos._memoria.clear()
        self.addCleanup(festivos._memoria.clear)
        hoy = timezone.localdate()
        for anio in {2026, hoy.year - 1, hoy.year, hoy.year + 1}:
            AnioFestivos.objects.update_or_create(anio=anio, defaults={'actualizado_en': timezone.now()})
        Festivo.objects.bulk_create([Festivo(fecha=f, nombre='Festivo de prueba') for f in FESTIVOS_2026])

    # ---------- Datos de prueba ----------
    def crear_proyecto(self, nombre='Guayabal'):
        return Proyecto.objects.create(nombre=nombre, ubicacion='Medellín', sistema_constructivo='Mampostería',
                                       link_planos='https://ejemplo.com/planos')

    def crear_empleado(self, cedula, nombre=None, cargo='Ayudante', ubicacion='Guayabal', **extra):
        return Empleado.objects.create(cedula=cedula, nombre_completo=nombre or f"Empleado {cedula}", cargo=cargo,
                                       ubicacion=ubicacion, **extra)

    def registrar_dia(self, proyecto, fecha, novedades, estado='Completado'):
        """Guarda un día del proyecto: `novedades` = {empleado: 'Asistencia' | 'Retiro' | ...}."""
        maestro, _ = MaestroAsistencia.objects.get_or_create(proyecto=proyecto, fecha=fecha, defaults={'estado': estado})
        for empleado, novedad in novedades.items():
            asiste = novedad == 'Asistencia'
            RegistroEntradaSalida.objects.create(
                maestro=maestro, empleado=empleado, novedad=novedad,
                hora_inicio=time(7) if asiste else None, hora_fin=time(16, 30) if asiste else None,
                horas_comida=Decimal('1.00') if asiste else Decimal('0'), actividad='Mampostería' if asiste else None,
            )
        return maestro

    def iniciar_sesion_admin(self):
        """Superusuario (pasa todos los permisos) que ya cambió su contraseña (si no, el middleware lo redirige)."""
        usuario = Usuario.objects.create_superuser(correo='admin@prueba.com', password='clave-de-prueba-123',
                                                   nombre_completo='Admin Prueba', debe_cambiar_password=False)
        self.client.force_login(usuario)
        return usuario
