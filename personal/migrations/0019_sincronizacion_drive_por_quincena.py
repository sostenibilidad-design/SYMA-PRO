from django.db import migrations, models


def borrar_estado(apps, schema_editor):
    """La fila única de antes es solo estado de la sincronización: se borra y la siguiente consulta crea la de su quincena."""
    apps.get_model('personal', 'SincronizacionDrive').objects.all().delete()


class Migration(migrations.Migration):

    dependencies = [
        ('personal', '0018_sincronizacion_drive'),
    ]

    operations = [
        migrations.RunPython(borrar_estado, migrations.RunPython.noop),
        migrations.AddField(
            model_name='sincronizaciondrive',
            name='quincena',
            field=models.CharField(default='', help_text='Quincena del archivo, p. ej. «2026-12-2Q».', max_length=10, unique=True),
            preserve_default=False,
        ),
        migrations.AddField(
            model_name='sincronizaciondrive',
            name='ultima_exitosa',
            field=models.DateTimeField(blank=True, help_text='Última vez que se pudo leer Drive (con o sin cambios); no cambia si Drive falla.', null=True),
        ),
    ]
