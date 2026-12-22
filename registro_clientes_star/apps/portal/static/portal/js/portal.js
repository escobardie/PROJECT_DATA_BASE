/*
 * Comportamiento dinámico de los formularios del portal.
 *
 * Los formularios lo piden con atributos data-* (ver
 * "COMPORTAMIENTO DINÁMICO" en apps/portal/forms.py):
 *
 *   data-buscador        lista con buscador
 *   data-autocompletar   al elegir, completa otros campos
 *   data-calculo         resultado en vivo (CALCULOS)
 *   data-mostrar-si      se muestra según otro campo (con
 *                        data-modo="resaltar", se resalta)
 *
 * Además, en todo formulario: aviso de campos obligatorios
 * antes de enviar, botón "Guardando…" sin doble envío y foco
 * en el primer error que devuelve el servidor.
 *
 * Es una mejora: sin JavaScript todo funciona igual y el
 * servidor valida siempre.
 */
(function () {
  "use strict";

  // ----------------------------------------------------
  // Utilidades
  // ----------------------------------------------------

  function normalizar(texto) {
    return (texto || "")
      .normalize("NFD")
      .replace(/[\u0300-\u036f]/g, "")
      .toLowerCase()
      .trim();
  }

  function campoDe(elemento) {
    return elemento.closest(".campo") || elemento;
  }

  function control(form, nombre) {
    return form.elements.namedItem(nombre);
  }

  function valorDe(form, nombre) {
    var el = control(form, nombre);
    if (!el) return "";
    if (el.type === "checkbox") return el.checked ? "on" : "";
    return el.value;
  }

  function numero(texto) {
    if (texto === null || texto === undefined || String(texto).trim() === "") return null;
    var n = Number(String(texto).replace(",", "."));
    return isNaN(n) ? null : n;
  }

  var formatoImporte = new Intl.NumberFormat("es-AR", {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  });

  function importe(n) {
    return "$" + formatoImporte.format(n);
  }

  function avisarCambio(el) {
    el.dispatchEvent(new Event("input", { bubbles: true }));
    el.dispatchEvent(new Event("change", { bubbles: true }));
  }

  // ----------------------------------------------------
  // Buscador en listas
  // ----------------------------------------------------

  function prepararBuscador(select) {
    if (select.dataset.buscadorListo) return;
    select.dataset.buscadorListo = "1";

    // Copia de las opciones originales (con sus grupos).
    var grupos = [];
    Array.prototype.forEach.call(select.children, function (hijo) {
      if (hijo.tagName === "OPTGROUP") {
        grupos.push({ etiqueta: hijo.label, opciones: Array.prototype.slice.call(hijo.children) });
      } else {
        grupos.push({ etiqueta: null, opciones: [hijo] });
      }
    });

    var etiqueta = campoDe(select).querySelector(".campo__etiqueta");
    var entrada = document.createElement("input");
    entrada.type = "search";
    entrada.className = "buscador";
    entrada.placeholder = "Buscar…";
    entrada.autocomplete = "off";
    entrada.setAttribute(
      "aria-label",
      "Buscar en " + (etiqueta ? etiqueta.textContent.replace("*", "").trim() : "la lista")
    );

    var sinResultados = document.createElement("span");
    sinResultados.className = "campo__ayuda buscador__vacio";
    sinResultados.textContent = "Sin coincidencias.";
    sinResultados.hidden = true;

    // El <label> del campo nombraría al buscador (primer
    // control): la lista conserva su propio nombre.
    if (etiqueta && !select.getAttribute("aria-label")) {
      select.setAttribute("aria-label", etiqueta.textContent.replace("*", "").trim());
    }

    select.parentNode.insertBefore(entrada, select);
    select.parentNode.insertBefore(sinResultados, select.nextSibling);

    function filtrar() {
      var buscado = normalizar(entrada.value);
      var palabras = buscado ? buscado.split(/\s+/) : [];
      var elegido = select.value;
      var primera = null;
      var visibles = 0;

      select.textContent = "";

      grupos.forEach(function (grupo) {
        var coinciden = grupo.opciones.filter(function (opcion) {
          if (opcion.value === "") return true; // "---------"
          var texto = normalizar(opcion.textContent);
          return palabras.every(function (p) { return texto.indexOf(p) !== -1; });
        });
        if (!coinciden.length) return;

        var destino = select;
        if (grupo.etiqueta !== null) {
          destino = document.createElement("optgroup");
          destino.label = grupo.etiqueta;
          select.appendChild(destino);
        }
        coinciden.forEach(function (opcion) {
          destino.appendChild(opcion);
          if (opcion.value !== "") {
            visibles += 1;
            if (!primera) primera = opcion;
          }
        });
      });

      sinResultados.hidden = !palabras.length || visibles > 0;

      var sigue = Array.prototype.some.call(select.options, function (o) {
        return o.value === elegido;
      });
      // Sin nada elegido todavía, la búsqueda elige la primera coincidencia.
      if (sigue && !(elegido === "" && palabras.length && primera)) {
        select.value = elegido;
      } else if (primera) {
        select.value = primera.value;
        avisarCambio(select);
      }
    }

    entrada.addEventListener("input", filtrar);
    entrada.addEventListener("keydown", function (evento) {
      if (evento.key === "Enter") {
        evento.preventDefault(); // no enviar el formulario
        select.focus();
      }
    });
  }

  // ----------------------------------------------------
  // Autocompletar al elegir
  // ----------------------------------------------------

  function prepararAutocompletar(select) {
    var opciones;
    try {
      opciones = JSON.parse(select.dataset.autocompletar);
    } catch (e) {
      return;
    }
    var form = select.form;
    var info = document.createElement("span");
    info.className = "campo__ayuda campo__info";
    info.setAttribute("aria-live", "polite");
    select.insertAdjacentElement("afterend", info);

    // Valor que puso el autocompletado en cada campo.
    var puestos = {};

    function aplicar(inicial) {
      var datos = opciones[select.value];
      info.textContent = datos && datos.info ? datos.info : "";
      if (!datos || !datos.campos) return;

      Object.keys(datos.campos).forEach(function (nombre) {
        var el = control(form, nombre);
        if (!el) return;
        var actual = el.value;
        var nuevo = datos.campos[nombre];
        // Se respeta lo que escribió el usuario.
        var libre = actual === "" || actual === puestos[nombre];
        if (inicial) {
          // Al cargar la página (edición o error): solo se
          // recuerda el valor, no se pisa nada.
          if (actual === nuevo) puestos[nombre] = nuevo;
          return;
        }
        if (libre && actual !== nuevo) {
          el.value = nuevo;
          puestos[nombre] = nuevo;
          campoDe(el).classList.add("campo--autocompletado");
          setTimeout(function () { campoDe(el).classList.remove("campo--autocompletado"); }, 1200);
          avisarCambio(el);
        }
      });
    }

    select.addEventListener("change", function () { aplicar(false); });
    aplicar(true);
  }

  // ----------------------------------------------------
  // Cálculos en vivo
  // ----------------------------------------------------

  function precioDeLista(form, campoSelect, nombre) {
    var select = control(form, campoSelect);
    if (!select || !select.dataset.autocompletar) return null;
    try {
      var datos = JSON.parse(select.dataset.autocompletar)[select.value];
      return datos && datos.campos ? numero(datos.campos[nombre]) : null;
    } catch (e) {
      return null;
    }
  }

  var CALCULOS = {
    // Ítem del presupuesto: igual que proyecto/services/totales.py
    item: function (form) {
      var cantidad = numero(valorDe(form, "cantidad"));
      var precio = numero(valorDe(form, "precio_unitario"));
      if (precio === null) precio = precioDeLista(form, "item_catalogo", "precio_unitario");
      if (cantidad === null || precio === null) return "";
      var subtotal = Math.round(cantidad * precio * 100) / 100;
      var total = subtotal - (numero(valorDe(form, "descuento_importe")) || 0)
        + (numero(valorDe(form, "impuestos_importe")) || 0);
      return "Subtotal " + importe(subtotal) + " · Total del ítem " + importe(total);
    },

    // Obra: apps/common/dias_habiles.py (lunes a viernes)
    fin_obra: function (form) {
      var campo = control(form, "dias_estimados");
      var dias = numero(valorDe(form, "dias_estimados"));
      if (!dias || dias < 1) return "";
      var desde = valorDe(form, "fecha_inicio") || campo.dataset.desde;
      if (!desde) return "La fecha de fin se calcula cuando el proyecto tenga fecha planificada o de inicio.";
      var partes = desde.split("-");
      var dia = new Date(Number(partes[0]), Number(partes[1]) - 1, Number(partes[2]));
      var contados = 0;
      for (;;) {
        var semana = dia.getDay();
        if (semana !== 0 && semana !== 6) {
          contados += 1;
          if (contados >= dias) break;
        }
        dia.setDate(dia.getDate() + 1);
      }
      return "Fin estimado de obra: " + dia.toLocaleDateString("es-AR", {
        weekday: "long", day: "numeric", month: "long", year: "numeric",
      }) + " (" + dias + " día" + (dias === 1 ? "" : "s") + " hábil" + (dias === 1 ? "" : "es") + ")";
    },

    // Ítem del catálogo: ItemCatalogo.margen_bruto / porcentaje_margen
    margen: function (form) {
      var costo = numero(valorDe(form, "costo"));
      var precio = numero(valorDe(form, "precio_venta"));
      if (costo === null || precio === null) return "";
      var margen = precio - costo;
      var texto = "Margen " + importe(margen);
      if (costo > 0) texto += " (" + formatoImporte.format(margen / costo * 100) + "% sobre el costo)";
      if (precio > 0 && precio < costo) texto += " · el precio no puede ser menor que el costo";
      return texto;
    },

    // Servicio contratado: ServicioContratado.importe_final
    servicio: function (form) {
      var precio = numero(valorDe(form, "precio_abono"));
      if (precio === null) precio = precioDeLista(form, "servicio", "precio_abono");
      if (precio === null) return "";
      var descuento = numero(valorDe(form, "descuento_porcentaje")) || 0;
      var final = precio * (1 - descuento / 100);
      return "Abono final " + importe(final) + (descuento ? " (con " + descuento + "% de descuento)" : "");
    },

    // Línea de presupuesto Telecom: DetallePresupuestoTelecom.calcular_subtotal
    // (el precio sale del ítem; en la edición viene en data-precio).
    linea_telecom: function (form) {
      var campo = control(form, "cantidad");
      var cantidad = numero(valorDe(form, "cantidad"));
      var precio = precioDeLista(form, "concepto", "precio_unitario");
      if (precio === null && campo.dataset.precio) precio = numero(campo.dataset.precio);
      if (cantidad === null || precio === null) return "";
      var moneda = campo.dataset.moneda || "";
      var select = control(form, "concepto");
      if (!moneda && select && select.dataset.autocompletar) {
        try {
          var datos = JSON.parse(select.dataset.autocompletar)[select.value];
          moneda = (datos && datos.campos && datos.campos.moneda) || "";
        } catch (e) { moneda = ""; }
      }
      return "Subtotal " + (moneda ? moneda + " " : "$") + formatoImporte.format(Math.round(cantidad * precio * 100) / 100);
    },
  };

  function prepararCalculo(el) {
    var calcular = CALCULOS[el.dataset.calculo];
    var form = el.form;
    if (!calcular || !form || form.dataset.calculoListo) return;
    form.dataset.calculoListo = "1";

    var salida = document.createElement("output");
    salida.className = "calculo";
    salida.setAttribute("aria-live", "polite");
    var acciones = form.querySelector(".acciones");
    form.insertBefore(salida, acciones || null);

    function actualizar() {
      var texto = calcular(form);
      salida.textContent = texto;
      salida.hidden = !texto;
    }

    form.addEventListener("input", actualizar);
    form.addEventListener("change", actualizar);
    actualizar();
  }

  // ----------------------------------------------------
  // Mostrar según otro campo
  // ----------------------------------------------------

  function prepararCondicion(el) {
    var partes = el.dataset.mostrarSi.split("=");
    var form = el.form || el.closest("form") || document;
    var controlador = form.elements ? form.elements.namedItem(partes[0]) : document.getElementsByName(partes[0])[0];
    if (!controlador) return;
    var valores = (partes[1] || "").split("|");
    var objetivo = el.matches("input, select, textarea") ? campoDe(el) : el;
    var resaltar = el.dataset.modo === "resaltar";

    function actualizar() {
      var valor = controlador.type === "checkbox" ? (controlador.checked ? "on" : "") : controlador.value;
      var cumple = valores.indexOf(valor) !== -1;
      if (resaltar) {
        objetivo.classList.toggle("campo--resaltado", cumple);
      } else {
        objetivo.hidden = !cumple;
      }
    }

    controlador.addEventListener("change", actualizar);
    actualizar();
  }

  // ----------------------------------------------------
  // Obligatorios, doble envío y errores del servidor
  // ----------------------------------------------------

  function mensajeDe(el) {
    if (el.validity.valueMissing) {
      return el.tagName === "SELECT" ? "Elegí una opción." : "Completá este campo.";
    }
    return el.validationMessage;
  }

  function limpiarError(el) {
    var campo = campoDe(el);
    campo.classList.remove("campo--invalido");
    var previo = campo.querySelector(".campo__error[data-js]");
    if (previo) previo.remove();
    el.removeAttribute("aria-invalid");
  }

  function marcarError(el) {
    limpiarError(el);
    var campo = campoDe(el);
    var error = document.createElement("span");
    error.className = "campo__error";
    error.dataset.js = "1";
    error.textContent = mensajeDe(el);
    campo.classList.add("campo--invalido");
    campo.appendChild(error);
    el.setAttribute("aria-invalid", "true");
  }

  function validar(form) {
    var primero = null;
    Array.prototype.forEach.call(form.elements, function (el) {
      if (!el.willValidate || el.type === "hidden" || el.disabled) return;
      if (campoDe(el).hidden || el.closest("[hidden]")) return;
      if (el.validity.valid) {
        limpiarError(el);
        return;
      }
      marcarError(el);
      if (!primero) primero = el;
    });
    if (primero) {
      primero.focus();
      primero.scrollIntoView({ block: "center", behavior: "smooth" });
    }
    return !primero;
  }

  function prepararEnvio(form) {
    form.addEventListener("input", function (evento) {
      if (evento.target.getAttribute("aria-invalid") && evento.target.validity.valid) {
        limpiarError(evento.target);
      }
    });
    form.addEventListener("change", function (evento) {
      if (evento.target.getAttribute && evento.target.getAttribute("aria-invalid") && evento.target.validity.valid) {
        limpiarError(evento.target);
      }
    });

    form.addEventListener("submit", function (evento) {
      // Cancelado por un confirm() del formulario.
      if (evento.defaultPrevented) return;

      if (form.dataset.enviando) {
        evento.preventDefault();
        return;
      }
      // Todavía se están achicando las fotos.
      if (form.dataset.procesando) {
        evento.preventDefault();
        return;
      }
      if (!validar(form)) {
        evento.preventDefault();
        return;
      }
      if ((form.method || "get").toLowerCase() !== "post") return;
      // Se abre en otra pestaña (vista previa): este formulario sigue en uso.
      if (evento.submitter && evento.submitter.formTarget === "_blank") return;

      form.dataset.enviando = "1";
      var boton = evento.submitter || form.querySelector("button[type=submit], button:not([type])");
      if (boton) {
        boton.dataset.textoOriginal = boton.textContent;
        boton.textContent = "Guardando…";
        boton.classList.add("boton--enviando");
        // Después del envío, para no perder el name/value del botón.
        setTimeout(function () { boton.disabled = true; }, 0);
      }
    });
  }

  // Volver con "atrás" a una página con el formulario enviado.
  window.addEventListener("pageshow", function (evento) {
    if (!evento.persisted) return;
    document.querySelectorAll("form[data-enviando]").forEach(function (form) {
      delete form.dataset.enviando;
      form.querySelectorAll(".boton--enviando").forEach(function (boton) {
        boton.disabled = false;
        boton.classList.remove("boton--enviando");
        if (boton.dataset.textoOriginal) boton.textContent = boton.dataset.textoOriginal;
      });
    });
  });

  function enfocarPrimerError() {
    var error = document.querySelector(".campo .campo__error");
    if (!error) return;
    var campo = error.closest(".campo");
    var details = campo.closest("details");
    if (details) details.open = true;
    var el = campo.querySelector("input:not([type=search]), select, textarea");
    campo.classList.add("campo--invalido");
    if (el) {
      el.setAttribute("aria-invalid", "true");
      el.focus({ preventScroll: true });
    }
    campo.scrollIntoView({ block: "center" });
  }

  // ----------------------------------------------------
  // Arranque
  // ----------------------------------------------------

  // Líneas de tiempo (agendas): si no entran enteras, abren
  // desplazadas para que el día de hoy quede a la vista.
  function centrarEnHoy(contenedor) {
    var hoy = contenedor.querySelector(".linea__dia--hoy");
    if (!hoy || contenedor.scrollWidth <= contenedor.clientWidth) return;
    var nombre = contenedor.querySelector(".linea__nombre");
    var fijo = nombre ? nombre.offsetWidth : 0;
    var columna = hoy.getBoundingClientRect().left - contenedor.getBoundingClientRect().left + contenedor.scrollLeft;
    // Uno o dos días previos quedan visibles para dar contexto.
    contenedor.scrollLeft = Math.max(0, columna - fijo - hoy.offsetWidth * 2);
  }

  // ------------------------------------------------------------
  // Fotos: el celular saca fotos de 4 a 10 MB. Antes de enviarlas
  // se achican a 1920 px de lado mayor (JPEG), así suben rápido
  // con datos móviles. Otros archivos (PDF, Word...) no se tocan.
  // ------------------------------------------------------------
  var LADO_MAXIMO = 1920;
  var ACHICAR_DESDE = 1.5 * 1024 * 1024;

  function megas(bytes) {
    return (bytes / 1024 / 1024).toFixed(1).replace(".", ",") + " MB";
  }

  function achicarFoto(archivo) {
    return new Promise(function (resolver) {
      if (!/^image\/(jpeg|png|webp)$/.test(archivo.type) || archivo.size < ACHICAR_DESDE) {
        resolver(archivo);
        return;
      }
      var url = URL.createObjectURL(archivo);
      var imagen = new Image();
      imagen.onload = function () {
        URL.revokeObjectURL(url);
        var escala = Math.min(1, LADO_MAXIMO / Math.max(imagen.width, imagen.height));
        var lienzo = document.createElement("canvas");
        lienzo.width = Math.round(imagen.width * escala);
        lienzo.height = Math.round(imagen.height * escala);
        lienzo.getContext("2d").drawImage(imagen, 0, 0, lienzo.width, lienzo.height);
        lienzo.toBlob(function (blob) {
          if (!blob || blob.size >= archivo.size) { resolver(archivo); return; }
          var nombre = archivo.name.replace(/\.[^.]+$/, "") + ".jpg";
          resolver(new File([blob], nombre, { type: "image/jpeg", lastModified: archivo.lastModified }));
        }, "image/jpeg", 0.82);
      };
      imagen.onerror = function () { URL.revokeObjectURL(url); resolver(archivo); };
      imagen.src = url;
    });
  }

  function prepararFotos(input) {
    if (typeof DataTransfer === "undefined" || !window.Promise) return;
    var aviso = document.createElement("span");
    aviso.className = "campo__ayuda campo__ayuda--fotos";
    aviso.setAttribute("aria-live", "polite");
    input.insertAdjacentElement("afterend", aviso);

    input.addEventListener("change", function () {
      var originales = Array.prototype.slice.call(input.files || []);
      if (!originales.length || input.dataset.achicando) return;
      var form = input.form;
      var antes = originales.reduce(function (t, a) { return t + a.size; }, 0);
      input.dataset.achicando = "1";
      if (form) form.dataset.procesando = "1";
      aviso.textContent = "Preparando " + (originales.length === 1 ? "la foto" : "las fotos") + "…";

      Promise.all(originales.map(achicarFoto)).then(function (listos) {
        var transferencia = new DataTransfer();
        listos.forEach(function (a) { transferencia.items.add(a); });
        input.files = transferencia.files;
        var despues = listos.reduce(function (t, a) { return t + a.size; }, 0);
        var cantidad = listos.length === 1 ? "1 archivo" : listos.length + " archivos";
        aviso.textContent = despues < antes
          ? cantidad + " · " + megas(antes) + " → " + megas(despues)
          : cantidad + " · " + megas(despues);
      }).catch(function () {
        aviso.textContent = "";
      }).then(function () {
        delete input.dataset.achicando;
        if (form) delete form.dataset.procesando;
      });
    });
  }

  // ------------------------------------------------------------
  // Firma en pantalla: se dibuja con el dedo (o el mouse) y se
  // guarda como PNG en el campo oculto al soltar cada trazo.
  // ------------------------------------------------------------
  function prepararFirma(caja) {
    var lienzo = caja.querySelector("canvas");
    var campo = caja.querySelector("input[type=hidden]");
    var borrar = caja.querySelector("[data-firma-borrar]");
    var ctx = lienzo.getContext("2d");
    var dibujando = false;
    var ultimo = null;

    function ajustarTamanio() {
      var escala = window.devicePixelRatio || 1;
      var ancho = lienzo.clientWidth;
      var alto = lienzo.clientHeight;
      if (!ancho || !alto) return;
      var previa = campo.value;
      lienzo.width = Math.round(ancho * escala);
      lienzo.height = Math.round(alto * escala);
      ctx.setTransform(escala, 0, 0, escala, 0, 0);
      ctx.lineWidth = 2.4;
      ctx.lineCap = "round";
      ctx.lineJoin = "round";
      ctx.strokeStyle = "#111827";
      if (previa) {
        var imagen = new Image();
        imagen.onload = function () { ctx.drawImage(imagen, 0, 0, ancho, alto); };
        imagen.src = previa;
      }
    }

    function punto(evento) {
      var caja = lienzo.getBoundingClientRect();
      return { x: evento.clientX - caja.left, y: evento.clientY - caja.top };
    }

    lienzo.addEventListener("pointerdown", function (evento) {
      evento.preventDefault();
      if (!lienzo.width) ajustarTamanio();
      lienzo.setPointerCapture(evento.pointerId);
      dibujando = true;
      ultimo = punto(evento);
      ctx.beginPath();
      ctx.arc(ultimo.x, ultimo.y, ctx.lineWidth / 2, 0, Math.PI * 2);
      ctx.fillStyle = ctx.strokeStyle;
      ctx.fill();
      caja.classList.add("firma--con-trazo");
    });
    lienzo.addEventListener("pointermove", function (evento) {
      if (!dibujando) return;
      evento.preventDefault();
      var nuevo = punto(evento);
      ctx.beginPath();
      ctx.moveTo(ultimo.x, ultimo.y);
      ctx.lineTo(nuevo.x, nuevo.y);
      ctx.stroke();
      ultimo = nuevo;
    });
    function terminar() {
      if (!dibujando) return;
      dibujando = false;
      campo.value = lienzo.toDataURL("image/png");
      limpiarError(campo);
    }
    lienzo.addEventListener("pointerup", terminar);
    lienzo.addEventListener("pointercancel", terminar);

    borrar.addEventListener("click", function () {
      ctx.clearRect(0, 0, lienzo.width, lienzo.height);
      campo.value = "";
      caja.classList.remove("firma--con-trazo");
    });

    // Dentro de un <details> cerrado mide 0: se ajusta al abrirlo.
    var detalles = caja.closest("details");
    if (detalles) detalles.addEventListener("toggle", function () { if (detalles.open) ajustarTamanio(); });
    window.addEventListener("resize", function () { if (lienzo.clientWidth) ajustarTamanio(); });
    ajustarTamanio();
    if (campo.value) caja.classList.add("firma--con-trazo");
  }

  // Portal instalable: registra el service worker (aviso sin conexión).
  function registrarServiceWorker() {
    var url = document.body && document.body.dataset.serviceWorker;
    if (!url || !("serviceWorker" in navigator)) return;
    navigator.serviceWorker.register(url, { scope: document.body.dataset.alcance }).catch(function () {});
  }

  // /app/cache/: antes de enviar, borra las copias del service worker
  // y lo da de baja. El servidor completa con Clear-Site-Data.
  function prepararBorrarCache(form) {
    form.addEventListener("submit", function (evento) {
      evento.preventDefault();
      var boton = form.querySelector("button[type=submit]");
      if (boton) { boton.disabled = true; boton.textContent = "Borrando…"; }
      var tareas = [];
      if (window.caches) {
        tareas.push(caches.keys().then(function (claves) {
          return Promise.all(claves.map(function (clave) { return caches.delete(clave); }));
        }));
      }
      if ("serviceWorker" in navigator) {
        tareas.push(navigator.serviceWorker.getRegistrations().then(function (registros) {
          return Promise.all(registros.map(function (r) { return r.unregister(); }));
        }));
      }
      Promise.all(tareas).catch(function () {}).then(function () { form.submit(); });
    });
  }

  function iniciar() {
    var borrandoCache = document.querySelector("form[data-borrar-cache]");
    if (borrandoCache) {
      prepararBorrarCache(borrandoCache);
    } else {
      registrarServiceWorker();
    }
    document.querySelectorAll("input[type=file][data-comprimir-fotos]").forEach(prepararFotos);
    document.querySelectorAll("[data-firma]").forEach(prepararFirma);
    document.querySelectorAll("[data-buscador]").forEach(prepararBuscador);
    document.querySelectorAll("[data-autocompletar]").forEach(prepararAutocompletar);
    document.querySelectorAll("[data-mostrar-si]").forEach(prepararCondicion);
    document.querySelectorAll("[data-calculo]").forEach(prepararCalculo);
    document.querySelectorAll("form:not([data-borrar-cache])").forEach(prepararEnvio);
    document.querySelectorAll(".linea__desplazable").forEach(centrarEnHoy);
    enfocarPrimerError();
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", iniciar);
  } else {
    iniciar();
  }
})();
