"""Tests de caracterización de liquidacion.py: fijan cómo calcula HOY el módulo.

Si un cambio posterior altera un resultado, el test falla y se ve qué regla se movió. Donde el comportamiento actual
no coincide con docs/horas_extra.md (D1-D11), el test lo dice en su docstring con «DIFERENCIA»: se deja el resultado
actual a propósito, porque este conjunto de tests no corrige nada.

Calendario usado (primera quincena de octubre de 2026, del 1 al 15):
    jue 1  vie 2  | sáb 3  dom 4 | lun 5 ... vie 9 | sáb 10  dom 11 | lun 12 (FESTIVO) | mar 13  mié 14  jue 15
    Días hábiles: 1, 2, 5, 6, 7, 8, 9, 13, 14, 15 (10 días) -> 8 × 8,5 h + 2 × 8 h = 84 h.

Los festivos se simulan SOLO aquí (mock de `es_festivo`): no se usa la base de datos ni la API. El sistema real
sigue consultando la API de festivos.
"""
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from unittest.mock import patch

from django.test import SimpleTestCase

from registro_asistencia import liquidacion as liq
from registro_asistencia.liquidacion import (
    ASISTENCIA, DESCANSO, DOM_DIURNA, DOM_NOCTURNA, HEO, NOCTURNA, RETIRO,
    DiaEmpleado, clasificar_intervalo, comida_habitual_min, comidas_habituales_del_turno, dias_habiles,
    es_habil, extras_del_dia, horas_de, jornada_min, liquidar, minutos_efectivos, turno, ultimo_dia_habil_antes,
)

FESTIVOS = {date(2026, 10, 12)}            # Día de la Raza (lunes festivo en Colombia)
JORNADAS = dict(liq.JORNADAS_POR_DEFECTO)
INICIO_Q, FIN_Q = date(2026, 10, 1), date(2026, 10, 15)

# Días de la quincena con nombre, para leer los tests
JUE1, VIE2, SAB3, DOM4 = date(2026, 10, 1), date(2026, 10, 2), date(2026, 10, 3), date(2026, 10, 4)
LUN5, MAR6, MIE7, JUE8, VIE9 = (date(2026, 10, d) for d in range(5, 10))
SAB10, DOM11, LUN12_FESTIVO = date(2026, 10, 10), date(2026, 10, 11), date(2026, 10, 12)
MAR13, MIE14, JUE15 = date(2026, 10, 13), date(2026, 10, 14), date(2026, 10, 15)
HABILES_Q = [JUE1, VIE2, LUN5, MAR6, MIE7, JUE8, VIE9, MAR13, MIE14, JUE15]


def t(texto):
    """'07:30' -> time(7, 30)."""
    return datetime.strptime(texto, "%H:%M").time()


def asistencia(fecha, entrada, salida, comida_min=60, multiples=(), historicas=()):
    return DiaEmpleado(
        fecha=fecha, novedad=ASISTENCIA, entrada=t(entrada), salida=t(salida), comida_min=comida_min,
        multiples=[(t(a), t(b)) for a, b in multiples], historicas=list(historicas),
    )


def novedad(fecha, nombre):
    return DiaEmpleado(fecha=fecha, novedad=nombre)


def jornada_exacta(fecha):
    """Día hábil trabajado exactamente su jornada: 7:00-16:30 (lun-jue) o 7:00-16:00 (vie), con 1 h de almuerzo."""
    return asistencia(fecha, "07:00", "16:00" if fecha.weekday() == 4 else "16:30")


def quincena_exacta(excepto=()):
    """Todos los días hábiles de la quincena con jornada exacta, menos los indicados."""
    return [jornada_exacta(d) for d in HABILES_Q if d not in excepto]


class BaseLiquidacion(SimpleTestCase):
    """Reemplaza la consulta de festivos por la lista fija FESTIVOS (solo durante cada test)."""

    def setUp(self):
        parche = patch.object(liq, 'es_festivo', side_effect=lambda d: d in FESTIVOS)
        parche.start()
        self.addCleanup(parche.stop)

    def assertExtras(self, extras, **esperado_min):
        """Compara un Counter de minutos por tipo; los tipos no indicados deben ser 0."""
        nombres = {'heo': HEO, 'noct': NOCTURNA, 'dom_d': DOM_DIURNA, 'dom_n': DOM_NOCTURNA}
        obtenido = {clave: extras.get(tipo, 0) for clave, tipo in nombres.items()}
        self.assertEqual(obtenido, {clave: esperado_min.get(clave, 0) for clave in nombres})


