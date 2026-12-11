# Monedero · Manual de uso

El Monedero es una app para el móvil con la que los socios de una asociación pagan con **monedas virtuales** enseñando un código QR. Quien atiende la barra o la taquilla cobra leyendo ese código con la cámara del móvil, y quien está en la caja **recarga** los monederos a cambio de dinero. La administración da de alta a los usuarios, regala paquetes de monedas y ve las estadísticas.

Otros manuales: [INSTALACION.md](INSTALACION.md) · [COPIA-Y-RESTAURACION.md](COPIA-Y-RESTAURACION.md)

> En este manual se habla de «monedas», pero cada asociación puede llamarlas como quiera (fichas, tickets, fitxes…) en *Ajustes*.

---

## 1. Conceptos básicos

| Concepto | Qué es |
|---|---|
| **Monedero** | Lo tiene cada usuario. Muestra el **saldo total** y el desglose por contenedores. |
| **Contenedor «Saldo»** | Las monedas **compradas** en una recarga. **No caducan nunca.** |
| **Contenedor de paquete** | Monedas **regaladas o asignadas** por la asociación (cuota de socio, bono de fiestas, invitaciones…). Pueden tener **fecha de caducidad**. |
| **QR de pago** | Código que el socio enseña para pagar. Cambia cada poco tiempo y **solo sirve para un pago**: una captura de pantalla no vale. |
| **QR de recibir** | Código para que otra persona le envíe monedas. **No sirve para cobrarle.** |
| **Traspaso** | Envío de monedas de un usuario a otro. |

**Al pagar, se gasta primero lo que caduca antes** y lo comprado al final. Así nadie pierde monedas por despiste.

### Perfiles

Todos los usuarios tienen su monedero. Además, la administración puede dar a cada uno uno o varios permisos:

| Permiso | Qué añade |
|---|---|
| **Puede vender** | Pestaña **Vender**: cobra leyendo el QR del comprador. |
| **Puede recargar** | Pestaña **Recargar**: cobra dinero y carga monedas en los monederos. |
| **Administrador** | Acceso al **panel de administración**. |

## 2. Para los socios

### 2.1. Activar tu cuenta

Cuando la asociación te da de alta, recibes un correo **«Tu monedero de …: crea tu contraseña»**:

1. Pulsa **Crear mi contraseña** (el enlace sirve una sola vez y caduca en 14 días).
2. Escribe tu contraseña (mínimo 8 caracteres) dos veces. Entras directamente.
3. Sigue las instrucciones para instalar la app (también están en el correo).

¿No te ha llegado? Mira en la carpeta de spam o pide a la organización que te la reenvíe (o que te dé el enlace por WhatsApp).

### 2.2. Instalar la app

La dirección de la página de instalación es la de tu monedero seguida de `/app` (por ejemplo `https://monedero.miasociacion.org/app`); también está en el correo de bienvenida y en el cartel con QR.

- **Android**: pulsa **Descargar app Android** desde el móvil, abre el fichero descargado, permite «instalar apps de este origen» si el móvil lo pide y pulsa **Instalar**. Si Google Play Protect avisa de que la app no viene de la tienda, elige «Instalar de todos modos»: es la app de tu asociación.
  - Otra forma, sin descargar nada: abre la web con **Chrome** → menú **⋮** → **Instalar aplicación**.
- **iPhone / iPad**: abre la web con **Safari** → botón **Compartir** (cuadrado con flecha) → **Añadir a pantalla de inicio**. (Apple no permite instalar apps fuera de la App Store.)

Aparecerá un icono en la pantalla de inicio. Desde ahí se abre a pantalla completa, como cualquier app.

### 2.3. Entrar

Escribe tu **usuario o tu email** y tu contraseña. La sesión se mantiene abierta 60 días en ese móvil. Puedes cambiar la contraseña en el menú de tu nombre → **Cambiar contraseña**; al hacerlo se cierra la sesión en tus otros dispositivos.

Si te equivocas de contraseña 8 veces seguidas, tendrás que esperar 10 minutos para volver a intentarlo.

**¿Has olvidado tu contraseña?** Pulsa el enlace de la pantalla de entrada, escribe tu usuario o tu email y recibirás un enlace para elegir una nueva (caduca en 2 horas).

