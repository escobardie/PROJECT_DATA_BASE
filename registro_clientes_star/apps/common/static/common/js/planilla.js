/*
 * Resumen en vivo de la planilla principal de un formulario.
 *
 * La planilla es el inline indicado en <section class="planilla-ventas"
 * data-inline="PREFIJO"> (o varios, separados por espacios: bloques que
 * se suman en un solo resumen). Este script recorre sus filas y completa los
 * elementos del resumen (#resumen-planilla):
 *
 *   data-rp="items|unidades|subtotal|descuentos|impuestos|total|neto|
 *            costo|margen|margen-pct|margen-barra|composicion"
 *
 *   data-rp-expr="g_mano_de_obra * f_factor_recargo"
 *       Fórmula libre. Variables disponibles:
 *         - los totales anteriores (subtotal, total, costo...);
 *         - g_<tipo>: importe de las filas de ese tipo
 *           (p. ej. g_material, g_mano_de_obra, g_dispositivo);
 *         - f_<campo>: valor de un campo del formulario principal
 *           (editable, o un elemento con data-campo="<campo>").
 *   data-rp-formato="moneda" (por defecto) | "factor" | "pct" | "entero"
 *
 * Los valores de cada fila los completa autocompletar.js al elegir
 * el elemento; este script sólo suma. Configuración del formulario:
 * apps/common/admin_layout.py
 */