# ---------------------------------------------------------------------------
# 1. Calendario y jornada (D1)
# ---------------------------------------------------------------------------
class CalendarioTests(BaseLiquidacion):

    def test_dias_habiles_son_lunes_a_viernes_sin_festivos(self):
        self.assertTrue(es_habil(LUN5))
        self.assertTrue(es_habil(VIE9))
        self.assertFalse(es_habil(SAB10))
        self.assertFalse(es_habil(DOM11))
        self.assertFalse(es_habil(LUN12_FESTIVO))

    def test_jornada_8_5_h_lunes_a_jueves_y_8_h_viernes(self):
        self.assertEqual(jornada_min(LUN5, JORNADAS), 510)
        self.assertEqual(jornada_min(JUE8, JORNADAS), 510)
        self.assertEqual(jornada_min(VIE9, JORNADAS), 480)

    def test_jornada_cero_en_fin_de_semana_y_festivo(self):
        self.assertEqual(jornada_min(SAB10, JORNADAS), 0)
        self.assertEqual(jornada_min(DOM11, JORNADAS), 0)
        self.assertEqual(jornada_min(LUN12_FESTIVO, JORNADAS), 0)

    def test_dias_habiles_de_la_quincena(self):
        self.assertEqual(list(dias_habiles(INICIO_Q, FIN_Q)), HABILES_Q)
        self.assertEqual(sum(jornada_min(d, JORNADAS) for d in HABILES_Q), 84 * 60)

    def test_ultimo_dia_habil_antes_salta_festivo_y_fin_de_semana(self):
        self.assertEqual(ultimo_dia_habil_antes(MAR13, INICIO_Q), VIE9)

    def test_ultimo_dia_habil_antes_sin_dias_disponibles(self):
        self.assertIsNone(ultimo_dia_habil_antes(JUE1, INICIO_Q))


# ---------------------------------------------------------------------------
# 2. Turno y horas efectivas (D2, D3)
# ---------------------------------------------------------------------------
class HorasEfectivasTests(BaseLiquidacion):

    def test_turno_normal(self):
        ini, fin = turno(asistencia(LUN5, "07:00", "16:30"))
        self.assertEqual((ini, fin), (datetime(2026, 10, 5, 7), datetime(2026, 10, 5, 16, 30)))

    def test_turno_que_pasa_de_medianoche_termina_al_dia_siguiente(self):
        """D3: si la salida es menor que la entrada, la salida es del día siguiente."""
        ini, fin = turno(asistencia(SAB10, "22:00", "06:00"))
        self.assertEqual(fin, datetime(2026, 10, 11, 6))
        self.assertEqual(fin - ini, timedelta(hours=8))

    def test_ejemplo_d2_resta_almuerzo_y_salida_temporal(self):
        """D2: 7:00-17:00 = 10 h − 1 h almuerzo − 1 h (15:00-16:00) = 8 h."""
        dia = asistencia(LUN5, "07:00", "17:00", multiples=[("15:00", "16:00")])
        self.assertEqual(minutos_efectivos(dia), 480)

    def test_salida_temporal_en_turno_nocturno(self):
        dia = asistencia(SAB10, "22:00", "06:00", comida_min=0, multiples=[("01:00", "02:00")])
        self.assertEqual(minutos_efectivos(dia), 420)

    def test_sin_horas_da_cero(self):
        self.assertEqual(minutos_efectivos(novedad(LUN5, ASISTENCIA)), 0)

    def test_nunca_es_negativo(self):
        self.assertEqual(minutos_efectivos(asistencia(LUN5, "07:00", "08:00", comida_min=120)), 0)


