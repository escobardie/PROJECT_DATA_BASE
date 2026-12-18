"""
Días hábiles de obra (lunes a viernes).

Los feriados todavía no se descuentan: si se suman, este es
el único lugar a tocar.
"""

from datetime import date, timedelta


def es_habil(dia: date) -> bool:
    return dia.weekday() < 5


def primer_dia_habil(dia: date) -> date:
    """Si la obra arranca un sábado o domingo, empieza el lunes."""
    while not es_habil(dia):
        dia += timedelta(days=1)
    return dia


def dias_de_obra(inicio: date | None, dias: int | None) -> list[date]:
    """
    Los ``dias`` hábiles que ocupa una obra que arranca en
    ``inicio`` (incluido). Lista vacía si falta alguno de los dos.
    """

    if not inicio or not dias or dias < 1:
        return []

    ocupados = []
    dia = primer_dia_habil(inicio)
    while len(ocupados) < dias:
        if es_habil(dia):
            ocupados.append(dia)
        dia += timedelta(days=1)
    return ocupados


def fin_de_obra(inicio: date | None, dias: int | None) -> date | None:
    """Último día hábil ocupado, o None si no se puede calcular."""
    ocupados = dias_de_obra(inicio, dias)
    return ocupados[-1] if ocupados else None