### 2.4. Tu monedero

La pestaña **Monedero** muestra:

- El **saldo disponible** y, si tienes paquetes, el **desglose por contenedor** con su fecha de caducidad.
- Tu **código de pago** (QR).
- Tus **últimos movimientos**. Todos están en la pestaña **Historial**.

### 2.5. Pagar

1. Abre la app en la pestaña **Monedero**, con **Pagar** seleccionado.
2. Enseña el QR a quien te cobra.
3. Cuando te cobran, el móvil **vibra** y aparece «Pago realizado» con lo descontado y tu saldo nuevo.

Detalles:
- El código se **renueva solo** («Se renueva en … s»). Si dudas, pulsa **Actualizar código**.
- Cada código sirve **para un solo pago**. Si te lo leen dos veces, la segunda no se cobra.
- Mientras enseñas el QR, la pantalla no se apaga (si el móvil lo permite). Sube el brillo si al lector le cuesta leerlo.
- Si no tienes saldo suficiente, a quien te cobra le aparece **«El usuario no puede comprar»** y no se descuenta nada.

### 2.6. Enviar monedas a otra persona

1. En **Monedero**, pulsa **Enviar monedas a otra persona** (o menú de tu nombre → *Enviar monedas*).
2. Elige a quién:
   - **Leer QR de quien recibe**: la otra persona te enseña su código de **Recibir** (ver 2.7), o
   - escribe su **nombre de usuario** y pulsa **Buscar**.
3. Comprueba el nombre que aparece, escribe **cuántas** monedas y, si tienes varios contenedores, **desde cuál**.
4. Opcional: un mensaje («la cena del sábado»).
5. Pulsa **Enviar** y confirma.

Detalles:
- Lo enviado de «Saldo» le llega al otro en su «Saldo». Lo enviado de un paquete le llega **con la misma caducidad**.
- Algunos paquetes **no se pueden traspasar** (lo decide la asociación).
- Si la asociación tiene los traspasos desactivados, no verás esta opción.

### 2.7. Recibir monedas

En **Monedero**, pulsa **Recibir** (junto a «Pagar»). Aparece un QR con borde discontinuo y tu nombre de usuario. Enséñalo a quien te quiere enviar monedas. Cuando las recibas, el móvil vibra y aparece el aviso.

### 2.8. Historial

La pestaña **Historial** lista todos tus movimientos con su fecha y el saldo después de cada uno:

| Movimiento | Qué significa |
|---|---|
| **Recarga** | Has comprado monedas en la caja. |
| **Venta** | Has pagado algo. |
| **Paquete asignado** | La asociación te ha dado un paquete. |
| **Traspaso enviado / recibido** | Has enviado o recibido monedas de otra persona. |
| **Caducidad** | Un paquete ha caducado y se han dado de baja las monedas que no habías gastado. |
| **Ajuste** | Corrección manual de la administración (con su motivo). |
| **Anulación** | Se ha deshecho un movimiento anterior (aparece tachado como «anulada»). |

## 3. Para quien vende (barra, taquilla…)

Necesitas el permiso **Puede vender**. Usa la pestaña **Vender**.

### 3.1. Cobrar

1. **Marca lo que se vende**:
   - toca un **producto** para añadir una unidad (con **−** y **+** ajustas la cantidad), y/o
   - escribe **otro importe** en monedas. Si la asociación no tiene productos, este es el campo «Coste de la venta».
   - Opcional: un **concepto**.
2. Comprueba el **Total** y pulsa **Cobrar … · leer QR**. Se abre la cámara.
3. **Apunta al QR del cliente** dentro del recuadro. Al leerlo, el móvil vibra.
4. Resultado:
   - 🟢 **Venta realizada**: nombre del cliente, lo cobrado y lo que le queda.
   - 🔴 **El usuario no puede comprar**: no tiene monedas suficientes (indica cuántas tiene y cuántas hacen falta). **No se ha cobrado nada.**
   - 🔴 **No se ha cobrado**: otro problema (ver la tabla de abajo).
5. Para el siguiente cliente con el mismo pedido, pulsa **Cobrar otra vez el mismo importe**. Para empezar de cero, **Nueva venta**.

