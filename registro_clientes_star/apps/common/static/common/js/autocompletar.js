/*
 * Autocompletado dinámico de filas del admin.
 *
 * Un campo de selección con data-autocompletar-url pide, al
 * cambiar, los datos del elemento elegido y completa los campos
 * de su misma fila (o del formulario, si no está en un inline).
 * Después recalcula las fórmulas de data-autocompletar-calculos.
 * Las fórmulas también se recalculan al editar cualquier valor
 * de la fila (cantidad, precio, descuento...).
 *
 * Configuración: apps/common/autocompletar.py
 */
(function () {
    "use strict";

    var SELECTOR = "[data-autocompletar-url]";
    var cache = {};
    var escribiendo = false; // evita recalcular por cambios propios

    // ---------------------------------------------- utilidades

    function prefijoDe(select) {
        // "detalles-0-item_catalogo" -> "detalles-0-"; "servicio" -> ""
        var nombre = select.name || "";
        var i = nombre.lastIndexOf("-");
        return i === -1 ? "" : nombre.slice(0, i + 1);
    }

    function contenedorDe(select) {
        return (
            select.closest("tr.form-row, tr[id], .inline-related") ||
            select.closest("form") ||
            document
        );
    }

    function leerJSON(el, atributo, porDefecto) {
        try {
            return JSON.parse(el.getAttribute(atributo)) || porDefecto;
        } catch (e) {
            return porDefecto;
        }
    }

    function aNumero(texto) {
        if (texto === null || texto === undefined) return 0;
        var t = String(texto).trim().replace(/[^\d,.\-]/g, "");
        if (!t) return 0;
        // "1.234,56" -> 1234.56 ; "1234.56" -> 1234.56
        if (t.indexOf(",") !== -1) t = t.replace(/\./g, "").replace(",", ".");
        var n = parseFloat(t);
        return isNaN(n) ? 0 : n;
    }

    function formatear(n) {
        return n.toLocaleString("es-AR", {
            minimumFractionDigits: 2,
            maximumFractionDigits: 2,
        });
    }

    // Campo editable (input/select/textarea) de la fila.
    function campoEditable(select, campo) {
        var form = select.form || document;
        return form.querySelector('[name="' + prefijoDe(select) + campo + '"]');
    }

    // Celda de solo lectura de la fila (inlines y formulario).
    function campoLectura(select, campo) {
        var cont = contenedorDe(select);
        var celda = cont.querySelector(
            "td.field-" + campo + ", .field-" + campo + " .readonly, " +
            ".field-" + campo + " [class*='readonly']"
        );
        if (!celda) {
            // Elemento marcado con data-campo (p. ej. en un resumen),
            // para campos de solo lectura del formulario principal.
            if (prefijoDe(select)) return null;
            var form = select.form || document;
            return form.querySelector('[data-campo="' + campo + '"]');
        }
        return celda.querySelector(".readonly") || celda.querySelector("p") || celda;
    }

    function leer(select, campo) {
        var el = campoEditable(select, campo);
        if (el) return aNumero(el.value);
        var ro = campoLectura(select, campo);
        return ro ? aNumero(ro.textContent) : 0;
    }

    function escribir(select, campo, valor, esNumero, etiqueta) {
        var el = campoEditable(select, campo);

        if (el) {
            if (el.tagName === "SELECT") {
                el.value = valor;
                if (window.django && django.jQuery) {
                    django.jQuery(el).trigger("change.select2");
                }
            } else if (esNumero) {
                el.value = Number(valor).toFixed(2);
            } else {
                el.value = valor;
            }
            escribiendo = true;
            try {
                el.dispatchEvent(new Event("input", { bubbles: true }));
            } finally {
                escribiendo = false;
            }
            el.classList.add("autocompletado");
            setTimeout(function () {
                el.classList.remove("autocompletado");
            }, 900);
            return;
        }

        var ro = campoLectura(select, campo);
        if (ro) {
            ro.textContent = esNumero ? formatear(Number(valor)) : (etiqueta || valor);
        }
    }

    // ---------------------------------------------- cálculos

    function evaluar(expresion, valores) {
        // Sólo nombres de campo, números y + - * / ( )
        var codigo = expresion.replace(/[a-z_][a-z0-9_]*/gi, function (n) {
            return "(" + (valores(n) || 0) + ")";
        });
        if (!/^[\d\s.+\-*/()]*$/.test(codigo)) return 0;
        try {
            return Function('"use strict"; return (' + codigo + ");")();
        } catch (e) {
            return 0;
        }
    }

    function recalcular(select) {
        var calculos = leerJSON(select, "data-autocompletar-calculos", {});
        var calculados = {};

        Object.keys(calculos).forEach(function (destino) {
            var resultado = evaluar(calculos[destino], function (n) {
                return n in calculados ? calculados[n] : leer(select, n);
            });
            resultado = Math.round(resultado * 100) / 100;
            calculados[destino] = resultado;
            escribir(select, destino, resultado, true);
        });
    }

    // ---------------------------------------------- autocompletar

    function completar(select) {
        var pk = select.value;
        if (!pk) return;

        var url = select.getAttribute("data-autocompletar-url")
            .replace(/\/0\/$/, "/" + pk + "/");
        var campos = leerJSON(select, "data-autocompletar-campos", {});
        var siVacio = leerJSON(select, "data-autocompletar-si-vacio", []);

        var pedido = cache[url] || (cache[url] = fetch(url, {
            credentials: "same-origin",
            headers: { "X-Requested-With": "XMLHttpRequest" },
        }).then(function (r) {
            if (!r.ok) throw new Error(r.status);
            return r.json();
        }));

        pedido.then(function (datos) {
            Object.keys(campos).forEach(function (destino) {
                var valor = datos[campos[destino]];
                if (valor === undefined) return;
                var esNumero = /^-?\d+(\.\d+)?$/.test(String(valor)) &&
                    (campoEditable(select, destino) || {}).tagName !== "SELECT";
                var etiquetas = datos._etiquetas || {};
                escribir(select, destino, valor, esNumero, etiquetas[campos[destino]]);
            });

            siVacio.forEach(function (destino) {
                var el = campoEditable(select, destino);
                var anterior = select.dataset.autocompletadoNombre;
                if (el && (!el.value.trim() || el.value === anterior)) {
                    el.value = datos.nombre || "";
                }
            });
            select.dataset.autocompletadoNombre = datos.nombre || "";

            recalcular(select);
        }).catch(function () {
            delete cache[url];
        });
    }

    // Selects de la misma fila que el campo editado.
    function selectsDeFila(el) {
        var prefijo = (el.name || "").slice(0, (el.name || "").lastIndexOf("-") + 1);
        var form = el.form || document;
        return Array.prototype.filter.call(
            form.querySelectorAll(SELECTOR),
            function (s) { return prefijoDe(s) === prefijo; }
        );
    }

    // ---------------------------------------------- eventos

    function alCambiarSelect(e) {
        var select = e.target.closest ? e.target.closest(SELECTOR) : null;
        if (select) completar(select);
    }

    function alEditarValor(e) {
        var el = e.target;
        if (!el.name || el.matches(SELECTOR)) return;
        selectsDeFila(el).forEach(recalcular);
    }

    document.addEventListener("change", alCambiarSelect);
    document.addEventListener("input", function (e) {
        if (!escribiendo) alEditarValor(e);
    });
    document.addEventListener("change", function (e) {
        if (!escribiendo && e.target.tagName !== "SELECT") alEditarValor(e);
    });

    // Select2 (autocomplete_fields) dispara "change" de jQuery,
    // que no llega a addEventListener.
    function engancharJQuery() {
        if (window.django && django.jQuery) {
            django.jQuery(document).on("select2:select select2:clear", SELECTOR, function () {
                completar(this);
            });
        }
    }

    if (document.readyState === "loading") {
        document.addEventListener("DOMContentLoaded", engancharJQuery);
    } else {
        engancharJQuery();
    }
})();