# ---------------------------------------------------------------------------
# 3. Comida habitual del proyecto (D2)
# ---------------------------------------------------------------------------
class ComidaHabitualTests(BaseLiquidacion):

    def test_almuerzo_por_defecto_de_12_a_13(self):
        self.assertEqual(comidas_habituales_del_turno('Guayabal', LUN5, t("07:00"), t("16:30")),
                         [('almuerzo', time(12), time(13))])
        self.assertEqual(comida_habitual_min('Guayabal', LUN5, t("07:00"), t("16:30")), 60)

    def test_salida_a_las_12_no_cruza_el_almuerzo(self):
        self.assertEqual(comida_habitual_min('Guayabal', LUN5, t("07:00"), t("12:00")), 0)

    def test_salida_a_las_12_30_cruza_media_hora(self):
        self.assertEqual(comida_habitual_min('Guayabal', LUN5, t("07:00"), t("12:30")), 30)

    def test_ciudadela_andina_desayuno_y_almuerzo(self):
        """D2: Ciudadela Andina = 1,5 h. El nombre no distingue mayúsculas ni espacios de los lados.

        DIFERENCIA con D2: el documento pide 1,5 h fijas (campo del Proyecto). El código solo resta lo que el turno
        cruza de las franjas 8:00-8:30 y 12:00-13:00 (fijas en código): un turno que empieza a las 9:00 resta 1 h.
        """
        self.assertEqual(comida_habitual_min('  CIUDADELA ANDINA ', LUN5, t("07:00"), t("16:30")), 90)
        self.assertEqual(comida_habitual_min('Ciudadela Andina', LUN5, t("09:00"), t("17:00")), 60)

    def test_turno_nocturno_revisa_el_dia_siguiente(self):
        self.assertEqual(comidas_habituales_del_turno('Guayabal', LUN5, t("22:00"), t("13:00")),
                         [('almuerzo', time(12), time(13))])

    def test_sin_horas_no_hay_comida(self):
        self.assertEqual(comidas_habituales_del_turno('Guayabal', LUN5, None, t("16:30")), [])


# ---------------------------------------------------------------------------
# 4. Clasificación por día y franja (D5, D6)
# ---------------------------------------------------------------------------
class ClasificarIntervaloTests(BaseLiquidacion):

    def test_corte_de_las_6_am(self):
        self.assertExtras(clasificar_intervalo(datetime(2026, 10, 5, 5), datetime(2026, 10, 5, 7)), heo=60, noct=60)

    def test_corte_de_las_7_pm(self):
        self.assertExtras(clasificar_intervalo(datetime(2026, 10, 5, 18), datetime(2026, 10, 5, 20)), heo=60, noct=60)

    def test_domingo_es_dominical(self):
        self.assertExtras(clasificar_intervalo(datetime(2026, 10, 11, 18), datetime(2026, 10, 11, 20)),
                          dom_d=60, dom_n=60)

    def test_festivo_es_dominical(self):
        self.assertExtras(clasificar_intervalo(datetime(2026, 10, 12, 10), datetime(2026, 10, 12, 11)), dom_d=60)

    def test_sabado_es_ordinario(self):
        """D5: el sábado se clasifica como ordinario (diurno o nocturno)."""
        self.assertExtras(clasificar_intervalo(datetime(2026, 10, 10, 17), datetime(2026, 10, 10, 21)),
                          heo=120, noct=120)

    def test_d6_sabado_a_domingo_se_parte_en_la_medianoche(self):
        """D6: sáb 23:00 → dom 01:00 = 1 h nocturna ordinaria + 1 h dominical nocturna."""
        self.assertExtras(clasificar_intervalo(datetime(2026, 10, 10, 23), datetime(2026, 10, 11, 1)),
                          noct=60, dom_n=60)

    def test_domingo_a_lunes_se_parte_en_la_medianoche(self):
        self.assertExtras(clasificar_intervalo(datetime(2026, 10, 4, 23), datetime(2026, 10, 5, 1)),
                          dom_n=60, noct=60)

    def test_domingo_a_lunes_festivo_todo_dominical(self):
        self.assertExtras(clasificar_intervalo(datetime(2026, 10, 11, 23), datetime(2026, 10, 12, 1)), dom_n=120)