Debajo aparecen **Mis últimas ventas**.

### 3.2. Mensajes que pueden salir

| Mensaje | Qué hacer |
|---|---|
| «El QR ha caducado» | El cliente lleva rato con la app abierta. Que pulse **Actualizar código**. |
| «Este QR ya se ha utilizado» | Ese código ya pagó algo. Que lo actualice. Si fue un error, la administración puede anular la venta. |
| «Este es un QR para recibir traspasos» | El cliente está enseñando su QR de **Recibir**. Que cambie a **Pagar**. |
| «No puedes cobrarte a ti mismo» | No se puede vender a tu propio monedero. |
| «Permiso de cámara denegado» | Activa la cámara para el navegador o la app en los ajustes del móvil. |
| «La cámara solo funciona con conexión segura (https)» | La web no va por https: avisa a la administración. |

Si el QR no se lee bien: más luz, más brillo en el móvil del cliente y acercar o alejar un poco.

## 4. Para quien recarga (caja)

Necesitas el permiso **Puede recargar**. Usa la pestaña **Recargar**. Las recargas van al contenedor **«Saldo»** y **no caducan**.

1. **Elige a quién**:
   - **Leer QR del cliente** (su QR de pago), o
   - **busca** por nombre, usuario, email o teléfono (mínimo 2 letras) y tócalo en la lista. Útil si no lleva el móvil.
2. Comprueba el nombre y el saldo actual.
3. Escribe las **monedas** a cargar (los botones **+5, +10, +20, +50** suman).
4. **Importe cobrado (€)**: se propone según el precio por moneda. Cámbialo si has cobrado otra cantidad.
5. **Forma de pago**: Efectivo, Tarjeta, Bizum, Transferencia o **Invitación (sin cobro)**, que pone el importe a 0.
6. Pulsa **Confirmar recarga de …**. Aparece «Recarga hecha» con el nuevo saldo, y el cliente recibe el aviso en su móvil.

No puedes recargar tu propio monedero (solo un administrador puede hacerlo, desde el panel). Debajo aparecen **Mis últimas recargas**.

## 5. Administración

Se entra desde el menú de tu nombre → **Administración**. Arriba están las secciones; **Ir a la app** vuelve al monedero.

### 5.1. Estadísticas

Elige el periodo: **Hoy, 7 días, 30 días, Este mes, Todo**, o un rango de fechas con **Aplicar**.

- **Consumo de monedas en el periodo**: la cifra principal, con número de ventas, unidades y compradores distintos.
- **Indicadores**: ventas, unidades vendidas, ticket medio, recargas, euros cobrados, monedas en circulación (ahora mismo), usuarios activos, anulaciones, regalo en paquetes, traspasos, pérdida por caducidad y consumo.
- **Gráficas**: monedas vendidas por día, monedas recargadas por día y ventas por hora del día. Pasa el ratón (o toca) por una columna para ver su valor.
- **Tablas**: ventas por producto (ventas unitarias), por vendedor, recargas por persona que cobra y por forma de pago, paquetes asignados, mejores compradores y tabla diaria.

### 5.2. Usuarios

**Dar de alta** (botón **+ Dar de alta**):

| Campo | Notas |
|---|---|
| Nombre y apellidos | Es lo que ven el vendedor y el recargador al leer el QR. |
| Usuario | Para entrar. Sin espacios; se guarda en minúsculas. |
| Email, teléfono | El email es necesario para la invitación y para «¿Has olvidado tu contraseña?»; con él también se puede entrar. Los dos sirven para buscar al socio al recargar. |
| Enviar invitación por correo | Marcado por defecto: la persona recibe un enlace para **crear su propia contraseña** e instrucciones para instalar la app (Android con la APK, e iPhone). |
| Contraseña | Solo si no envías invitación: se propone una aleatoria; **apúntala y dásela** al usuario. Mínimo 6 caracteres. |
| Permisos | *Puede recargar*, *Puede vender*, *Administrador*, *Activo*. Se pueden combinar. |
| Saldo inicial | Opcional: monedas, importe cobrado y forma de pago. Se registra como una recarga. |

