# Monedero virtual

Web app instalable en móviles (Android e iOS) para pagar con monedas virtuales mediante un código QR.

**Manuales:** [Instalación](INSTALACION.md) · [Uso](MANUAL.md) · [Copias de seguridad y restauración](COPIA-Y-RESTAURACION.md)

- **Usuarios**: ven su saldo (desglosado por contenedores), su historial, un **QR de pago** que se renueva solo y sirve para un único pago, y un **QR para recibir** traspasos. Pueden **enviar monedas a otros usuarios**.
- **Personas que recargan**: cobran el dinero (efectivo, tarjeta, Bizum…) y cargan monedas leyendo el QR del cliente o buscándolo por nombre.
- **Personas que venden**: marcan el coste de la venta (productos predefinidos o importe libre), se abre la cámara, leen el QR del comprador y se descuentan las monedas. Si no tiene saldo suficiente aparece **«El usuario no puede comprar»** y no se descuenta nada.
- **Altas**: una a una o **importando un listado** (CSV o Excel con nombre, apellidos y email). Cada persona recibe un **correo de invitación** para crear su contraseña, con las instrucciones para instalar la app en iPhone y Android.
- **App Android (APK)**: el servidor genera y firma la app de cada asociación (nombre, icono, color y dirección), descargable en `/app`.
- **Copias de seguridad automáticas** programables, verificadas, con rotación y copia cifrada fuera del servidor; restauración desde el panel.
- **Administración** (`/admin`): alta y edición de usuarios y permisos, recargas, **paquetes** (asignación en bloque a los usuarios marcados), ajustes manuales, anulaciones, productos, movimientos con exportación a CSV, **estadísticas** e **informe periódico por email**.

Un usuario puede tener a la vez varios permisos (recargar, vender, administrar) y todos tienen su propio monedero.

## Contenedores, paquetes y caducidad

Cada monedero tiene varios **contenedores**:

| Contenedor | De dónde salen las monedas | Caduca | Traspasable |
|---|---|---|---|
| **Saldo** | Recargas pagadas | **Nunca** | Sí |
| Un contenedor por paquete | Paquetes asignados por la administración (cuota de socio, bono de fiestas, invitaciones…) | Opcional: X días desde la asignación o una fecha fija | Según el paquete |

- Al pagar se gasta **primero lo que caduca antes** y lo pagado al final.
- Al caducar, lo no gastado se da de baja con un movimiento «Caducidad» (se ve en el historial del usuario y en las estadísticas).
- Los paquetes se definen en *Administración → Paquetes* y se asignan en *Usuarios*: marca los usuarios (o «todos los de este filtro») y elige el paquete, o define uno personalizado al momento.
- **Traspasos**: el usuario elige a quién (leyendo su QR de «Recibir» o escribiendo su usuario), cuánto y de qué contenedor. Lo enviado de un paquete llega con la misma caducidad. Se pueden desactivar en *Ajustes*. Un administrador puede anular un traspaso (se deshacen las dos partes).

## Informe por email

En *Administración → Informes*: periodicidad (diaria, semanal o mensual, a la hora elegida), destinatarios y servidor de correo (SMTP). Incluye ingresos (beneficio = euros cobrados en recargas), venta y consumo de monedas, regalo en paquetes, traspasos, caducidades, saldo en circulación, productos más vendidos, recargas por forma de pago y ventas por vendedor. Hay vista previa, envío de prueba («Enviármelo a mí») e historial de envíos.

El envío se lanza solo aprovechando las visitas a la web. Para que sea puntual aunque nadie entre, añade un **cron cada hora** en el hosting con la URL secreta que aparece en esa pantalla (`curl -s https://…/tareas/<token>`) o con `python scripts/tareas.py`.

Las bases de datos de versiones anteriores se **actualizan solas** al arrancar: el saldo que ya tenía cada usuario pasa a su contenedor «Saldo».

## Instalarlo para una asociación

Cada asociación tiene su propia copia (su dominio, sus datos y su imagen).

1. Genera el paquete: `.venv\Scripts\python scripts\empaquetar.py` → `dist/monedero-<versión>.zip`.
2. Súbelo al hosting y descomprímelo. Configúralo como aplicación Python (ver más abajo «Hosting con cPanel») o con Docker.
3. Abre el dominio en el navegador: arranca el **asistente de instalación**:
   1. **Código de instalación**: está en el fichero `instance/codigo_instalacion.txt` del servidor (y en el registro de la aplicación). Así nadie más puede adelantarse a instalarlo aunque la web ya sea pública. El asistente comprueba también Python, permisos, base de datos y https.
   2. **Asociación**: nombre, nombre corto (el que sale bajo el icono del móvil), dominio, color principal, nombre de la moneda y precio.
   3. **Administrador**.
   4. **Listo**: siguientes pasos y enlace al **cartel imprimible con QR** para que los socios instalen la app.

El icono de la app se genera solo con las iniciales y el color de la asociación. Todo se puede cambiar después en *Administración → Ajustes*.

### Logo e icono

En *Administración → Ajustes → Logo e icono* (o ya en el asistente de instalación):

- **Logo** (PNG, JPG, WebP o GIF; máx. 8 MB): aparece en la barra superior, la pantalla de acceso, el cartel con QR y el email del informe. Mejor PNG con fondo transparente.
- **Icono de la app** (pantalla de inicio del móvil, pestaña del navegador): *iniciales* sobre la moneda, *el logo* centrado sobre el color principal o sobre blanco, o *una imagen propia* cuadrada (se recorta al centro).
- Las imágenes se vuelven a guardar como PNG limpio (sin metadatos, máx. 1024 px). El SVG no se admite por seguridad.
- Los móviles que ya tengan la app instalada muestran el icono nuevo al reinstalarla (es una limitación de Android/iOS).