# ---------------------------------------------------------------------------
# 5. Extras de un día (D5, D6, D8)
# ---------------------------------------------------------------------------
class ExtrasDelDiaTests(BaseLiquidacion):

    def test_ejemplo_d8_lunes_7_a_21(self):
        """D8: lunes 7:00-21:00 → extras desde 16:30: 2,5 h ordinarias diurnas y 2 h nocturnas."""
        extras, efectivos, falta = extras_del_dia(asistencia(LUN5, "07:00", "21:00"), JORNADAS)
        self.assertExtras(extras, heo=150, noct=120)
        self.assertEqual((efectivos, falta), (780, 0))

    def test_jornada_exacta_no_genera_extras(self):
        extras, efectivos, falta = extras_del_dia(jornada_exacta(LUN5), JORNADAS)
        self.assertExtras(extras)
        self.assertEqual((efectivos, falta), (510, 0))

    def test_viernes_jornada_de_8_h(self):
        extras, _, falta = extras_del_dia(asistencia(VIE9, "07:00", "17:00"), JORNADAS)
        self.assertExtras(extras, heo=60)
        self.assertEqual(falta, 0)

    def test_dia_corto_deja_minutos_faltantes(self):
        """D8: 7:00-15:00 con 1 h de almuerzo = 7 h; faltan 1,5 h para la jornada de 8,5 h."""
        extras, efectivos, falta = extras_del_dia(asistencia(MAR6, "07:00", "15:00"), JORNADAS)
        self.assertExtras(extras)
        self.assertEqual((efectivos, falta), (420, 90))

    def test_asistencia_sin_horas_falta_toda_la_jornada(self):
        extras, efectivos, falta = extras_del_dia(novedad(LUN5, ASISTENCIA), JORNADAS)
        self.assertExtras(extras)
        self.assertEqual((efectivos, falta), (0, 510))

    def test_salida_temporal_en_la_cola_del_turno(self):
        """Lunes 7:00-21:00, 1 h de almuerzo y salida temporal 19:30-20:30: 12 h efectivas, 3,5 h extra.

        DIFERENCIA con D8 (pseudocódigo `clasificar_cola(tramos_trabajados)`): el documento toma las últimas 3,5 h
        TRABAJADAS (sin la salida temporal) → 2,5 h diurnas + 1 h nocturna. El código toma 17:30-21:00 seguido,
        incluyendo la salida → 1,5 h diurnas + 2 h nocturnas.
        """
        dia = asistencia(LUN5, "07:00", "21:00", multiples=[("19:30", "20:30")])
        extras, efectivos, _ = extras_del_dia(dia, JORNADAS)
        self.assertEqual(efectivos, 720)
        self.assertExtras(extras, heo=90, noct=120)

    def test_sabado_todo_es_extra_ordinaria_menos_la_comida(self):
        """D5: el sábado todas las horas son extra ordinarias; la comida se resta de la franja diurna."""
        extras, efectivos, falta = extras_del_dia(asistencia(SAB10, "07:00", "13:00"), JORNADAS)
        self.assertExtras(extras, heo=300)
        self.assertEqual((efectivos, falta), (300, 0))

    def test_sabado_con_salida_temporal(self):
        dia = asistencia(SAB10, "07:00", "13:00", comida_min=0, multiples=[("09:00", "10:00")])
        self.assertExtras(extras_del_dia(dia, JORNADAS)[0], heo=300)

    def test_domingo_todo_es_dominical(self):
        extras, _, _ = extras_del_dia(asistencia(DOM11, "08:00", "14:00"), JORNADAS)
        self.assertExtras(extras, dom_d=300)

    def test_festivo_entre_semana_todo_es_festivo(self):
        extras, _, falta = extras_del_dia(asistencia(LUN12_FESTIVO, "08:00", "12:00", comida_min=0), JORNADAS)
        self.assertExtras(extras, dom_d=240)
        self.assertEqual(falta, 0)

    def test_d6_turno_sabado_noche_a_domingo(self):
        """D6: sáb 20:00 → dom 02:00 = 4 h nocturnas ordinarias + 2 h dominicales nocturnas."""
        extras, efectivos, _ = extras_del_dia(asistencia(SAB10, "20:00", "02:00", comida_min=0), JORNADAS)
        self.assertExtras(extras, noct=240, dom_n=120)
        self.assertEqual(efectivos, 360)

    def test_comida_en_domingo_se_resta_primero_de_la_diurna(self):
        extras, _, _ = extras_del_dia(asistencia(DOM11, "18:00", "21:00", comida_min=90), JORNADAS)
        self.assertExtras(extras, dom_d=0, dom_n=90)


