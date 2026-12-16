from django.db import models

class Empleado(models.Model):
    cedula = models.CharField(max_length=20, primary_key=True, unique=True)
    nombre_completo = models.CharField(max_length=150, null=True, blank=True)
    cargo = models.CharField(max_length=100, null=True, blank=True)
    salario = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True, default=0)
    ubicacion = models.CharField(max_length=255, null=True, blank=True)
    cuadrilla = models.CharField(max_length=100, null=True, blank=True)

    # Estado: lo mantiene la sincronización con «Cargos» Un empleado nunca se borra.
    activo = models.BooleanField(default=True)
    fecha_retiro = models.DateField(null=True, blank=True, help_text="Fecha de su novedad «Retiro» (si está inactivo).")
    fecha_reactivacion = models.DateField(
        null=True, blank=True, help_text="Día de la sincronización en que volvió a aparecer en «Cargos» tras un retiro.")
    falta_en_cargos_desde = models.DateField(
        null=True, blank=True, help_text="Primer día en que la sincronización no lo encontró en «Cargos».")

    class Meta:
        db_table = 'empleados'  # Nombre explícito de la tabla en la BD
        verbose_name = 'Empleado'
        verbose_name_plural = 'Empleados'

    def __str__(self):
        return f"{self.nombre_completo} - {self.cargo}"


class SincronizacionDrive(models.Model):
    """Estado de la sincronización Drive → MySQL, una fila por quincena (su archivo). La usa personal/sincronizacion.py."""
    quincena = models.CharField(max_length=10, unique=True, help_text="Quincena del archivo, p. ej. «2026-12-2Q».")
    version = models.PositiveIntegerField(default=0, help_text="Sube cada vez que una sincronización trae cambios de Drive.")
    ultimo_intento = models.DateTimeField(null=True, blank=True, help_text="Última vez que se consultó Drive.")
    ultima_revision_drive = models.CharField(
        max_length=200, blank=True, default='', help_text="«id:modifiedTime» del archivo de la quincena ya sincronizado.")
    ultimo_error = models.TextField(blank=True, default='', help_text="Error del último intento (vacío si salió bien).")
    ultima_exitosa = models.DateTimeField(
        null=True, blank=True, help_text="Última vez que se pudo leer Drive (con o sin cambios); no cambia si Drive falla.")

    class Meta:
        db_table = 'sincronizacion_drive'
        verbose_name = 'Sincronización con Drive'
        verbose_name_plural = 'Sincronización con Drive'

    def __str__(self):
        return f"{self.quincena} · versión {self.version}"