**Buscar y filtrar**: por texto y por permiso (pueden vender, pueden recargar, administradores, desactivados) o **Pendientes de activar** (quien aún no ha creado su contraseña; junto al nombre aparece «invitado», «sin activar» o «invitación con error»). Con ese filtro, **Enviar invitación a las que no la tienen** reenvía las que no salieron.

**Desactivar** a alguien (*Editar* → desmarcar *Activo*) le impide entrar y usar su monedero (se cierran sus sesiones abiertas), pero conserva su historial. Para cambiarle la contraseña: *Editar* → *Nueva contraseña*; también se cierran sus sesiones en todos los dispositivos. No puedes quitarte a ti mismo el permiso de administrador ni desactivarte.

### 5.3. Importar un listado de personas

Para dar de alta a muchos socios a la vez: *Usuarios* → **Importar listado**.

1. Prepara un **CSV o Excel (.xlsx)** con una persona por fila y las columnas **Nombre, Apellidos, Email** y, si quieres, **Teléfono**. La primera fila puede ser la cabecera (se reconocen variantes como «Correo electrónico» o «Móvil»). Hay una **plantilla CSV** para descargar en esa pantalla.
2. Sube el fichero y pulsa **Analizar el fichero**. Todavía no se crea nada.
3. Revisa la **vista previa**:
   - **Nueva**: se dará de alta (se muestra el usuario que tendrá, sacado del email).
   - **Ya existe**: hay un usuario con ese email; se omite (no se duplica a nadie).
   - **Error**: falta el nombre o el email, el email no es válido o está repetido en el fichero; se omite.
4. Elige las opciones: **enviar la invitación por correo** (marcado por defecto), dar permiso para vender o recargar, y un **paquete de bienvenida** opcional.
5. Pulsa **Dar de alta a N personas** y confirma.

Las invitaciones se envían en segundo plano: puedes seguir trabajando. El resultado de cada una se ve en *Usuarios → Pendientes de activar* y en la ficha de cada persona. Si el correo no está configurado, las altas se hacen igual y las invitaciones salen cuando lo configures.

### 5.4. Ficha de un usuario

Al pulsar su nombre:

- **Acceso**: si la cuenta está activa o pendiente de activar, y el estado de la invitación (enviada, en cola o con error, y por qué).
  - **Enviar / Reenviar invitación** (si aún no se ha activado) o **Enviar enlace para cambiar la contraseña** (si ya está activa).
  - **Obtener enlace para enviarlo yo**: muestra el enlace de activación (o de cambio de contraseña) para mandarlo por WhatsApp, SMS…

- **Saldo total** y tabla de **contenedores**: nombre, caducidad y saldo. También aparecen los ya caducados.
- **Recargar (pagado, no caduca)**: igual que en la caja.
- **Asignar paquete**: uno guardado o uno **personalizado** (ver 5.6).
- **Ajuste manual**: suma (número positivo) o resta (negativo) monedas en el **contenedor** que elijas, con un **motivo** obligatorio. No deja restar más de lo que hay.
- **Movimientos de su monedero**, con el botón **Anular** (ver 5.7). Con el enlace de abajo ves también lo que esa persona ha vendido o recargado a otros.

### 5.5. Asignar paquetes a varios usuarios

En **Usuarios**:

1. Marca las casillas de los usuarios (la casilla de la cabecera marca todos los de la página).
2. En la barra **Asignar paquete**, elige el paquete o **Personalizado…** (nombre, monedas, caducidad, traspasable).
3. Elige **a los marcados** o **a todos los de este filtro** (por ejemplo, filtra «Pueden vender» para dar un bono al personal).
4. Pulsa **Asignar** y confirma.

Cada usuario recibe las monedas en el contenedor de ese paquete. Si ya tenía uno igual (mismo paquete y misma caducidad), se suman. Los usuarios desactivados no reciben nada.

### 5.6. Paquetes

Define los paquetes que se asignan a menudo:

| Campo | Notas |
|---|---|
| Nombre | Es el nombre del contenedor que verá el socio («Cuota de socio», «Bono fiestas 2026»). |
| Monedas | Cuántas da cada asignación. |
| Caducidad | **Sin caducidad**, **X días desde que se asigna** o **hasta una fecha fija**. Caduca al final de ese día. |
| Traspasable | Si se marca, el socio puede enviar esas monedas a otros (llegan con la misma caducidad). |
| Activo | Los desactivados no aparecen al asignar, pero lo ya asignado no cambia. |

