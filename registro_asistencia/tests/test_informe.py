"""Ítem 6 · Columna «Horas laborales totales» del informe quincenal (D12)."""
from datetime import date
from decimal import Decimal

from registro_asistencia.views import filas_del_informe

from .base import BaseConBD


class ColumnaHorasLaboralesTests(BaseConBD):
    """D12: la columna «Horas laborales totales» del informe usa horas_laborales, no el total interno."""

    def test_el_domingo_no_entra_en_la_columna(self):
        proyecto = self.crear_proyecto()
        ana = self.crear_empleado('100', 'Ana')
        self.registrar_dia(proyecto, date(2026, 10, 5), {ana: 'Asistencia'})    # lunes 7:00-16:30, 1 h de comida
        self.registrar_dia(proyecto, date(2026, 10, 11), {ana: 'Asistencia'})   # domingo, mismo horario
        filas, totales = filas_del_informe(proyecto, date(2026, 10, 1), date(2026, 10, 15))
        self.assertEqual(filas[0]['horas_totales'], Decimal('8.50'))       # con el total interno saldría 17.00
        self.assertEqual(totales['horas_totales'], Decimal('8.50'))