(function () {
    "use strict";

    function aNumero(texto) {
        if (texto === null || texto === undefined) return 0;
        var t = String(texto).trim().replace(/[^\d,.\-]/g, "");
        if (!t || t === "-") return 0;
        if (t.indexOf(",") !== -1) t = t.replace(/\./g, "").replace(",", ".");
        var n = parseFloat(t);
        return isNaN(n) ? 0 : n;
    }

    function formatear(n, formato) {
        if (formato === "entero") {
            return n.toLocaleString("es-AR", { maximumFractionDigits: 2 });
        }
        if (formato === "pct") {
            return n.toLocaleString("es-AR", { maximumFractionDigits: 1 }) + "%";
        }
        if (formato === "factor") {
            return "× " + n.toLocaleString("es-AR", {
                minimumFractionDigits: 2,
                maximumFractionDigits: 4,
            });
        }
        return n.toLocaleString("es-AR", {
            minimumFractionDigits: 2,
            maximumFractionDigits: 2,
        });
    }

    function slug(texto) {
        return String(texto)
            .normalize("NFD").replace(/[̀-ͯ]/g, "")
            .toLowerCase().replace(/[^a-z0-9]+/g, "_").replace(/^_|_$/g, "");
    }

    function evaluar(expresion, variables) {
        var codigo = expresion.replace(/[a-z_][a-z0-9_]*/gi, function (n) {
            var v = variables[n];
            return "(" + (typeof v === "number" && isFinite(v) ? v : 0) + ")";
        });
        if (!/^[\d\s.+\-*/()]*$/.test(codigo)) return 0;
        try {
            var r = Function('"use strict"; return (' + codigo + ");")();
            return isFinite(r) ? r : 0;
        } catch (e) {
            return 0;
        }
    }

    // -------------------------------------------------- lectura

    function filas(grupo) {
        return Array.prototype.filter.call(
            grupo.querySelectorAll("tr.form-row"),
            function (tr) {
                if (tr.classList.contains("empty-form")) return false;
                if (tr.id && tr.id.indexOf("__prefix__") !== -1) return false;
                var borrar = tr.querySelector('input[name$="-DELETE"]');
                return !(borrar && borrar.checked);
            }
        );
    }

    function celda(tr, campo) {
        return tr.querySelector("td.field-" + campo);
    }

    function valorFila(tr, prefijo, campo) {
        var el = tr.querySelector('[name^="' + prefijo + '-"][name$="-' + campo + '"]');
        if (el && el.type !== "hidden") return el.value;
        var c = celda(tr, campo);
        return c ? c.innerText.trim() : null;
    }

    function filaConElemento(tr) {
        // La fila cuenta si tiene elegido su elemento principal
        // (el campo con autocompletado) o ya estaba guardada.
        var sel = tr.querySelector("select[data-autocompletar-url]");
        if (sel) return !!sel.value;
        if (tr.querySelector('input[name$="-id"][value]:not([value=""])')) return true;
        // Fila guardada en modo lectura: va precedida por la fila con su nombre.
        var previa = tr.previousElementSibling;
        return !!(previa && !previa.classList.contains("form-row") && previa.querySelector("td[colspan]"));
    }

    // Valor de un campo del formulario principal (fuera de los inlines).
    function valorFormulario(form, campo) {
        var marcado = form.querySelector('[data-campo="' + campo + '"]');
        if (marcado) return aNumero(marcado.textContent);
        var el = form.querySelector('[name="' + campo + '"]');
        if (el && el.type !== "hidden") return aNumero(el.value);
        var ro = form.querySelector(".field-" + campo + " .readonly");
        return ro ? aNumero(ro.textContent) : 0;
    }

    // -------------------------------------------------- cálculo

    function calcular(seccion) {
        var prefijos = seccion.getAttribute("data-inline").split(/\s+/).filter(Boolean);
        var resumen = seccion.querySelector("#resumen-planilla");
        if (!resumen) return;

        var t = { items: 0, unidades: 0, subtotal: 0, descuentos: 0, impuestos: 0, total: 0, costo: 0 };
        var porTipo = {};

        var todas = [];
        prefijos.forEach(function (prefijo) {
            var grupo = document.getElementById(prefijo + "-group");
            if (!grupo) return;
            filas(grupo).forEach(function (tr) { todas.push({ tr: tr, prefijo: prefijo }); });
        });

        todas.forEach(function (fila) {
            var tr = fila.tr;
            var prefijo = fila.prefijo;
            if (!filaConElemento(tr)) return;

            var v = function (campo) { return valorFila(tr, prefijo, campo); };
            var cantidad = aNumero(v("cantidad"));
            var subtotal = aNumero(v("subtotal"));
            var descuento = aNumero(v("descuento_importe"));
            var impuestos = aNumero(v("impuestos_importe"));
            var totalTexto = v("total");
            var total = totalTexto === null ? subtotal - descuento + impuestos : aNumero(totalTexto);
            var tipo = v("tipo") || "Otro";

            t.items += 1;
            t.unidades += cantidad;
            t.subtotal += subtotal;
            t.descuentos += descuento;
            t.impuestos += impuestos;
            t.total += total;
            t.costo += cantidad * aNumero(v("costo_ref"));

            var g = porTipo[tipo] || (porTipo[tipo] = { items: 0, importe: 0, moneda: v("moneda") });
            g.items += 1;
            g.importe += total;
        });

        t.neto = t.subtotal - t.descuentos;
        t.margen = t.neto - t.costo;
        t.margen_pct = t.neto > 0 ? (t.margen / t.neto) * 100 : 0;

        // Variables para las fórmulas.
        var variables = {};
        Object.keys(t).forEach(function (k) { variables[k] = t[k]; });
        Object.keys(porTipo).forEach(function (tipo) {
            variables["g_" + slug(tipo)] = porTipo[tipo].importe;
        });
        var form = seccion.closest("form") || document;
        resumen.querySelectorAll("[data-rp-expr]").forEach(function (el) {
            (el.getAttribute("data-rp-expr").match(/f_[a-z0-9_]+/gi) || []).forEach(function (n) {
                variables[n] = valorFormulario(form, n.slice(2));
            });
        });

        // Totales estándar.
        var poner = function (clave, texto) {
            var el = resumen.querySelector('[data-rp="' + clave + '"]');
            if (el) el.textContent = texto;
            return el;
        };

        poner("items", t.items);
        poner("unidades", formatear(t.unidades, "entero"));
        ["subtotal", "impuestos", "total", "neto", "costo"].forEach(function (k) {
            poner(k, formatear(t[k]));
        });

        var elDesc = poner("descuentos", t.descuentos ? "− " + formatear(t.descuentos) : formatear(0));
        if (elDesc) elDesc.classList.toggle("con-valor", t.descuentos > 0);

        var nivel = t.margen < 0 ? "malo" : t.margen_pct < 15 ? "bajo" : "bueno";
        var barra = resumen.querySelector('[data-rp="margen-barra"]');
        [poner("margen", formatear(t.margen)), poner("margen-pct", formatear(t.margen_pct, "pct")), barra]
            .forEach(function (el) {
                if (!el) return;
                el.classList.remove("nivel-malo", "nivel-bajo", "nivel-bueno");
                el.classList.add("nivel-" + nivel);
            });
        if (barra) barra.style.width = Math.max(0, Math.min(100, t.margen_pct)) + "%";

        // Fórmulas propias del formulario.
        resumen.querySelectorAll("[data-rp-expr]").forEach(function (el) {
            el.textContent = formatear(
                evaluar(el.getAttribute("data-rp-expr"), variables),
                el.getAttribute("data-rp-formato") || "moneda"
            );
        });

        componer(resumen, porTipo, t);
    }

    var SIGLAS = { "peso argentino": "ARS", "dolar estadounidense": "USD" };

    function siglaMoneda(moneda) {
        var clave = String(moneda).normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase().trim();
        return SIGLAS[clave] || moneda;
    }

    function componer(resumen, porTipo, t) {
        var lista = resumen.querySelector('[data-rp="composicion"]');
        if (!lista) return;

        var conImportes = !resumen.classList.contains("sin-importes");
        var monedas = {};
        Object.keys(porTipo).forEach(function (k) { monedas[porTipo[k].moneda || ""] = 1; });
        // Con varias monedas la proporción se calcula por cantidad de ítems.
        var porImporte = conImportes && Object.keys(monedas).length <= 1;
        var base = porImporte ? t.total : t.items;

        var tipos = Object.keys(porTipo).sort(function (a, b) {
            return porTipo[b].importe - porTipo[a].importe || porTipo[b].items - porTipo[a].items;
        });

        lista.innerHTML = "";

        if (!tipos.length) {
            var vacio = document.createElement("li");
            vacio.className = "rp-vacio";
            vacio.textContent = "Agregá líneas a la planilla.";
            lista.appendChild(vacio);
            return;
        }

        tipos.forEach(function (tipo) {
            var g = porTipo[tipo];
            var parte = base > 0 ? ((porImporte ? g.importe : g.items) / base) * 100 : 0;

            var li = document.createElement("li");
            var cab = document.createElement("div");
            cab.className = "rp-tipo";
            var nombre = document.createElement("span");
            nombre.textContent = tipo + " (" + g.items + ")";
            var monto = document.createElement("strong");
            monto.textContent = conImportes
                ? formatear(g.importe) + (g.moneda && Object.keys(monedas).length > 1 ? " " + siglaMoneda(g.moneda) : "")
                : Math.round(parte) + "%";
            cab.appendChild(nombre);
            cab.appendChild(monto);

            var barra = document.createElement("div");
            barra.className = "rp-barra";
            var relleno = document.createElement("span");
            relleno.style.width = parte + "%";
            barra.appendChild(relleno);

            li.appendChild(cab);
            li.appendChild(barra);
            lista.appendChild(li);
        });
    }

    // -------------------------------------------------- eventos

    function iniciar() {
        document.querySelectorAll(".planilla-ventas[data-inline]").forEach(function (seccion) {
            var form = seccion.closest("form") || document.body;
            var resumen = seccion.querySelector("#resumen-planilla");
            var pendiente = null;

            var programar = function () {
                if (pendiente) return;
                pendiente = requestAnimationFrame(function () {
                    pendiente = null;
                    calcular(seccion);
                });
            };

            form.addEventListener("input", programar);
            form.addEventListener("change", programar);
            form.addEventListener("click", function () { setTimeout(programar, 0); });

            // Celdas y campos de solo lectura que actualiza autocompletar.js,
            // y filas agregadas o quitadas. Se ignoran los cambios del propio
            // resumen para no recalcular en bucle.
            new MutationObserver(function (cambios) {
                for (var i = 0; i < cambios.length; i++) {
                    var destino = cambios[i].target;
                    var nodo = destino.nodeType === 1 ? destino : destino.parentElement;
                    var propio = resumen && resumen.contains(destino) &&
                        !(nodo && nodo.closest("[data-campo]"));
                    if (!propio) {
                        programar();
                        return;
                    }
                }
            }).observe(form, { childList: true, subtree: true, characterData: true });

            calcular(seccion);
        });
    }

    if (document.readyState === "loading") {
        document.addEventListener("DOMContentLoaded", iniciar);
    } else {
        iniciar();
    }
})();