## Arrancar en local (Windows)

```
iniciar.bat
```

Abre http://localhost:8765. La primera vez arranca el asistente; el código de instalación aparece en la ventana negra.

Datos de ejemplo (solo con la base de datos vacía): `.venv\Scripts\python scripts\demo.py` (usuarios `admin`, `caja`, `barra`, `ana`…, contraseña `demo1234`).

Tests: `.venv\Scripts\python -m pytest`

## Usarlo desde los móviles: hace falta HTTPS

Los navegadores **solo dejan usar la cámara y solo dejan instalar la app si la web va por https**. Con `http://192.168.x.x:8765` se puede ver el saldo y el QR, pero no leer códigos ni instalar.

**Prueba rápida** (sin servidor propio), con [Cloudflare Tunnel](https://developers.cloudflare.com/cloudflare-one/connections/connect-networks/do-more-with-tunnels/trycloudflare/):

```
cloudflared tunnel --url http://localhost:8765
```

Te da una dirección `https://…trycloudflare.com` temporal que ya funciona en cualquier móvil. Arranca la app con `set PROXY_COUNT=1` antes de `iniciar.bat`.

**Producción** con Docker y certificado automático (Let's Encrypt): ver `docker-compose.yml`.

```
DOMINIO=monedero.tudominio.es SECRET_KEY=una-clave-larga-y-secreta docker compose up -d
```

### Hosting con cPanel y «Setup Python App» (Raiola y similares)

1. Sube la carpeta del proyecto (sin `.venv` ni `instance`) a, por ejemplo, `~/monedero`.
2. cPanel → *Setup Python App* → *Create Application*: Python 3.11 o superior, *Application root* `monedero`, *Application URL* el dominio o subdominio, *Startup file* `passenger_wsgi.py`, *Entry point* `application`.
3. En la misma pantalla, *Environment variables*: `SECRET_KEY` (una clave larga) y `COOKIE_SECURE=1`. Para MySQL, también `DATABASE_URL`.
4. Pulsa *Run Pip Install* con `requirements.txt` (o, por SSH, activa el entorno que indica cPanel y ejecuta `pip install -r requirements.txt`).
5. Activa el certificado SSL del dominio (Let's Encrypt en cPanel) y pulsa *Restart*.

## Instalar la app en el móvil

- **Android (Chrome)**: abrir la web → menú ⋮ → *Instalar aplicación* (o «Instalar la app» en el menú de usuario).
- **iPhone/iPad (Safari)**: botón *Compartir* → *Añadir a pantalla de inicio*.

Se abre a pantalla completa, con su icono, y mantiene la sesión iniciada 60 días.

## Configuración (variables de entorno o fichero `.env`)

| Variable | Por defecto | Para qué |
|---|---|---|
| `SECRET_KEY` | se genera en `instance/secret_key` | Firma sesiones y QR. Si cambia, se cierran las sesiones. |
| `DATABASE_URL` | SQLite en `instance/monedero.db` | Ej. `mysql+pymysql://user:pass@host/monedero?charset=utf8mb4` |
| `QR_TTL` | `120` | Segundos de validez de cada QR de pago. |
| `COOKIE_SECURE` | – | `1` en producción con HTTPS. |
| `PROXY_COUNT` | `0` | `1` si hay un proxy/túnel delante que pone el HTTPS. |

Nombre de la organización, nombre de la moneda y precio en euros por moneda se cambian en *Administración → Ajustes*.

## Seguridad del pago

- El QR contiene un token **firmado** con la clave del servidor (no se puede falsificar), **caduca** a los 2 minutos y es de **un solo uso**: una captura de pantalla no sirve para pagar dos veces.
- El descuento es **atómico** (`UPDATE … WHERE saldo >= importe`): dos cobros simultáneos nunca dejan un monedero en negativo.
- Nadie puede cobrarse ni recargarse a sí mismo (salvo un administrador recargando desde el panel).
- Las anulaciones no borran nada: generan un contramovimiento y el original queda marcado.
- Copia de seguridad: basta con copiar la carpeta `instance/` (base de datos y clave).

## Estructura

```
app/
  models.py         usuarios, movimientos, líneas de venta, productos, ajustes
  wallet.py         lógica del monedero (QR, contenedores, venta, recarga, paquetes, traspasos, caducidad, anulación)
  reports.py        informe por email y tareas programadas
  backups.py        copias de seguridad (crear, verificar, rotar, cifrar, restaurar)
  invitations.py    invitaciones y enlaces para crear o restablecer la contraseña
  importer.py       importación de listados CSV/Excel
  android.py        genera y firma la APK de cada asociación
  mailer.py         envío de correo (SMTP)
  migrations.py     actualización automática de bases de datos antiguas
  stats.py          estadísticas del panel
  blueprints/       auth (acceso), main (app móvil + API), admin (panel)
  templates/        vistas
  static/           CSS, JS (lector QR, gráficas), iconos, service worker, jsQR
scripts/            tareas.py (cron), copia_seguridad.py, demo.py (datos de ejemplo), empaquetar.py (zip para el hosting)
android/            código de la app Android y construir_plantilla.py (genera app/android/plantilla.apk; solo para desarrollo)
tests/
```
