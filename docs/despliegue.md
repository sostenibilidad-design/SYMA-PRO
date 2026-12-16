# Despliegue

## Migraciones

Cada despliegue que traiga migraciones nuevas necesita correr `migrate` contra la base de producción **antes** de que
la nueva revisión reciba tráfico: el código nuevo consulta tablas que todavía no existen y falla.

```bash
python manage.py migrate --noinput
```

Para ver qué migraciones faltan sin aplicarlas: `python manage.py showmigrations | grep "\[ \]"`.
Para ver el SQL de una migración: `python manage.py sqlmigrate <app> <número>`.

| Migración | Qué hace |
|---|---|
| `personal.0018_sincronizacion_drive` | Crea la tabla `sincronizacion_drive` (estado de la sincronización con Drive). Solo crea; no toca tablas existentes. |
| `personal.0019_sincronizacion_drive_por_quincena` | Borra la fila de estado de `sincronizacion_drive` (se recrea sola) y agrega `quincena` (única) y `ultima_exitosa`. |
