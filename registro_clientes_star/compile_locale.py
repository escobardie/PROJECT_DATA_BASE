"""
Compila locale/*/LC_MESSAGES/django.po a .mo sin necesitar GNU gettext
(en Windows no viene instalado). Uso:  python compile_locale.py
Si tenés gettext instalado, también sirve:  python manage.py compilemessages
"""

import ast
import pathlib
import struct


def leer_po(ruta):
    mensajes = {}
    msgid = msgstr = None
    campo = None
    for linea in ruta.read_text(encoding="utf-8").splitlines():
        linea = linea.strip()
        if linea.startswith("msgid "):
            if msgid is not None:
                mensajes[msgid] = msgstr
            msgid, msgstr, campo = ast.literal_eval(linea[6:]), "", "id"
        elif linea.startswith("msgstr "):
            msgstr, campo = ast.literal_eval(linea[7:]), "str"
        elif linea.startswith('"') and campo:
            valor = ast.literal_eval(linea)
            if campo == "id":
                msgid += valor
            else:
                msgstr += valor
    if msgid is not None:
        mensajes[msgid] = msgstr
    return {k: v for k, v in mensajes.items() if v}


def escribir_mo(mensajes, ruta):
    claves = sorted(mensajes)
    ids = [k.encode("utf-8") for k in claves]
    strs = [mensajes[k].encode("utf-8") for k in claves]
    n = len(claves)
    inicio_ids = 7 * 4
    inicio_strs = inicio_ids + n * 8
    datos = inicio_strs + n * 8
    tabla_ids, tabla_strs, cuerpo = [], [], b""
    for b in ids:
        tabla_ids.append((len(b), datos + len(cuerpo)))
        cuerpo += b + b"\0"
    for b in strs:
        tabla_strs.append((len(b), datos + len(cuerpo)))
        cuerpo += b + b"\0"
    salida = struct.pack("<7I", 0x950412DE, 0, n, inicio_ids, inicio_strs, 0, 0)
    for largo, pos in tabla_ids + tabla_strs:
        salida += struct.pack("<2I", largo, pos)
    ruta.write_bytes(salida + cuerpo)


if __name__ == "__main__":
    base = pathlib.Path(__file__).resolve().parent / "locale"
    for po in base.rglob("*.po"):
        mensajes = leer_po(po)
        escribir_mo(mensajes, po.with_suffix(".mo"))
        print(f"{po.relative_to(base)}: {len(mensajes) - ('' in mensajes)} mensajes")