# ---------------------------------------------------------------------------
# 6. Liquidación de la quincena (D4, D5, D8, D9, D10, umbral dinámico, retiro)
# ---------------------------------------------------------------------------
class LiquidarTests(BaseLiquidacion):

    def liquidar(self, dias):
        return liquidar(dias, FIN_Q, JORNADAS, INICIO_Q)

    def assertHoras(self, res, **esperado):
        """Compara las horas del resultado (Decimal con 2 decimales)."""
        claves = {'heo': HEO, 'noct': NOCTURNA, 'dom_d': DOM_DIURNA, 'dom_n': DOM_NOCTURNA}
        for clave, valor in esperado.items():
            obtenido = res['extras'][claves[clave]] if clave in claves else res[clave]
            self.assertEqual(obtenido, Decimal(valor), clave)

    def test_quincena_exacta(self):
        res = self.liquidar(quincena_exacta())
        self.assertHoras(res, heo='0.00', noct='0.00', dom_d='0.00', dom_n='0.00',
                         total='84.00', umbral='84.00', horas_base='84.00', horas_deducir='0.00')
        self.assertTrue(res['cuadra'])
        self.assertEqual(res['resumen_novedades'], {})
        self.assertEqual(res['novedades_deducir'], [])
        self.assertIsNone(res['fecha_ingreso'])
        self.assertIsNone(res['fecha_retiro'])
        self.assertEqual(res['dias_retiro'], 0)

    def test_escenario_a_heo_pagan_la_deuda(self):
        """Ejemplo del documento (sección 5): falta el martes y trabaja 9,5 h efectivas los otros 9 días.

        Total 85,5 h; umbral 75,5 h; 10 h HEO − 8,5 h de deuda = 1,5 h HEO a pagar.
        """
        dias = [asistencia(d, "07:00", "17:30") for d in HABILES_Q if d != MAR6] + [novedad(MAR6, 'Ausentismo')]
        res = self.liquidar(dias)
        self.assertHoras(res, heo='1.50', horas_deducir='0.00', total='85.50', umbral='75.50', horas_base='84.00')
        self.assertTrue(res['cuadra'])
        self.assertEqual(res['resumen_novedades'], {'Ausentismo': 1})

    def test_escenario_b_dominicales_no_pagan_deuda(self):
        """D4 (ejemplo de la sección 5): falta el martes, cumple el resto y trabaja 8 h un domingo.

        8 h dominicales a pagar y 8,5 h a deducir.
        """
        dias = quincena_exacta(excepto=[MAR6]) + [novedad(MAR6, 'Ausentismo'), asistencia(DOM11, "08:00", "17:00")]
        res = self.liquidar(dias)
        self.assertHoras(res, heo='0.00', dom_d='8.00', horas_deducir='8.50', total='83.50', umbral='75.50')
        self.assertTrue(res['cuadra'])

    def test_d5_sabado_paga_parte_de_la_deuda(self):
        """D5: Carlos falta el martes (8,5 h) y trabaja 4,5 h diurnas el sábado → queda debiendo 4 h."""
        dias = quincena_exacta(excepto=[MAR6]) + [
            novedad(MAR6, 'Ausentismo'), asistencia(SAB10, "07:00", "11:30", comida_min=0)]
        res = self.liquidar(dias)
        self.assertHoras(res, heo='0.00', horas_deducir='4.00')

    def test_permiso_no_remunerado_tambien_es_deuda(self):
        dias = quincena_exacta(excepto=[MAR6]) + [novedad(MAR6, 'Permiso no remunerado')]
        self.assertHoras(self.liquidar(dias), horas_deducir='8.50', umbral='75.50')

    def test_nocturnas_no_pagan_deuda(self):
        """D4/D8: las nocturnas se pagan siempre y nunca cubren la deuda."""
        dias = quincena_exacta(excepto=[MAR6]) + [
            novedad(MAR6, 'Ausentismo'), asistencia(SAB10, "20:00", "23:00", comida_min=0)]
        self.assertHoras(self.liquidar(dias), heo='0.00', noct='3.00', horas_deducir='8.50')

    def test_d8_faltantes_de_dias_cortos_se_pagan_con_heo(self):
        """D8: el lunes hace 2,5 h HEO + 2 h nocturnas; el martes le faltan 2,5 h → se pagan con las HEO del lunes."""
        dias = quincena_exacta(excepto=[LUN5, MAR6]) + [
            asistencia(LUN5, "07:00", "21:00"), asistencia(MAR6, "07:00", "14:00")]
        res = self.liquidar(dias)
        self.assertHoras(res, heo='0.00', noct='2.00', horas_deducir='0.00')
        self.assertTrue(res['cuadra'])

    def test_grupo_b_hueco_consume_heo(self):
        """Vacaciones el martes y 4,5 h HEO el sábado: el hueco de 8,5 h se come las 4,5 h HEO; no se debe nada.

        DIFERENCIA con el documento (secciones 1.1 y 3.2): el Grupo B «inyecta la jornada» como horas efectivas
        (total = Σ efectivas + horas Grupo B) y no toca la bolsa: las 4,5 h HEO se pagarían. En el código el Grupo B
        no suma a las horas totales y deja un «hueco» que se cubre con las HEO sobrantes (ninguna decisión D1-D11
        describe ese hueco).
        """
        dias = quincena_exacta(excepto=[MAR6]) + [
            novedad(MAR6, 'Vacaciones'), asistencia(SAB10, "07:00", "11:30", comida_min=0)]
        res = self.liquidar(dias)
        self.assertHoras(res, heo='0.00', horas_deducir='0.00', total='80.00', umbral='84.00')
        self.assertTrue(res['cuadra'])
        self.assertEqual(res['resumen_novedades'], {'Vacaciones': 1})

    def test_grupo_b_hueco_con_heo_suficientes_deja_el_sobrante(self):
        dias = quincena_exacta(excepto=[MAR6]) + [
            novedad(MAR6, 'Incapacidad general'), asistencia(SAB10, "07:00", "17:00", comida_min=0)]
        self.assertHoras(self.liquidar(dias), heo='1.50')

    def test_d9_sancion_no_se_compensa_ni_entra_al_umbral(self):
        """D9: la sanción no se paga, no se compensa con extras, no entra a la deuda ni al umbral."""
        dias = quincena_exacta(excepto=[MIE7]) + [
            novedad(MIE7, 'Sanción'), asistencia(SAB10, "07:00", "11:30", comida_min=0)]
        res = self.liquidar(dias)
        self.assertHoras(res, heo='4.50', horas_deducir='0.00', umbral='75.50')
        self.assertEqual(res['novedades_deducir'], ['07/10/2026: sanción, día no pagado'])
        self.assertEqual(res['resumen_novedades'], {'Sanción': 1})

    def test_saldo_historico_a_favor_se_suma_despues_de_la_nivelacion(self):
        """Sección 1.7: las horas pendientes a favor no pagan deuda; se suman al final."""
        dias = quincena_exacta(excepto=[MAR6, MIE7]) + [
            novedad(MAR6, 'Ausentismo'),
            asistencia(MIE7, "07:00", "16:30", historicas=[('Pendiente', 'Extras Diurnas', 120)]),
        ]
        self.assertHoras(self.liquidar(dias), heo='2.00', horas_deducir='8.50')

    def test_saldo_historico_por_tipo(self):
        dias = quincena_exacta(excepto=[MIE7]) + [asistencia(MIE7, "07:00", "16:30", historicas=[
            ('Pendiente', 'Extras Nocturnas', 120), ('Pendiente', 'Festivas Diurnas', 30),
            ('Pendiente', 'Festivas Nocturnas', 45)])]
        self.assertHoras(self.liquidar(dias), noct='2.00', dom_d='0.50', dom_n='0.75')

    def test_saldo_historico_a_deducir_solo_genera_aviso(self):
        """Sección 1.7: las horas a deducir no se restan; generan una novedad de deducción con texto automático."""
        dias = quincena_exacta(excepto=[MIE7]) + [
            asistencia(MIE7, "07:00", "16:30", historicas=[('Deducir', 'Festivas Diurnas', 90)])]
        res = self.liquidar(dias)
        self.assertHoras(res, heo='0.00', dom_d='0.00', horas_deducir='0.00')
        self.assertEqual(res['novedades_deducir'],
                         ['Al empleado se le deberá deducir 1.5 horas del tipo: extra dominical/festiva diurna'])

    def test_d10_saldo_historico_suma_bloques_de_varios_dias(self):
        """Dos bloques del mismo tipo en días distintos se suman.

        DIFERENCIA con D10: el documento limita a 4 bloques por empleado y QUINCENA, sin repetir el tipo
        (unique empleado-quincena-sentido-tipo). El código valida el máximo por REGISTRO (día), así que en la
        quincena se pueden acumular más bloques y repetir el tipo; `liquidar` los suma todos.
        """
        dias = quincena_exacta(excepto=[MIE7, JUE8]) + [
            asistencia(MIE7, "07:00", "16:30", historicas=[('Pendiente', 'Extras Diurnas', 60)]),
            asistencia(JUE8, "07:00", "16:30", historicas=[('Pendiente', 'Extras Diurnas', 60)]),
        ]
        self.assertHoras(self.liquidar(dias), heo='2.00')

    def test_descanso_no_entra_al_resumen_ni_al_umbral(self):
        res = self.liquidar(quincena_exacta() + [novedad(SAB10, DESCANSO), novedad(DOM11, DESCANSO)])
        self.assertEqual(res['resumen_novedades'], {})
        self.assertHoras(res, umbral='84.00', horas_deducir='0.00')

    def test_umbral_dinamico_empleado_nuevo(self):
        """Sección 1.4: primer registro el miércoles 7 → umbral y horas base desde ese día (6 días hábiles)."""
        res = self.liquidar([jornada_exacta(d) for d in HABILES_Q if d >= MIE7])
        self.assertEqual(res['fecha_ingreso'], MIE7)
        self.assertEqual(res['dias_desde_ingreso'], 6)
        self.assertHoras(res, umbral='50.50', horas_base='50.50', total='50.50', heo='0.00')
        self.assertTrue(res['cuadra'])

    def test_no_es_nuevo_si_empieza_el_primer_dia_de_la_quincena(self):
        res = self.liquidar(quincena_exacta())
        self.assertIsNone(res['fecha_ingreso'])
        self.assertIsNone(res['dias_desde_ingreso'])

    def test_es_nuevo_solo_si_quedan_dias_habiles_antes_de_su_primer_registro(self):
        """Quincena 2 de octubre (16-31): empezar el viernes 16 (primer día) no es «nuevo»; empezar el sábado 17
        sí, porque el viernes 16 es hábil y quedó antes."""
        inicio, fin = date(2026, 10, 16), date(2026, 10, 31)
        self.assertIsNone(liquidar([jornada_exacta(inicio)], fin, JORNADAS, inicio)['fecha_ingreso'])
        sab17 = date(2026, 10, 17)
        self.assertEqual(liquidar([asistencia(sab17, "07:00", "11:00", 0)], fin, JORNADAS, inicio)['fecha_ingreso'],
                         sab17)

    def test_retiro(self):
        """Trabaja exacto hasta el viernes 9 y el retiro se marca el martes 13 (el lunes 12 es festivo).

        Días de retiro: del sábado 10 al jueves 15 = 6. Horas base: hasta el día anterior al retiro = 58,5 h.
        """
        dias = [jornada_exacta(d) for d in HABILES_Q if d <= VIE9] + [novedad(MAR13, RETIRO)]
        res = self.liquidar(dias)
        self.assertEqual(res['fecha_retiro'], MAR13)
        self.assertEqual(res['dias_retiro'], 6)
        self.assertHoras(res, horas_base='58.50', umbral='58.50', total='58.50', horas_deducir='0.00')
        self.assertEqual(res['resumen_novedades'], {RETIRO: 1})
        self.assertTrue(res['cuadra'])

    def test_retiro_el_primer_dia_de_la_quincena(self):
        res = self.liquidar([novedad(JUE1, RETIRO)])
        self.assertEqual(res['dias_retiro'], 15)
        self.assertHoras(res, horas_base='0.00')

    def test_sin_registros(self):
        res = self.liquidar([])
        self.assertHoras(res, total='0.00', umbral='0.00', horas_base='0.00', horas_deducir='0.00', heo='0.00')
        self.assertIsNone(res['fecha_ingreso'])

    def test_jornadas_none_usa_las_de_por_defecto(self):
        self.assertEqual(liquidar(quincena_exacta(), FIN_Q, None, INICIO_Q)['umbral'], Decimal('84.00'))


