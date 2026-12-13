"""
Importes en letras, como en los documentos comerciales:

    importe_en_letras(Decimal("1250.5"), "ARS")
    → "Son pesos mil doscientos cincuenta con 50/100"
"""

from decimal import ROUND_HALF_UP, Decimal

UNIDADES = (
    "cero", "uno", "dos", "tres", "cuatro", "cinco", "seis", "siete", "ocho", "nueve",
    "diez", "once", "doce", "trece", "catorce", "quince", "dieciséis", "diecisiete",
    "dieciocho", "diecinueve", "veinte", "veintiuno", "veintidós", "veintitrés",
    "veinticuatro", "veinticinco", "veintiséis", "veintisiete", "veintiocho",
    "veintinueve",
)

DECENAS = (
    "", "", "", "treinta", "cuarenta", "cincuenta", "sesenta", "setenta", "ochenta",
    "noventa",
)

CENTENAS = (
    "", "ciento", "doscientos", "trescientos", "cuatrocientos", "quinientos",
    "seiscientos", "setecientos", "ochocientos", "novecientos",
)

MONEDAS = {
    "ARS": "pesos",
    "USD": "dólares estadounidenses",
}


def _hasta_999(n):
    if n == 100:
        return "cien"

    centenas, resto = divmod(n, 100)
    partes = [CENTENAS[centenas]] if centenas else []

    if resto < 30:
        if resto or not partes:
            partes.append(UNIDADES[resto])
    else:
        decenas, unidades = divmod(resto, 10)
        partes.append(
            DECENAS[decenas] + (f" y {UNIDADES[unidades]}" if unidades else "")
        )

    return " ".join(partes)


def _apocopar(texto):
    """'uno' delante de 'mil' o 'millones' pasa a 'un' (veintiún mil)."""

    if texto.endswith("veintiuno"):
        return texto[:-len("veintiuno")] + "veintiún"
    if texto.endswith("uno"):
        return texto[:-1]
    return texto


def numero_en_letras(n: int) -> str:
    if n < 0:
        return f"menos {numero_en_letras(-n)}"
    if n < 1000:
        return _hasta_999(n)

    if n < 1_000_000:
        miles, resto = divmod(n, 1000)
        cabeza = "mil" if miles == 1 else f"{_apocopar(_hasta_999(miles))} mil"
        return f"{cabeza} {_hasta_999(resto)}" if resto else cabeza

    millones, resto = divmod(n, 1_000_000)
    cabeza = (
        "un millón" if millones == 1
        else f"{_apocopar(numero_en_letras(millones))} millones"
    )
    return f"{cabeza} {numero_en_letras(resto)}" if resto else cabeza


def importe_en_letras(importe, moneda="ARS") -> str:
    """
    "Son <moneda> <entero en letras> con <centavos>/100".
    """

    importe = Decimal(importe or 0).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    entero = int(importe)
    centavos = int((importe - entero) * 100)
    nombre = MONEDAS.get(moneda, moneda or "").strip()

    return f"Son {nombre} {numero_en_letras(entero)} con {centavos:02d}/100".replace("  ", " ")
