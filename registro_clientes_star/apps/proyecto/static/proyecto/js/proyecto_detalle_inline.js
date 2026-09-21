(() => {
    "use strict";


    // ======================================================
    // CONFIGURACIÓN
    // ======================================================

    const DECIMALES_MONETARIOS = 2;

    const METADATA_URL = (
        window.PROYECTO_DETALLE_METADATA_URL
        || ""
    );


    // ======================================================
    // UTILIDADES NUMÉRICAS
    // ======================================================

    function obtenerValorElemento(elemento) {

        if (!elemento) {
            return "";
        }

        if (
            "value" in elemento
            && elemento.matches(
                "input, select, textarea"
            )
        ) {
            return String(
                elemento.value || ""
            ).trim();
        }

        return String(
            elemento.textContent || ""
        ).trim();
    }


    function obtenerNumero(elemento) {

        if (!elemento) {
            return 0;
        }

        let valor = obtenerValorElemento(
            elemento
        );

        if (!valor) {
            return 0;
        }


        /*
         * Eliminamos:
         *
         * $
         * %
         * espacios
         */

        valor = valor
            .replace(/\$/g, "")
            .replace(/%/g, "")
            .replace(/\s/g, "");


        /*
         * Formato argentino:
         *
         * 125.000,50
         */

        if (
            valor.includes(".")
            && valor.includes(",")
        ) {

            valor = valor
                .replace(/\./g, "")
                .replace(",", ".");

        } else if (
            valor.includes(",")
        ) {

            /*
             * 125000,50
             */

            valor = valor.replace(
                ",",
                "."
            );
        }


        const numero = Number(
            valor
        );

        if (!Number.isFinite(numero)) {
            return 0;
        }

        return numero;
    }


    function redondearImporte(valor) {

        const factor = (
            10 ** DECIMALES_MONETARIOS
        );

        return (
            Math.round(
                (
                    valor
                    + Number.EPSILON
                )
                * factor
            )
            / factor
        );
    }


    function formatearImporte(valor) {

        const numero = (
            Number.isFinite(valor)
                ? valor
                : 0
        );

        return new Intl.NumberFormat(
            "es-AR",
            {
                minimumFractionDigits:
                    DECIMALES_MONETARIOS,

                maximumFractionDigits:
                    DECIMALES_MONETARIOS,
            }
        ).format(
            numero
        );
    }


    function normalizarNumeroParaInput(
        valor,
    ) {

        const numero = Number(
            String(
                valor ?? "0"
            ).replace(",", ".")
        );

        if (!Number.isFinite(numero)) {
            return "0.00";
        }

        return numero.toFixed(
            DECIMALES_MONETARIOS
        );
    }


    // ======================================================
    // CAMPOS DE UNA FILA
    // ======================================================

    function obtenerCamposFila(
        fila,
    ) {

        if (!fila) {
            return null;
        }


        return {

            fila: fila,


            // ==================================================
            // ORIGEN
            // ==================================================

            dispositivo: (
                fila.querySelector(
                    'select[name$="-dispositivo"]'
                )
            ),

            itemCatalogo: (
                fila.querySelector(
                    'select[name$="-item_catalogo"]'
                )
            ),


            // ==================================================
            // DATOS
            // ==================================================

            descripcion: (
                fila.querySelector(
                    '[name$="-descripcion"]'
                )
            ),

            cantidad: (
                fila.querySelector(
                    'input[name$="-cantidad"],'
                    + ' .field-cantidad .readonly'
                )
            ),

            costoUnitario: (
                fila.querySelector(
                    'input[name$="-costo_unitario"],'
                    + ' .field-costo_unitario .readonly'
                )
            ),

            precioUnitario: (
                fila.querySelector(
                    'input[name$="-precio_unitario"],'
                    + ' .field-precio_unitario .readonly'
                )
            ),

            descuentoImporte: (
                fila.querySelector(
                    'input[name$="-descuento_importe"],'
                    + ' .field-descuento_importe .readonly'
                )
            ),

            impuestosImporte: (
                fila.querySelector(
                    'input[name$="-impuestos_importe"],'
                    + ' .field-impuestos_importe .readonly'
                )
            ),


            // ==================================================
            // READONLY
            // ==================================================

            tipoReadonly: (
                fila.querySelector(
                    ".field-tipo .readonly,"
                    + ".field-tipo p"
                )
            ),

            unidadReadonly: (
                fila.querySelector(
                    ".field-unidad .readonly,"
                    + ".field-unidad p"
                )
            ),

            subtotalCelda: (
                fila.querySelector(
                    ".field-subtotal"
                )
            ),

            totalCelda: (
                fila.querySelector(
                    ".field-total"
                )
            ),


            // ==================================================
            // MARKUP
            // ==================================================

            markupReal: (
                fila.querySelector(
                    ".markup-real-valor"
                )
            ),

            aplicarMarkup: (
                fila.querySelector(
                    ".aplicar-markup-fila"
                )
            ),


            // ==================================================
            // DELETE
            // ==================================================

            eliminar: (
                fila.querySelector(
                    'input[name$="-DELETE"]'
                )
            ),


            // ==================================================
            // ESTADO INTERNO
            // ==================================================

            origenActual: null,

            metadataRequestId: 0,
        };
    }


    // ======================================================
    // READONLY
    // ======================================================

    function actualizarReadonly(
        celda,
        valor,
    ) {

        if (!celda) {
            return;
        }

        const elemento = (
            celda.querySelector(
                ".readonly, p"
            )
        );

        if (elemento) {

            elemento.textContent = valor;

            return;
        }

        celda.textContent = valor;
    }


    // ======================================================
    // ACTUALIZACIÓN AUTOMÁTICA DE INPUT
    // ======================================================

    function asignarValorAutomatico(
        campo,
        valor,
    ) {

        if (!campo) {
            return;
        }

        if (
            !campo.matches(
                "input, textarea"
            )
        ) {
            return;
        }

        campo.dataset.actualizacionAutomatica = (
            "1"
        );

        campo.value = valor;

        delete (
            campo.dataset
                .actualizacionAutomatica
        );
    }


    // ======================================================
    // CAMBIOS MANUALES
    // ======================================================

    function registrarCampoManual(
        campo,
    ) {

        if (!campo) {
            return;
        }

        if (
            !campo.matches(
                "input, textarea"
            )
        ) {
            return;
        }

        campo.addEventListener(
            "input",
            () => {

                if (
                    campo.dataset
                        .actualizacionAutomatica
                    === "1"
                ) {
                    return;
                }

                campo.dataset.usuarioEdito = (
                    "1"
                );
            }
        );
    }


    function registrarCambiosManuales(
        campos,
    ) {

        if (!campos) {
            return;
        }

        registrarCampoManual(
            campos.descripcion
        );

        registrarCampoManual(
            campos.precioUnitario
        );
    }


    // ======================================================
    // VARIABLES COMERCIALES
    // ======================================================

    function obtenerCampoVariableComercial(
        nombre,
    ) {

        return (
            document.querySelector(
                `input[name="variables-${nombre}"]`
            )
            ||
            document.getElementById(
                `id_variables-${nombre}`
            )
            ||
            document.querySelector(
                `input[name$="-${nombre}"]`
            )
        );
    }


    function obtenerMarkupProyecto() {

        const campo = (
            obtenerCampoVariableComercial(
                "markup_porcentaje"
            )
        );

        if (!campo) {

            console.error(
                "No se encontró el campo "
                + "markup_porcentaje del proyecto."
            );

            return 0;
        }

        return obtenerNumero(
            campo
        );
    }


    function obtenerMarkupMinimoProyecto() {

        const campo = (
            obtenerCampoVariableComercial(
                "markup_minimo_porcentaje"
            )
        );

        if (!campo) {
            return 0;
        }

        return obtenerNumero(
            campo
        );
    }


    // ======================================================
    // MARKUP REAL
    // ======================================================

    function calcularMarkupReal(
        costo,
        venta,
    ) {

        if (
            !Number.isFinite(costo)
            || costo <= 0
        ) {
            return null;
        }

        return (
            (
                venta
                - costo
            )
            / costo
        ) * 100;
    }


    function actualizarMarkupReal(
        campos,
    ) {

        if (
            !campos
            || !campos.markupReal
        ) {
            return;
        }


        const costo = (
            obtenerNumero(
                campos.costoUnitario
            )
        );

        const venta = (
            obtenerNumero(
                campos.precioUnitario
            )
        );


        const markupReal = (
            calcularMarkupReal(
                costo,
                venta,
            )
        );


        campos.markupReal.classList.remove(
            "markup-bajo-minimo",
            "markup-objetivo-alcanzado",
        );


        if (markupReal === null) {

            campos.markupReal.textContent = (
                "—"
            );

            return;
        }


        campos.markupReal.textContent = (
            `${formatearImporte(
                markupReal
            )} %`
        );


        const markupMinimo = (
            obtenerMarkupMinimoProyecto()
        );

        const markupObjetivo = (
            obtenerMarkupProyecto()
        );


        if (
            markupReal
            < markupMinimo
        ) {

            campos.markupReal.classList.add(
                "markup-bajo-minimo"
            );

        } else if (
            markupReal
            >= markupObjetivo
        ) {

            campos.markupReal.classList.add(
                "markup-objetivo-alcanzado"
            );
        }
    }


    function actualizarMarkupTodasLasFilas() {

        document
            .querySelectorAll(
                ".detalle-tabla tbody tr.form-row,"
                + ".inline-group tr.form-row"
            )
            .forEach(
                (fila) => {

                    if (
                        fila.style.display
                        === "none"
                    ) {
                        return;
                    }

                    const campos = (
                        obtenerCamposFila(
                            fila
                        )
                    );

                    actualizarMarkupReal(
                        campos
                    );
                }
            );
    }


    // ======================================================
    // APLICAR MK A UNA FILA
    // ======================================================

    function aplicarMarkupFila(
        campos,
        mostrarAlerta=true,
    ) {

        if (!campos) {
            return false;
        }


        if (
            !campos.costoUnitario
            || !campos.precioUnitario
        ) {

            console.error(
                "No se encontraron los campos "
                + "de costo/precio de venta."
            );

            return false;
        }


        if (
            !campos.precioUnitario.matches(
                "input"
            )
        ) {

            return false;
        }


        const costo = (
            obtenerNumero(
                campos.costoUnitario
            )
        );

        const markup = (
            obtenerMarkupProyecto()
        );


        // ==================================================
        // COSTO
        // ==================================================

        if (
            !Number.isFinite(costo)
            || costo <= 0
        ) {

            if (mostrarAlerta) {

                window.alert(
                    "Debe ingresar un costo "
                    + "unitario mayor a 0."
                );

                if (
                    campos.costoUnitario
                    && campos.costoUnitario.matches(
                        "input"
                    )
                ) {
                    campos.costoUnitario.focus();
                }
            }

            return false;
        }


        // ==================================================
        // MARKUP
        // ==================================================

        if (
            !Number.isFinite(markup)
            || markup < 0
        ) {

            if (mostrarAlerta) {

                window.alert(
                    "El MK del proyecto "
                    + "no es válido."
                );
            }

            return false;
        }


        // ==================================================
        // FÓRMULA
        // ==================================================
        //
        // Precio venta =
        // Costo × (1 + MK / 100)
        //
        // Ejemplo:
        //
        // costo = 100
        // MK    = 46
        //
        // venta = 146
        //
        // ==================================================

        const multiplicador = (
            1
            + (
                markup
                / 100
            )
        );


        const precioVenta = (
            redondearImporte(
                costo
                * multiplicador
            )
        );


        // ==================================================
        // PRECIO DE VENTA
        // ==================================================

        campos.precioUnitario.value = (
            precioVenta.toFixed(
                DECIMALES_MONETARIOS
            )
        );


        /*
         * La aplicación de MK es una acción
         * explícita del usuario.
         *
         * Evitamos que una posterior selección
         * del origen vuelva a reemplazar el precio.
         */

        campos.precioUnitario.dataset.usuarioEdito = (
            "1"
        );


        // ==================================================
        // ACTUALIZAR UI
        // ==================================================

        actualizarMarkupReal(
            campos
        );

        recalcularImportes(
            campos
        );

        recalcularResumenEconomico();

        return true;
    }


    // ======================================================
    // EVENTO APLICAR MK POR FILA
    // ======================================================

    function registrarMarkupFila(
        campos,
    ) {

        if (
            !campos
            || !campos.aplicarMarkup
        ) {
            return;
        }


        if (
            campos.aplicarMarkup.dataset
                .markupInicializado
            === "1"
        ) {
            return;
        }


        campos.aplicarMarkup.dataset
            .markupInicializado = "1";


        campos.aplicarMarkup.addEventListener(
            "click",
            (event) => {

                event.preventDefault();

                event.stopPropagation();

                aplicarMarkupFila(
                    campos,
                    true,
                );
            }
        );
    }


    // ======================================================
    // REAPLICAR MK A TODOS
    // ======================================================

    function inicializarAplicarMarkupTodos() {

        const boton = (
            document.getElementById(
                "aplicar-markup-todos"
            )
        );

        if (!boton) {
            return;
        }


        if (
            boton.dataset
                .markupInicializado
            === "1"
        ) {
            return;
        }


        boton.dataset.markupInicializado = (
            "1"
        );


        boton.addEventListener(
            "click",
            (event) => {

                event.preventDefault();


                const markup = (
                    obtenerMarkupProyecto()
                );


                const confirmar = (
                    window.confirm(
                        "Se recalculará el precio de "
                        + "venta de todos los detalles "
                        + "que tengan un costo unitario "
                        + "mayor a cero utilizando un "
                        + "MK del "
                        + `${formatearImporte(
                            markup
                        )} %.`
                        + "\n\n"
                        + "¿Desea continuar?"
                    )
                );


                if (!confirmar) {
                    return;
                }


                let aplicados = 0;


                document
                    .querySelectorAll(
                        ".detalle-tabla "
                        + "tbody tr.form-row"
                    )
                    .forEach(
                        (fila) => {

                            if (
                                fila.style.display
                                === "none"
                            ) {
                                return;
                            }


                            const campos = (
                                obtenerCamposFila(
                                    fila
                                )
                            );


                            if (!campos) {
                                return;
                            }


                            if (
                                campos.eliminar
                                && campos.eliminar.checked
                            ) {
                                return;
                            }


                            const costo = (
                                obtenerNumero(
                                    campos.costoUnitario
                                )
                            );


                            if (
                                !Number.isFinite(
                                    costo
                                )
                                || costo <= 0
                            ) {
                                return;
                            }


                            const aplicado = (
                                aplicarMarkupFila(
                                    campos,
                                    false,
                                )
                            );


                            if (aplicado) {
                                aplicados += 1;
                            }
                        }
                    );


                recalcularResumenEconomico();


                if (aplicados === 0) {

                    window.alert(
                        "No se encontraron detalles "
                        + "con costo unitario mayor a 0."
                    );
                }
            }
        );
    }


    // ======================================================
    // CAMBIO DE MK DEL PROYECTO
    // ======================================================

    function inicializarVariablesComerciales() {

        const markup = (
            obtenerCampoVariableComercial(
                "markup_porcentaje"
            )
        );

        const markupMinimo = (
            obtenerCampoVariableComercial(
                "markup_minimo_porcentaje"
            )
        );


        [
            markup,
            markupMinimo,
        ].forEach(
            (campo) => {

                if (!campo) {
                    return;
                }


                if (
                    campo.dataset
                        .markupVariableInicializada
                    === "1"
                ) {
                    return;
                }


                campo.dataset
                    .markupVariableInicializada = "1";


                /*
                 * Cambiar el MK NO cambia precios.
                 *
                 * Solo actualiza la comparación visual
                 * del MK real.
                 */

                campo.addEventListener(
                    "input",
                    actualizarMarkupTodasLasFilas
                );

                campo.addEventListener(
                    "change",
                    actualizarMarkupTodasLasFilas
                );
            }
        );
    }


    // ======================================================
    // CÁLCULOS DE FILA
    // ======================================================

    function recalcularImportes(
        campos,
    ) {

        if (!campos) {
            return;
        }


        const cantidad = (
            obtenerNumero(
                campos.cantidad
            )
        );

        const precioUnitario = (
            obtenerNumero(
                campos.precioUnitario
            )
        );

        const descuento = (
            obtenerNumero(
                campos.descuentoImporte
            )
        );

        const impuestos = (
            obtenerNumero(
                campos.impuestosImporte
            )
        );


        // ==================================================
        // SUBTOTAL
        // ==================================================

        const subtotal = (
            redondearImporte(
                cantidad
                * precioUnitario
            )
        );


        // ==================================================
        // TOTAL
        // ==================================================

        const total = (
            redondearImporte(
                subtotal
                - descuento
                + impuestos
            )
        );


        // ==================================================
        // UI
        // ==================================================

        actualizarReadonly(
            campos.subtotalCelda,
            formatearImporte(
                subtotal
            )
        );

        actualizarReadonly(
            campos.totalCelda,
            formatearImporte(
                total
            )
        );


        recalcularResumenEconomico();
    }


    // ======================================================
    // EVENTOS DE CÁLCULO
    // ======================================================

    function registrarCalculosFila(
        campos,
    ) {

        if (!campos) {
            return;
        }


        const camposCalculo = [
            campos.cantidad,
            campos.costoUnitario,
            campos.precioUnitario,
            campos.descuentoImporte,
            campos.impuestosImporte,
        ];


        camposCalculo.forEach(
            (campo) => {

                if (!campo) {
                    return;
                }


                if (
                    !campo.matches(
                        "input, select, textarea"
                    )
                ) {
                    return;
                }


                if (
                    campo.dataset
                        .calculoInicializado
                    === "1"
                ) {
                    return;
                }


                campo.dataset.calculoInicializado = (
                    "1"
                );


                const actualizar = () => {

                    actualizarMarkupReal(
                        campos
                    );

                    recalcularImportes(
                        campos
                    );
                };


                campo.addEventListener(
                    "input",
                    actualizar
                );

                campo.addEventListener(
                    "change",
                    actualizar
                );
            }
        );
    }


    // ======================================================
    // RESUMEN ECONÓMICO
    // ======================================================

    function recalcularResumenEconomico() {

        const subtotalElemento = (
            document.getElementById(
                "resumen-proyecto-subtotal"
            )
        );

        const descuentosElemento = (
            document.getElementById(
                "resumen-proyecto-descuentos"
            )
        );

        const impuestosElemento = (
            document.getElementById(
                "resumen-proyecto-impuestos"
            )
        );

        const totalElemento = (
            document.getElementById(
                "resumen-proyecto-total"
            )
        );


        if (
            !subtotalElemento
            || !descuentosElemento
            || !impuestosElemento
            || !totalElemento
        ) {
            return;
        }


        /*
         * En modo solo lectura dejamos los valores
         * calculados por el backend.
         */

        const existeFilaEditable = (
            document.querySelector(
                ".detalle-tabla "
                + 'input[name$="-cantidad"]'
            )
        );

        if (!existeFilaEditable) {
            return;
        }


        let subtotalProyecto = 0;
        let descuentosProyecto = 0;
        let impuestosProyecto = 0;


        const filas = (
            document.querySelectorAll(
                ".detalle-tabla "
                + "tbody tr.form-row"
            )
        );


        filas.forEach(
            (fila) => {

                if (
                    fila.style.display
                    === "none"
                ) {
                    return;
                }


                const campos = (
                    obtenerCamposFila(
                        fila
                    )
                );


                if (!campos) {
                    return;
                }


                // ==========================================
                // ELIMINADOS
                // ==========================================

                if (
                    campos.eliminar
                    && campos.eliminar.checked
                ) {
                    return;
                }


                // ==========================================
                // SOLO FILAS CON ORIGEN
                // ==========================================

                const tieneDispositivo = Boolean(
                    campos.dispositivo
                    && campos.dispositivo.value
                );

                const tieneItem = Boolean(
                    campos.itemCatalogo
                    && campos.itemCatalogo.value
                );


                if (
                    !tieneDispositivo
                    && !tieneItem
                ) {
                    return;
                }


                // ==========================================
                // IMPORTES
                // ==========================================

                const cantidad = (
                    obtenerNumero(
                        campos.cantidad
                    )
                );

                const precio = (
                    obtenerNumero(
                        campos.precioUnitario
                    )
                );

                const descuento = (
                    obtenerNumero(
                        campos.descuentoImporte
                    )
                );

                const impuestos = (
                    obtenerNumero(
                        campos.impuestosImporte
                    )
                );


                const subtotalFila = (
                    redondearImporte(
                        cantidad
                        * precio
                    )
                );


                subtotalProyecto += (
                    subtotalFila
                );

                descuentosProyecto += (
                    descuento
                );

                impuestosProyecto += (
                    impuestos
                );
            }
        );


        // ==================================================
        // REDONDEO
        // ==================================================

        subtotalProyecto = (
            redondearImporte(
                subtotalProyecto
            )
        );

        descuentosProyecto = (
            redondearImporte(
                descuentosProyecto
            )
        );

        impuestosProyecto = (
            redondearImporte(
                impuestosProyecto
            )
        );


        const totalProyecto = (
            redondearImporte(
                subtotalProyecto
                - descuentosProyecto
                + impuestosProyecto
            )
        );


        // ==================================================
        // UI
        // ==================================================

        subtotalElemento.textContent = (
            formatearImporte(
                subtotalProyecto
            )
        );

        descuentosElemento.textContent = (
            formatearImporte(
                descuentosProyecto
            )
        );

        impuestosElemento.textContent = (
            formatearImporte(
                impuestosProyecto
            )
        );

        totalElemento.textContent = (
            formatearImporte(
                totalProyecto
            )
        );
    }


    // ======================================================
    // ELIMINAR FILA EXISTENTE
    // ======================================================

    function registrarEliminacionFila(
        fila,
        campos,
    ) {

        if (
            !fila
            || !campos
            || !campos.eliminar
        ) {
            return;
        }


        const eliminar = (
            campos.eliminar
        );


        if (
            eliminar.dataset
                .eliminacionInicializada
            === "1"
        ) {
            return;
        }


        eliminar.dataset.eliminacionInicializada = (
            "1"
        );


        const actualizarEstado = () => {

            if (eliminar.checked) {

                fila.style.opacity = (
                    "0.45"
                );

            } else {

                fila.style.opacity = "";
            }


            recalcularResumenEconomico();
        };


        eliminar.addEventListener(
            "change",
            actualizarEstado
        );


        actualizarEstado();
    }


    // ======================================================
    // SELECT2 / AUTOCOMPLETE
    // ======================================================

    function obtenerDjangoJQuery() {

        if (
            window.django
            && window.django.jQuery
        ) {
            return window.django.jQuery;
        }

        return null;
    }


    function inicializarAutocompleteFila(
        fila,
    ) {

        const $ = obtenerDjangoJQuery();

        if (
            !$
            || !fila
        ) {
            return;
        }


        $(fila)
            .find(
                ".admin-autocomplete"
            )
            .each(
                function () {

                    const $campo = $(
                        this
                    );


                    if (
                        $campo.hasClass(
                            "select2-hidden-accessible"
                        )
                    ) {
                        return;
                    }


                    if (
                        typeof (
                            $campo
                                .djangoAdminSelect2
                        )
                        === "function"
                    ) {

                        $campo
                            .djangoAdminSelect2();
                    }
                }
            );
    }


    // ======================================================
    // VISIBILIDAD DE LOS ORÍGENES
    // ======================================================

    function establecerVisibilidadCampo(
        campo,
        visible,
    ) {

        if (!campo) {
            return;
        }


        const wrapper = (
            campo.closest(
                ".related-widget-wrapper"
            )
        );


        if (wrapper) {

            wrapper.style.display = (
                visible
                    ? ""
                    : "none"
            );

            return;
        }


        /*
         * Fallback cuando Django no genera
         * related-widget-wrapper.
         */

        campo.style.display = (
            visible
                ? ""
                : "none"
        );


        const $ = obtenerDjangoJQuery();

        if ($) {

            const $select2 = (
                $(campo).next(
                    ".select2-container"
                )
            );

            if ($select2.length) {

                if (visible) {
                    $select2.show();
                } else {
                    $select2.hide();
                }
            }
        }
    }


    // ======================================================
    // LIMPIAR SELECT
    // ======================================================

    function limpiarSelect(
        campo,
    ) {

        if (!campo) {
            return;
        }


        campo.value = "";


        const $ = obtenerDjangoJQuery();

        if ($) {

            try {

                $(campo)
                    .val(null)
                    .trigger(
                        "change.select2"
                    );

            } catch (error) {

                console.debug(
                    "No fue necesario actualizar "
                    + "Select2.",
                    error,
                );
            }
        }
    }


    // ======================================================
    // LIMPIAR CAMPOS DERIVADOS
    // ======================================================

    function limpiarCamposDerivados(
        campos,
    ) {

        if (!campos) {
            return;
        }


        // ==================================================
        // DESCRIPCIÓN
        // ==================================================

        if (
            campos.descripcion
            && campos.descripcion.dataset
                .usuarioEdito !== "1"
        ) {

            asignarValorAutomatico(
                campos.descripcion,
                ""
            );
        }


        // ==================================================
        // PRECIO
        // ==================================================

        if (
            campos.precioUnitario
            && campos.precioUnitario.matches(
                "input"
            )
            && campos.precioUnitario.dataset
                .usuarioEdito !== "1"
        ) {

            asignarValorAutomatico(
                campos.precioUnitario,
                "0.00"
            );
        }


        // ==================================================
        // TIPO / UNIDAD
        // ==================================================

        if (campos.tipoReadonly) {

            campos.tipoReadonly.textContent = (
                "—"
            );
        }


        if (campos.unidadReadonly) {

            campos.unidadReadonly.textContent = (
                "—"
            );
        }


        actualizarMarkupReal(
            campos
        );

        recalcularImportes(
            campos
        );
    }


    // ======================================================
    // METADATA
    // ======================================================

    function aplicarMetadata(
        campos,
        data,
    ) {

        if (
            !campos
            || !data
        ) {
            return;
        }


        // ==================================================
        // DESCRIPCIÓN
        // ==================================================

        if (
            campos.descripcion
            && campos.descripcion.dataset
                .usuarioEdito !== "1"
        ) {

            asignarValorAutomatico(
                campos.descripcion,
                data.descripcion || ""
            );
        }


        // ==================================================
        // PRECIO DE VENTA
        // ==================================================

        if (
            campos.precioUnitario
            && campos.precioUnitario.matches(
                "input"
            )
            && campos.precioUnitario.dataset
                .usuarioEdito !== "1"
        ) {

            asignarValorAutomatico(
                campos.precioUnitario,
                normalizarNumeroParaInput(
                    data.precio
                    ?? data.precio_unitario
                    ?? 0
                )
            );
        }


        // ==================================================
        // TIPO
        // ==================================================

        if (campos.tipoReadonly) {

            campos.tipoReadonly.textContent = (
                data.tipo_label
                || data.tipo_display
                || data.tipo
                || "—"
            );
        }


        // ==================================================
        // UNIDAD
        // ==================================================

        if (campos.unidadReadonly) {

            campos.unidadReadonly.textContent = (
                data.unidad_label
                || data.unidad_display
                || data.unidad
                || "—"
            );
        }


        actualizarMarkupReal(
            campos
        );

        recalcularImportes(
            campos
        );
    }


    async function cargarMetadataOrigen(
        campos,
        origen,
        id,
    ) {

        if (
            !METADATA_URL
            || !campos
            || !origen
            || !id
        ) {
            return;
        }


        campos.metadataRequestId += 1;

        const requestId = (
            campos.metadataRequestId
        );


        const parametros = (
            new URLSearchParams(
                {
                    origen: origen,
                    id: id,
                }
            )
        );


        const separador = (
            METADATA_URL.includes("?")
                ? "&"
                : "?"
        );


        const url = (
            `${METADATA_URL}`
            + `${separador}`
            + parametros.toString()
        );


        try {

            const response = (
                await fetch(
                    url,
                    {
                        method: "GET",

                        headers: {
                            "X-Requested-With":
                                "XMLHttpRequest",
                        },

                        credentials:
                            "same-origin",
                    }
                )
            );


            if (!response.ok) {

                console.error(
                    "No se pudo obtener metadata "
                    + `del detalle. HTTP ${response.status}`
                );

                return;
            }


            const data = (
                await response.json()
            );


            /*
             * Si el usuario seleccionó otro elemento
             * mientras esperaba la respuesta,
             * descartamos la respuesta anterior.
             */

            if (
                requestId
                !== campos.metadataRequestId
            ) {
                return;
            }


            aplicarMetadata(
                campos,
                data
            );

        } catch (error) {

            console.error(
                "Error obteniendo metadata "
                + "del origen del detalle:",
                error,
            );
        }
    }


    // ======================================================
    // SELECTOR VISUAL DE ORIGEN
    // ======================================================

    function obtenerIndiceFormulario(
        campos,
    ) {

        const campo = (
            campos.dispositivo
            || campos.itemCatalogo
            || campos.descripcion
        );

        if (
            !campo
            || !campo.name
        ) {
            return (
                Math.random()
                    .toString(36)
                    .slice(2)
            );
        }


        const coincidencia = (
            campo.name.match(
                /-(\d+)-/
            )
        );


        if (!coincidencia) {

            return (
                Math.random()
                    .toString(36)
                    .slice(2)
            );
        }


        return coincidencia[1];
    }


    function crearSelectorOrigen(
        fila,
        campos,
    ) {

        if (
            !fila
            || !campos
            || !campos.dispositivo
            || !campos.itemCatalogo
        ) {
            return null;
        }


        const celda = (
            fila.querySelector(
                ".field-dispositivo"
            )
        );

        if (!celda) {
            return null;
        }


        const existente = (
            celda.querySelector(
                ".proyecto-detalle-origen-selector"
            )
        );


        if (existente) {

            return {
                contenedor:
                    existente,

                dispositivo:
                    existente.querySelector(
                        'input[value="dispositivo"]'
                    ),

                itemCatalogo:
                    existente.querySelector(
                        'input[value="item_catalogo"]'
                    ),
            };
        }


        const indice = (
            obtenerIndiceFormulario(
                campos
            )
        );


        const nombreRadio = (
            `proyecto-detalle-origen-${indice}`
        );


        const contenedor = (
            document.createElement(
                "div"
            )
        );

        contenedor.className = (
            "proyecto-detalle-origen-selector"
        );


        contenedor.style.display = (
            "flex"
        );

        contenedor.style.gap = (
            "12px"
        );

        contenedor.style.flexWrap = (
            "wrap"
        );


        // ==================================================
        // DISPOSITIVO
        // ==================================================

        const labelDispositivo = (
            document.createElement(
                "label"
            )
        );


        const radioDispositivo = (
            document.createElement(
                "input"
            )
        );


        radioDispositivo.type = (
            "radio"
        );

        radioDispositivo.name = (
            nombreRadio
        );

        radioDispositivo.value = (
            "dispositivo"
        );


        labelDispositivo.appendChild(
            radioDispositivo
        );

        labelDispositivo.appendChild(
            document.createTextNode(
                " Dispositivo"
            )
        );


        // ==================================================
        // ITEM
        // ==================================================

        const labelItem = (
            document.createElement(
                "label"
            )
        );


        const radioItem = (
            document.createElement(
                "input"
            )
        );


        radioItem.type = (
            "radio"
        );

        radioItem.name = (
            nombreRadio
        );

        radioItem.value = (
            "item_catalogo"
        );


        labelItem.appendChild(
            radioItem
        );

        labelItem.appendChild(
            document.createTextNode(
                " Ítem de catálogo"
            )
        );


        // ==================================================
        // INSERTAR
        // ==================================================

        contenedor.appendChild(
            labelDispositivo
        );

        contenedor.appendChild(
            labelItem
        );


        celda.insertBefore(
            contenedor,
            celda.firstChild
        );


        return {
            contenedor:
                contenedor,

            dispositivo:
                radioDispositivo,

            itemCatalogo:
                radioItem,
        };
    }


    // ======================================================
    // ACTIVAR ORIGEN
    // ======================================================

    function activarOrigen(
        campos,
        selector,
        origen,
        limpiarContrario=false,
    ) {

        if (
            !campos
            || !selector
        ) {
            return;
        }


        campos.origenActual = origen;


        const esDispositivo = (
            origen
            === "dispositivo"
        );


        selector.dispositivo.checked = (
            esDispositivo
        );

        selector.itemCatalogo.checked = (
            !esDispositivo
        );


        establecerVisibilidadCampo(
            campos.dispositivo,
            esDispositivo
        );

        establecerVisibilidadCampo(
            campos.itemCatalogo,
            !esDispositivo
        );


        if (!limpiarContrario) {
            return;
        }


        if (esDispositivo) {

            limpiarSelect(
                campos.itemCatalogo
            );

        } else {

            limpiarSelect(
                campos.dispositivo
            );
        }


        limpiarCamposDerivados(
            campos
        );
    }


    // ======================================================
    // REGISTRAR ORIGEN
    // ======================================================

    function registrarOrigenFila(
        fila,
        campos,
    ) {

        if (
            !campos
            || !campos.dispositivo
            || !campos.itemCatalogo
        ) {
            return;
        }


        const selector = (
            crearSelectorOrigen(
                fila,
                campos
            )
        );


        if (!selector) {
            return;
        }


        // ==================================================
        // ORIGEN INICIAL
        // ==================================================

        let origenInicial = (
            "dispositivo"
        );


        if (
            campos.itemCatalogo.value
            && !campos.dispositivo.value
        ) {

            origenInicial = (
                "item_catalogo"
            );
        }


        activarOrigen(
            campos,
            selector,
            origenInicial,
            false,
        );


        // ==================================================
        // RADIO DISPOSITIVO
        // ==================================================

        selector.dispositivo.addEventListener(
            "change",
            () => {

                if (
                    !selector.dispositivo.checked
                ) {
                    return;
                }


                activarOrigen(
                    campos,
                    selector,
                    "dispositivo",
                    true,
                );


                if (
                    campos.dispositivo.value
                ) {

                    cargarMetadataOrigen(
                        campos,
                        "dispositivo",
                        campos.dispositivo.value,
                    );
                }
            }
        );


        // ==================================================
        // RADIO ITEM
        // ==================================================

        selector.itemCatalogo.addEventListener(
            "change",
            () => {

                if (
                    !selector.itemCatalogo.checked
                ) {
                    return;
                }


                activarOrigen(
                    campos,
                    selector,
                    "item_catalogo",
                    true,
                );


                if (
                    campos.itemCatalogo.value
                ) {

                    cargarMetadataOrigen(
                        campos,
                        "item_catalogo",
                        campos.itemCatalogo.value,
                    );
                }
            }
        );


        // ==================================================
        // SELECT DISPOSITIVO
        // ==================================================

        campos.dispositivo.addEventListener(
            "change",
            () => {

                if (
                    campos.origenActual
                    !== "dispositivo"
                ) {
                    return;
                }


                const id = (
                    campos.dispositivo.value
                );


                if (!id) {

                    limpiarCamposDerivados(
                        campos
                    );

                    return;
                }


                cargarMetadataOrigen(
                    campos,
                    "dispositivo",
                    id,
                );
            }
        );


        // ==================================================
        // SELECT ITEM
        // ==================================================

        campos.itemCatalogo.addEventListener(
            "change",
            () => {

                if (
                    campos.origenActual
                    !== "item_catalogo"
                ) {
                    return;
                }


                const id = (
                    campos.itemCatalogo.value
                );


                if (!id) {

                    limpiarCamposDerivados(
                        campos
                    );

                    return;
                }


                cargarMetadataOrigen(
                    campos,
                    "item_catalogo",
                    id,
                );
            }
        );


        /*
         * IMPORTANTE:
         *
         * NO cargamos metadata automáticamente al
         * inicializar una fila existente.
         *
         * Así preservamos:
         *
         * - descripción histórica;
         * - precio histórico;
         * - ajustes manuales.
         */
    }


    // ======================================================
    // INICIALIZAR FILA
    // ======================================================

    function inicializarFila(
        fila,
    ) {

        if (!fila) {
            return;
        }


        if (
            fila.dataset
                .proyectoDetalleInicializado
            === "1"
        ) {
            return;
        }


        fila.dataset
            .proyectoDetalleInicializado = "1";


        const campos = (
            obtenerCamposFila(
                fila
            )
        );


        if (!campos) {
            return;
        }


        // ==================================================
        // CAMBIOS MANUALES
        // ==================================================

        registrarCambiosManuales(
            campos
        );


        // ==================================================
        // CÁLCULOS
        // ==================================================

        registrarCalculosFila(
            campos
        );


        // ==================================================
        // DELETE
        // ==================================================

        registrarEliminacionFila(
            fila,
            campos
        );


        // ==================================================
        // MARKUP
        // ==================================================

        registrarMarkupFila(
            campos
        );


        // ==================================================
        // ORIGEN
        // ==================================================

        registrarOrigenFila(
            fila,
            campos
        );


        // ==================================================
        // ESTADO INICIAL
        // ==================================================

        actualizarMarkupReal(
            campos
        );

        recalcularImportes(
            campos
        );
    }


    // ======================================================
    // FILAS EXISTENTES
    // ======================================================

    function inicializarFilasExistentes() {

        const filas = (
            document.querySelectorAll(
                ".inline-group tr.form-row,"
                + ".detalle-tabla tr.form-row"
            )
        );


        filas.forEach(
            (fila) => {

                inicializarFila(
                    fila
                );
            }
        );
    }


    // ======================================================
    // OBTENER MANAGEMENT FORM
    // ======================================================

    function obtenerTotalForms() {

        return (
            document.querySelector(
                'input[name$="-TOTAL_FORMS"]'
            )
        );
    }


    // ======================================================
    // ELIMINAR NUEVA FILA SIN ROMPER ÍNDICES
    // ======================================================

    function marcarNuevaFilaComoEliminada(
        fila,
    ) {

        if (!fila) {
            return;
        }


        let campoDelete = (
            fila.querySelector(
                'input[name$="-DELETE"]'
            )
        );


        if (!campoDelete) {

            const campoReferencia = (
                fila.querySelector(
                    "input[name],"
                    + "select[name],"
                    + "textarea[name]"
                )
            );


            if (
                campoReferencia
                && campoReferencia.name
            ) {

                const coincidencia = (
                    campoReferencia.name.match(
                        /^(.*-\d+)-[^-]+$/
                    )
                );


                if (coincidencia) {

                    const prefijoForm = (
                        coincidencia[1]
                    );


                    campoDelete = (
                        document.createElement(
                            "input"
                        )
                    );


                    campoDelete.type = (
                        "hidden"
                    );

                    campoDelete.name = (
                        `${prefijoForm}-DELETE`
                    );

                    campoDelete.id = (
                        `id_${prefijoForm}-DELETE`
                    );


                    fila.appendChild(
                        campoDelete
                    );
                }
            }
        }


        if (campoDelete) {

            campoDelete.value = (
                "on"
            );

            campoDelete.checked = (
                true
            );
        }


        /*
         * No eliminamos físicamente la fila del DOM.
         *
         * Esto evita huecos en los índices del formset.
         */

        fila.style.display = (
            "none"
        );


        actualizarOrdenesNuevos();

        recalcularResumenEconomico();
    }


    // ======================================================
    // BOTÓN QUITAR NUEVA FILA
    // ======================================================

    function registrarBotonQuitarNuevaFila(
        fila,
    ) {

        if (!fila) {
            return;
        }


        const boton = (
            fila.querySelector(
                ".eliminar-detalle-nuevo"
            )
        );


        if (!boton) {
            return;
        }


        if (
            boton.dataset
                .quitarInicializado
            === "1"
        ) {
            return;
        }


        boton.dataset.quitarInicializado = (
            "1"
        );


        boton.addEventListener(
            "click",
            (event) => {

                event.preventDefault();

                marcarNuevaFilaComoEliminada(
                    fila
                );
            }
        );
    }


    // ======================================================
    // ORDEN AUTOMÁTICO VISUAL
    // ======================================================

    function actualizarOrdenesNuevos() {

        const filas = Array.from(
            document.querySelectorAll(
                ".detalle-tabla "
                + "tbody tr.form-row"
            )
        );


        let mayorOrden = 0;


        // ==================================================
        // EXISTENTES
        // ==================================================

        filas.forEach(
            (fila) => {

                if (
                    fila.style.display
                    === "none"
                ) {
                    return;
                }


                if (
                    fila.classList.contains(
                        "detalle-form-nuevo"
                    )
                ) {
                    return;
                }


                const campoOrden = (
                    fila.querySelector(
                        'input[name$="-orden"],'
                        + " .field-orden .readonly"
                    )
                );


                const orden = (
                    parseInt(
                        obtenerValorElemento(
                            campoOrden
                        ),
                        10
                    )
                );


                if (
                    Number.isFinite(
                        orden
                    )
                    && orden > mayorOrden
                ) {

                    mayorOrden = orden;
                }
            }
        );


        // ==================================================
        // NUEVOS
        // ==================================================

        let siguiente = (
            mayorOrden + 1
        );


        filas.forEach(
            (fila) => {

                if (
                    !fila.classList.contains(
                        "detalle-form-nuevo"
                    )
                ) {
                    return;
                }


                if (
                    fila.style.display
                    === "none"
                ) {
                    return;
                }


                const campoOrden = (
                    fila.querySelector(
                        'input[name$="-orden"]'
                    )
                );


                if (!campoOrden) {
                    return;
                }


                campoOrden.value = (
                    String(
                        siguiente
                    )
                );

                siguiente += 1;
            }
        );
    }


    // ======================================================
    // AGREGAR DETALLE - PANTALLA PERSONALIZADA
    // ======================================================

    function inicializarAgregarDetalle() {

        const boton = (
            document.getElementById(
                "agregar-detalle-proyecto"
            )
        );

        const template = (
            document.getElementById(
                "detalle-proyecto-empty-form"
            )
        );

        const totalForms = (
            obtenerTotalForms()
        );

        const tablaBody = (
            document.querySelector(
                ".detalle-tabla tbody"
            )
        );


        if (
            !boton
            || !template
            || !totalForms
            || !tablaBody
        ) {
            return;
        }


        if (
            boton.dataset
                .agregarInicializado
            === "1"
        ) {
            return;
        }


        boton.dataset.agregarInicializado = (
            "1"
        );


        boton.addEventListener(
            "click",
            (event) => {

                event.preventDefault();


                // ==========================================
                // ÍNDICE
                // ==========================================

                const indice = (
                    parseInt(
                        totalForms.value,
                        10
                    )
                );


                if (
                    !Number.isFinite(
                        indice
                    )
                ) {
                    return;
                }


                // ==========================================
                // EMPTY FORM
                // ==========================================

                const html = (
                    template.innerHTML.replace(
                        /__prefix__/g,
                        String(
                            indice
                        )
                    )
                );


                const contenedor = (
                    document.createElement(
                        "tbody"
                    )
                );


                contenedor.innerHTML = (
                    html.trim()
                );


                const fila = (
                    contenedor.querySelector(
                        "tr.form-row"
                    )
                );


                if (!fila) {
                    return;
                }


                // ==========================================
                // QUITAR MENSAJE "SIN DETALLES"
                // ==========================================

                if (
                    tablaBody.querySelectorAll(
                        "tr.form-row"
                    ).length === 0
                ) {

                    tablaBody
                        .querySelectorAll(
                            "tr:not(.detalle-error-fila)"
                        )
                        .forEach(
                            (filaVacia) => {

                                if (
                                    !filaVacia.classList
                                        .contains(
                                            "form-row"
                                        )
                                ) {
                                    filaVacia.remove();
                                }
                            }
                        );
                }


                // ==========================================
                // INSERTAR
                // ==========================================

                tablaBody.appendChild(
                    fila
                );


                // ==========================================
                // MANAGEMENT FORM
                // ==========================================

                totalForms.value = (
                    String(
                        indice + 1
                    )
                );


                // ==========================================
                // AUTOCOMPLETE
                // ==========================================

                inicializarAutocompleteFila(
                    fila
                );


                // ==========================================
                // COMPORTAMIENTO
                // ==========================================

                inicializarFila(
                    fila
                );

                registrarBotonQuitarNuevaFila(
                    fila
                );


                // ==========================================
                // ORDEN
                // ==========================================

                actualizarOrdenesNuevos();


                // ==========================================
                // RESUMEN
                // ==========================================

                recalcularResumenEconomico();
            }
        );
    }


    // ======================================================
    // NUEVAS FILAS YA PRESENTES
    // ======================================================

    function inicializarBotonesQuitarExistentes() {

        document
            .querySelectorAll(
                ".detalle-form-nuevo"
            )
            .forEach(
                (fila) => {

                    registrarBotonQuitarNuevaFila(
                        fila
                    );
                }
            );
    }


    // ======================================================
    // DJANGO INLINE: FORMSET ADDED
    // ======================================================

    function inicializarEventoFormsetDjango() {

        const $ = obtenerDjangoJQuery();

        if (!$) {
            return;
        }


        $(document).on(
            "formset:added",
            (
                event,
                $row,
            ) => {

                if (
                    !$row
                    || !$row.length
                ) {
                    return;
                }


                const fila = (
                    $row.get(0)
                );


                if (!fila) {
                    return;
                }


                inicializarFila(
                    fila
                );

                actualizarOrdenesNuevos();

                recalcularResumenEconomico();
            }
        );
    }


    // ======================================================
    // INICIALIZACIÓN GENERAL
    // ======================================================

    function inicializarPagina() {

        // ==================================================
        // FILAS
        // ==================================================

        inicializarFilasExistentes();


        // ==================================================
        // NUEVAS FILAS CUSTOM
        // ==================================================

        inicializarBotonesQuitarExistentes();

        inicializarAgregarDetalle();


        // ==================================================
        // MK
        // ==================================================

        inicializarAplicarMarkupTodos();

        inicializarVariablesComerciales();


        // ==================================================
        // INLINE DJANGO
        // ==================================================

        inicializarEventoFormsetDjango();


        // ==================================================
        // ORDEN
        // ==================================================

        actualizarOrdenesNuevos();


        // ==================================================
        // MK REAL
        // ==================================================

        actualizarMarkupTodasLasFilas();


        // ==================================================
        // RESUMEN
        // ==================================================

        recalcularResumenEconomico();
    }


    // ======================================================
    // DOM READY
    // ======================================================

    if (
        document.readyState
        === "loading"
    ) {

        document.addEventListener(
            "DOMContentLoaded",
            inicializarPagina
        );

    } else {

        inicializarPagina();
    }

})();