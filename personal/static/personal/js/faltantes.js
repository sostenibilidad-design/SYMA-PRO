// Personal: ventana de personas que faltan en «Cargos» sin retiro registrado.
// Se abre al entrar mientras haya faltantes; al cerrarla queda el botón #btn-faltantes, que la vuelve a abrir.
// Necesita avisos.js cargado antes y los datos en <script id="datos-faltantes"> (json_script).
(function () {
    const datos = document.getElementById('datos-faltantes');
    const boton = document.getElementById('btn-faltantes');
    if (!datos || !window.Avisos) return;

    const faltantes = JSON.parse(datos.textContent);
    if (!faltantes.length) return;

    let abierta = false;
    function abrir() {
        if (abierta) return;
        abierta = true;
        window.Avisos.faltantesEnCargos(faltantes).then(() => {
            abierta = false;
            if (boton) boton.focus();
        });
    }

    if (boton) boton.addEventListener('click', abrir);
    abrir();
})();