Cuando un paquete caduca, las monedas que queden se dan de baja solas («Caducidad» en el historial y en las estadísticas).

### 5.7. Movimientos y anulaciones

**Movimientos** lista todo lo que pasa en el monedero, con filtros por texto, tipo, persona y fechas. **Exportar CSV (Excel)** descarga lo filtrado (con detalle de productos, contenedores, forma de pago y euros).

**Anular** deshace un movimiento sin borrarlo: crea un movimiento «Anulación» de signo contrario y marca el original como «anulada».

| Se anula | Efecto |
|---|---|
| Una venta | Se devuelven las monedas a los contenedores de los que salieron. |
| Una recarga | Se retiran las monedas (y los euros dejan de contar en las estadísticas). |
| Un paquete asignado o un ajuste | Se retira o se devuelve lo asignado o ajustado. |
| Un traspaso | Se deshacen **las dos partes**: se retira al que recibió y se devuelve al que envió. |

Si el usuario ya se ha gastado esas monedas, no se puede anular (sale un aviso). Las caducidades y las propias anulaciones no se pueden anular.

### 5.8. Productos

Botones que aparecen en **Vender** para marcar la venta con un toque y contar las **unidades vendidas** de cada cosa. Cada producto tiene nombre, precio en monedas, orden y si está activo. Se editan directamente en la tabla (**Guardar** en cada fila). Si no hay ninguno, el vendedor escribe el coste de cada venta.

### 5.9. Informes por email

En **Informes**:

1. **Programación**: marca *Enviar el informe automáticamente* y elige periodicidad (**diaria**, **semanal** con el día, o **mensual** con el día del mes, del 1 al 28) y la **hora**.
2. **Destinatarios**: direcciones separadas por comas.
3. **Servidor de correo (SMTP)**: ver [INSTALACION.md, punto 6](INSTALACION.md#6-correo-para-los-informes-e-invitaciones).
4. **Guardar**. El primer envío será en la próxima hora programada (no inmediatamente).

Cada informe cubre el **periodo anterior**: el diario, el día anterior; el semanal, los 7 días anteriores; el mensual, el mes anterior.

**Qué incluye**:

| Dato | Qué es |
|---|---|
| Ingresos (beneficio) | Euros anotados en las recargas del periodo. |
| Venta de monedas | Monedas cargadas en recargas pagadas. |
| Consumo de monedas | Monedas gastadas en ventas, con número de ventas y unidades. |
| En circulación | Monedas en los monederos ahora mismo, separando las de pago y las de paquetes. |
| Regalo en paquetes, traspasos, pérdida por caducidad | Lo asignado, lo movido entre usuarios y lo caducado en el periodo. |
| Valor del consumo / saldo de pago pendiente | Consumo y saldo de pago multiplicados por el precio de la moneda. |
| Tablas | Productos más vendidos, recargas por forma de pago, ventas por vendedor y paquetes asignados. |

**Ver o enviar ahora**: elige fechas y pulsa **Vista previa** (se abre en otra pestaña), **Enviármelo a mí** (al email de tu usuario, para probar) o **Enviar a los destinatarios**.

**Envíos recientes** muestra cada envío y, si falló, el motivo.

Para que el informe salga a su hora aunque nadie use la web, el hosting necesita una tarea programada (ver [INSTALACION.md, punto 3.5](INSTALACION.md#35-tareas-programadas-cron)).

### 5.10. Copias de seguridad

*Administración → Copias*. El Monedero hace **una copia cada día a las 3:00** sin configurar nada, las comprueba y conserva las recientes, una por semana y una por mes. En esta pantalla:

- **Hacer copia ahora**, **Descargar** y **Verificar** cualquier copia.
- **Programación**: cada 6 o 12 horas, diaria o semanal; cuántos días conservar; aviso por correo si falla.
- **Copia fuera del servidor** (muy recomendable): cada copia se envía además por correo **cifrada** con una contraseña. **Apúntala fuera del servidor**: sin ella no se pueden abrir esas copias.
- **Restaurar una copia** del listado o de un fichero (también las cifradas del correo). Pide tu contraseña y escribir RESTAURAR, y antes guarda una copia del estado actual.

Todos los detalles en [COPIA-Y-RESTAURACION.md](COPIA-Y-RESTAURACION.md).

### 5.11. Ajustes

| Ajuste | Notas |
|---|---|
| Nombre de la asociación, nombre corto | El corto es el que sale bajo el icono del móvil (máx. 24 letras). |
| Dirección web | Es la que va en el cartel con QR y en los enlaces del informe. |
| Color principal | Barra superior, botones y fondo del icono. Si es muy claro, se oscurece solo para que el texto se lea. |
| Nombre de la moneda, precio | El precio (en euros por moneda) propone el importe en las recargas y valora el consumo en el informe. |
| Permitir traspasos entre usuarios | Desmárcalo para que nadie pueda enviar monedas. |

**Logo e icono de la app**:

- **Logo** (PNG, JPG, WebP o GIF, hasta 8 MB; mejor PNG con fondo transparente): aparece en la barra superior, la pantalla de acceso, el cartel y el informe. Se puede quitar.
- **Icono de la app**: **iniciales** sobre la moneda, **el logo** (sobre el color principal o sobre blanco) o **una imagen propia** cuadrada. Con un logo alargado (símbolo + texto) el icono queda pequeño: mejor subir solo el símbolo como imagen propia.
- **Vista previa** de cómo queda en Android, iPhone y escritorio.

Los móviles que ya tenían la app instalada no cambian el icono hasta que se reinstala (lo deciden Android e iOS).

**App Android (APK)**: el servidor genera la app de la asociación (nombre corto, icono, color y dirección) y la firma con una clave propia; se descarga en `…/app` y va en el correo de invitación. Aquí ves el paquete y la **huella de la firma**, puedes descargarla y **volver a generarla**. Se regenera sola al cambiar el logo, el icono, el color o el nombre; para ver los cambios, los socios tienen que instalarla de nuevo (se actualiza sin perder la sesión). La clave de firma va en las copias de seguridad: no la borres.

**Cartel con QR para imprimir**: hoja A4 con el logo, el QR de la dirección web e instrucciones de instalación para Android e iPhone. Pulsa **Imprimir** y cuélgalo en el local.

## 6. Preguntas frecuentes

**Un socio ha olvidado su contraseña.** Puede recuperarla él mismo con «¿Has olvidado tu contraseña?» en la pantalla de entrada (si tiene email). Si no, desde su ficha: **Enviar enlace para cambiar la contraseña**, u **Obtener enlace para enviarlo yo**, o *Editar / contraseña* y darle una nueva.

**A un socio no le ha llegado la invitación.** Mira su ficha: indica si se envió o el error. Que revise el spam; si no, **Reenviar invitación** u **Obtener enlace para enviarlo yo** y mándaselo por WhatsApp. El enlace caduca a los 14 días: después basta con reenviarla.

**La app Android no se instala («App no instalada»).** Suele ser una versión anterior firmada con otra clave: desinstálala del móvil e instala la nueva.

**Se ha cobrado algo por error.** Administración → Movimientos (o la ficha del usuario) → **Anular** en esa venta. Las monedas vuelven a su monedero.

**Un socio dice que le han desaparecido monedas.** Mira su ficha: en los movimientos aparecerá una **Caducidad** (paquete vencido), una **Venta** o un **Traspaso enviado**, con fecha y concepto.

**¿Puede un socio tener saldo negativo?** No. Ninguna operación deja un contenedor ni un monedero por debajo de cero, aunque se cobre desde dos móviles a la vez.

**¿Qué pasa si se pierde el móvil?** Cambia la contraseña del usuario desde el panel (o la propia persona desde otro dispositivo): la sesión del móvil perdido se cierra al momento. Desactivar al usuario también la cierra. Además, el QR de pago caduca en dos minutos y solo sirve una vez.

**¿Funciona sin internet?** No. El saldo y los cobros se comprueban en el servidor en el momento. Sin conexión, la app muestra un aviso.

**¿Se pueden devolver monedas por dinero?** El monedero no gestiona devoluciones de dinero. Si la asociación lo hace, registra la salida con un **ajuste** negativo en el contenedor «Saldo», con el motivo.