class HorasLaboralesTests(BaseLiquidacion):
    """D12: «Horas laborales totales» = minutos diurnos de lunes a sábado no festivos (sin comida ni salidas)
    + históricas «Pendiente» diurnas − «Deducir» diurnas. El total interno (cuadre) no cambia."""

    def laborales(self, *dias):
        return liquidar(list(dias), FIN_Q, JORNADAS, INICIO_Q)

    def assertLaborales(self, res, horas, total=None):
        self.assertEqual(res['horas_laborales'], Decimal(horas))
        if total is not None:
            self.assertEqual(res['total'], Decimal(total))       # el total interno sigue igual

    def test_lunes_7_a_21_suma_solo_lo_diurno(self):
        self.assertLaborales(self.laborales(asistencia(LUN5, "07:00", "21:00")), '11.00', total='13.00')

    def test_sabado_de_dia_suma_todo(self):
        self.assertLaborales(self.laborales(asistencia(SAB10, "07:00", "12:00", comida_min=0)), '5.00', total='5.00')

    def test_domingo_no_suma(self):
        self.assertLaborales(self.laborales(asistencia(DOM11, "07:00", "15:00")), '0.00', total='7.00')

    def test_sabado_noche_a_domingo_no_suma(self):
        self.assertLaborales(self.laborales(asistencia(SAB10, "20:00", "02:00", comida_min=0)), '0.00', total='6.00')

    def test_festivo_entre_semana_no_suma(self):
        self.assertLaborales(self.laborales(asistencia(LUN12_FESTIVO, "07:00", "15:00")), '0.00', total='7.00')

    def test_jornada_de_noche_solo_suma_lo_diurno_menos_la_comida(self):
        self.assertLaborales(self.laborales(asistencia(LUN5, "14:00", "23:00")), '4.00', total='8.00')

    def test_pendiente_diurna_suma(self):
        dia = asistencia(LUN5, "14:00", "23:00", historicas=[('Pendiente', 'Extras Diurnas', 180)])
        self.assertLaborales(self.laborales(dia), '7.00')

    def test_pendiente_nocturna_no_suma(self):
        dia = asistencia(LUN5, "14:00", "23:00", historicas=[('Pendiente', 'Extras Nocturnas', 180)])
        self.assertLaborales(self.laborales(dia), '4.00')

    def test_deducir_diurna_resta(self):
        dia = asistencia(LUN5, "14:00", "23:00", historicas=[('Deducir', 'Extras Diurnas', 120)])
        self.assertLaborales(self.laborales(dia), '2.00')

    def test_puede_quedar_negativo(self):
        dia = asistencia(LUN5, "14:00", "23:00", historicas=[('Deducir', 'Extras Diurnas', 360)])
        self.assertLaborales(self.laborales(dia), '-2.00')


# ---------------------------------------------------------------------------
# 7. Redondeo
# ---------------------------------------------------------------------------
class HorasDeTests(SimpleTestCase):

    def test_minutos_a_horas_con_dos_decimales(self):
        self.assertEqual(horas_de(0), Decimal('0.00'))
        self.assertEqual(horas_de(510), Decimal('8.50'))
        self.assertEqual(horas_de(20), Decimal('0.33'))
        self.assertEqual(horas_de(1), Decimal('0.02'))
