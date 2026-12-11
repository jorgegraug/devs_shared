# Monedero · Manual de instalación

Este manual explica cómo poner en marcha el Monedero para una asociación: en un hosting con cPanel (Raiola y similares), en un servidor propio con Docker o en un ordenador con Windows para probarlo. También cubre el asistente de instalación, el correo (invitaciones e informes), la app Android, las actualizaciones y qué hacer si algo falla.

Otros manuales:
- **[MANUAL.md](MANUAL.md)**: cómo se usa (socios, venta, recarga y administración).
- **[COPIA-Y-RESTAURACION.md](COPIA-Y-RESTAURACION.md)**: copias de seguridad, restauración y cambio de servidor.

---

## 1. Qué necesitas

| Necesitas | Detalle |
|---|---|
| **Un dominio o subdominio** | Por ejemplo `monedero.miasociacion.org`. Es la dirección que usarán los socios. |
| **Certificado SSL (https)** | **Imprescindible.** Sin https los móviles no dejan usar la cámara para leer los QR ni instalar la app. Casi todos los hostings lo dan gratis («Let's Encrypt», «SSL gratuito», «AutoSSL»). |
| **Python 3.10 o superior** en el servidor | En cPanel aparece como «Setup Python App» o «Python». Recomendado 3.11 o superior. |
| Unos 100 MB libres | Para el programa y sus componentes. Los datos ocupan muy poco (unos KB por cada cien movimientos). |
| Opcional: una cuenta de correo | Para enviar el informe periódico por email (ver [punto 6](#6-correo-para-los-informes-e-invitaciones)). |

**No hace falta base de datos aparte.** Por defecto el Monedero guarda todo en un único fichero (SQLite) dentro de su carpeta `instance/`. Si lo prefieres, puede usar MySQL (ver [punto 9](#10-opciones-avanzadas)).

**Cada asociación tiene su propia instalación**, con su dominio, sus datos, su nombre, sus colores y su logo.

### ¿Sirve mi hosting?

| Tipo de hosting | ¿Sirve? |
|---|---|
| Hosting compartido **con «Setup Python App»** en cPanel | ✅ Sí. Es la opción más sencilla ([punto 3](#3-instalación-en-un-hosting-con-cpanel)). |
| Hosting compartido **solo PHP** (sin Python) | ❌ No. Pregunta a tu proveedor si tiene Python o cambia de plan. |
| **VPS o servidor cloud** con Linux | ✅ Sí, con Docker ([punto 4](#4-instalación-en-un-servidor-propio-con-docker)). |
| Un ordenador con Windows | ✅ Para probarlo ([punto 5](#5-instalación-en-un-ordenador-con-windows-para-pruebas)). Para el uso real, mejor un hosting. |

## 2. Preparar el paquete

Si te han dado el fichero **`monedero-<versión>.zip`**, ya lo tienes.

Si tienes el código fuente, genéralo desde la carpeta `monedero` con:

```
.venv\Scripts\python scripts\empaquetar.py
```

Crea `dist\monedero-<versión>.zip`. El paquete no lleva datos ni contraseñas: sirve para cualquier asociación.

## 3. Instalación en un hosting con cPanel

Estos pasos sirven para Raiola Networks y para cualquier hosting con cPanel y «Setup Python App». Los nombres de los menús pueden variar un poco.

### 3.1. Dominio y certificado

1. En cPanel, crea el **subdominio** (por ejemplo `monedero.miasociacion.org`) o usa el dominio principal.
2. Activa el **certificado SSL** para ese dominio (*SSL/TLS Status* → *Run AutoSSL*, o «Let's Encrypt» según el hosting).
3. Comprueba que `https://monedero.miasociacion.org` abre (aunque de momento muestre una página vacía o de error).

### 3.2. Subir los ficheros

1. Abre el **Administrador de archivos** de cPanel.
2. Ve a tu carpeta personal (la que contiene `public_html`, **no dentro** de `public_html`).
3. Sube `monedero-<versión>.zip` y **descomprímelo**. Queda una carpeta `monedero` con `app`, `passenger_wsgi.py`, `requirements.txt`, etc.

> Puedes ponerla en otro sitio, pero fuera de `public_html` es más seguro: así la carpeta de datos nunca queda expuesta.

### 3.3. Crear la aplicación Python

1. cPanel → **Setup Python App** → **Create Application**.
2. Rellena:

   | Campo | Valor |
   |---|---|
   | Python version | 3.11 o superior (la más alta disponible) |
   | Application root | `monedero` (la carpeta que acabas de descomprimir) |
   | Application URL | el dominio o subdominio del monedero |
   | Application startup file | `passenger_wsgi.py` |
   | Application Entry point | `application` |

3. Pulsa **Create**.
4. En la misma pantalla, en *Configuration files*, escribe `requirements.txt`, pulsa **Add** y después **Run Pip Install**. Tarda uno o dos minutos.
5. En *Environment variables* añade:

   | Nombre | Valor | Para qué |
   |---|---|---|
   | `COOKIE_SECURE` | `1` | Las sesiones solo viajan por https. |

   No hace falta definir `SECRET_KEY`: la aplicación genera una clave segura la primera vez y la guarda en `instance/secret_key`.
6. Pulsa **Save** y **Restart**.

Arriba de esa pantalla, cPanel muestra un comando del tipo `source /home/usuario/virtualenv/monedero/3.11/bin/activate && cd /home/usuario/monedero`. **Apúntalo**: sirve para el cron y para los comandos de mantenimiento.

### 3.4. Asistente de instalación

Abre `https://monedero.miasociacion.org`. Aparece el asistente ([punto 7](#8-el-asistente-de-instalación)).

### 3.5. Tareas programadas (cron)

Las **copias de seguridad automáticas**, el envío de las **invitaciones** pendientes, las caducidades y el informe por email se ejecutan solos aprovechando las visitas. Para que sean puntuales aunque nadie entre (por ejemplo, la copia de las 3:00), añade un cron cada hora:

1. Entra en el panel del monedero → **Informes** → recuadro «¿Cómo se envía solo?». Copia la línea `curl -s https://…/tareas/…`.
2. cPanel → **Trabajos de cron** (*Cron Jobs*) → *Add New Cron Job*:
   - Configuración común: **Una vez por hora** (`0 * * * *`).
   - Comando: la línea copiada, por ejemplo `curl -s https://monedero.miasociacion.org/tareas/AbC123…`.

Si tu hosting no permite `curl`, usa el comando que apuntaste en el paso 3.3, seguido de `&& python scripts/tareas.py`.

> La dirección `/tareas/…` es secreta: quien la tenga puede lanzar las tareas (no puede ver datos ni cambiar nada, pero no la compartas).

## 4. Instalación en un servidor propio con Docker

Para un VPS o servidor cloud con Linux, Docker y Docker Compose. Incluye certificado https automático (Caddy + Let's Encrypt).

1. Apunta el dominio (registro DNS tipo A) a la IP del servidor. Abre los puertos 80 y 443.
2. Copia y descomprime el paquete en el servidor y entra en la carpeta `monedero`.
3. Crea en esa carpeta un fichero `.env` con el dominio y una clave secreta:

   ```
   DOMINIO=monedero.miasociacion.org
   SECRET_KEY=pon-aqui-un-texto-largo-y-aleatorio
   ```

   Para la clave vale el resultado de `openssl rand -hex 32`. **No la pierdas ni la cambies**: si cambia, se cierran las sesiones y caducan los QR.
4. Arranca: `docker compose up -d`
5. Consulta el código de instalación: `docker compose logs app | grep -i "código"`.
6. Abre `https://monedero.miasociacion.org` y sigue el asistente ([punto 7](#8-el-asistente-de-instalación)).
7. Cron cada hora (`crontab -e`):

   ```
   0 * * * * cd /ruta/a/monedero && docker compose exec -T app flask --app app tareas
   ```

Los datos se guardan en el volumen de Docker `monedero_data` y las copias de seguridad en `monedero_copias` (en `docker volume ls` aparecen con el nombre de la carpeta delante, p. ej. `monedero_monedero_data`); los certificados, en `caddy_data`. Para una copia fuera del servidor, configura el envío por correo ([COPIA-Y-RESTAURACION.md, punto 3](COPIA-Y-RESTAURACION.md#3-copia-fuera-del-servidor-muy-recomendable)).

## 5. Instalación en un ordenador con Windows (para pruebas)

1. Instala **Python 3.10 o superior** desde [python.org/downloads](https://www.python.org/downloads/). **Marca «Add python.exe to PATH»** durante la instalación.
2. Descomprime el paquete donde quieras (por ejemplo `Documentos\monedero`).
3. Haz doble clic en **`iniciar.bat`**. La primera vez descarga los componentes (necesita internet, uno o dos minutos).
4. Se abre el navegador en `http://localhost:8765`. El **código de instalación** aparece en la ventana negra.
5. Para pararlo, cierra la ventana negra o pulsa `Ctrl+C` en ella.

**Si el puerto 8765 está ocupado** por otro programa, `iniciar.bat` lo avisa. Arranca con otro puerto: `iniciar.bat 9000`.

**Para probarlo con móviles** hace falta https. La forma más rápida es [Cloudflare Tunnel](https://developers.cloudflare.com/cloudflare-one/connections/connect-networks/do-more-with-tunnels/trycloudflare/):

1. Abre una ventana de comandos y escribe `set PROXY_COUNT=1`, y después `iniciar.bat` desde esa misma ventana.
2. En otra ventana: `cloudflared tunnel --url http://localhost:8765`.
3. Usa en los móviles la dirección `https://….trycloudflare.com` que aparece. Cambia cada vez que lo arrancas.

## 6. Correo para los informes e invitaciones

El Monedero usa el correo para:
- las **invitaciones** a los socios (enlace para crear su contraseña e instrucciones para instalar la app),
- «**¿Has olvidado tu contraseña?**»,
- el **informe periódico**,
- la **copia de seguridad cifrada** fuera del servidor y los **avisos** si una copia falla.

Sin correo configurado todo lo demás funciona, pero las invitaciones quedan en cola (y puedes copiar el enlace de cada persona desde su ficha para enviárselo por otro medio). Necesita una cuenta de correo desde la que enviar:

1. En cPanel → **Cuentas de correo**, crea una cuenta solo para esto, por ejemplo `monedero@miasociacion.org`. **Usa una cuenta dedicada**: su contraseña se guarda en la base de datos del monedero.
2. En cPanel → *Cuentas de correo* → *Connect Devices* (o «Configurar cliente») encontrarás el **servidor de salida (SMTP)**, el puerto y el tipo de seguridad.
3. En el panel del monedero → **Informes** → *Servidor de correo (SMTP)*:

   | Campo | Valor habitual |
   |---|---|
   | Servidor | `mail.miasociacion.org` (el que indique el hosting) |
   | Puerto y seguridad | `465` con **SSL/TLS**, o `587` con **STARTTLS** |
   | Usuario | la dirección completa, `monedero@miasociacion.org` |
   | Contraseña | la de esa cuenta |
   | Remitente | la misma dirección |

4. Guarda y pulsa **«Enviármelo a mí»** (tu usuario de administrador necesita un email: *Usuarios* → tu ficha → *Editar*). Si falla, el motivo aparece en *Envíos recientes*.

Con Gmail o Microsoft 365 hay que crear una «contraseña de aplicación» en la cuenta y usar `smtp.gmail.com` / `smtp.office365.com`, puerto 587, STARTTLS.

**Muchas invitaciones de golpe**: los hostings compartidos suelen limitar los correos por hora (a menudo entre 100 y 500). Si importas más personas, las invitaciones que no salgan quedan con error y se pueden reenviar más tarde desde *Usuarios → Pendientes de activar → Enviar invitación a las que no la tienen*.

## 7. La app Android (APK)

No hay que instalar nada: el servidor **genera la app Android de la asociación** la primera vez que alguien la descarga, con su nombre corto, icono, color y dirección, y la firma con una clave propia de esa instalación (`instance/android/firma.pem`). Se descarga desde `https://<dominio>/app` y va enlazada en el correo de invitación.

- Se vuelve a generar sola si cambian el nombre corto, el color, el logo, el icono o la dirección. Para que los socios la vean actualizada, tienen que descargarla e instalarla otra vez (se actualiza sobre la anterior, sin perder la sesión).
- **La clave de firma va en las copias de seguridad. No la borres**: con otra clave, los móviles no pueden actualizar la app y habría que desinstalarla primero.
- Requiere **https** (como la versión web) y Android 7 o superior.
- Al instalarla, Android pide permitir «instalar apps de este origen» y Google Play Protect puede avisar de que no viene de la tienda: es normal en apps que no están en Google Play.

En iPhone no existe un equivalente (Apple no permite instalar apps fuera de la App Store): se instala desde Safari con «Añadir a pantalla de inicio», como se explica en el correo y en la página `/app`.

## 8. El asistente de instalación

Se muestra la primera vez que se abre la web, mientras no exista ningún usuario.

| Paso | Qué pide |
|---|---|
| **1. Acceso** | Comprueba el servidor (Python, permisos, base de datos, https) y pide el **código de instalación**. Está en el fichero `instance/codigo_instalacion.txt` (Administrador de archivos de cPanel o FTP) y en el registro de la aplicación. Así nadie puede adelantarse a instalarlo aunque la web ya sea pública. Tras 8 intentos fallidos se bloquea 10 minutos. |
| **2. Asociación** | Nombre, nombre corto (el que sale bajo el icono del móvil, máx. 24 letras), dirección web, color principal, logo (opcional; puede usarse también como icono), nombre de la moneda («monedas», «fichas», «tickets»…) y su precio en euros. |
| **3. Administrador** | Tu nombre, usuario, email (recomendado: sirve para recuperar la contraseña, recibir pruebas del informe y los avisos de copias) y contraseña (mínimo 8 caracteres). |
| **4. Listo** | Siguientes pasos y enlace al cartel con QR para que los socios instalen la app. |

Cuando termina, el código de instalación se borra y el asistente ya no vuelve a aparecer. Todo lo del paso 2 se puede cambiar después en *Administración → Ajustes*.

## 9. Actualizar a una versión nueva

1. En el panel: *Copias* → **Hacer copia ahora** y **Descargar** ([COPIA-Y-RESTAURACION.md](COPIA-Y-RESTAURACION.md)).
2. Sube el zip nuevo y sustituye **todo menos las carpetas `instance/` y `copias/`** (ahí están los datos, la clave, el logo, la clave de la app Android y las copias).
3. Vuelve a pulsar **Run Pip Install** en «Setup Python App» (la versión 1.4 añade componentes nuevos).
4. Pulsa **Restart** en «Setup Python App» (en Docker: `docker compose up -d --build`; en Windows: cierra la ventana y vuelve a abrir `iniciar.bat`, que instala lo que falte).

La base de datos **se actualiza sola** al arrancar, y antes hace una copia automática de la base antigua (`copias/monedero-copia-…-antes-de-actualizar-….db`). Para que los móviles descarguen la versión nueva de la app basta con que la abran (si algo se ve raro, que cierren la app del todo y la vuelvan a abrir).

## 10. Opciones avanzadas

Se configuran como variables de entorno («Environment variables» en cPanel) o en un fichero `.env` dentro de la carpeta `monedero`.

| Variable | Por defecto | Para qué |
|---|---|---|
| `SECRET_KEY` | se genera en `instance/secret_key` | Firma las sesiones y los QR. Si cambia, se cierran todas las sesiones. |
| `DATABASE_URL` | SQLite en `instance/monedero.db` | Para MySQL: `mysql+pymysql://usuario:clave@localhost/basededatos?charset=utf8mb4` (crea antes la base de datos y el usuario en cPanel → *Bases de datos MySQL*). |
| `COOKIE_SECURE` | – | `1` con https. |
| `PROXY_COUNT` | `0` | `1` si hay un proxy o túnel delante que pone el https (Docker con Caddy, Cloudflare Tunnel). |
| `QR_TTL` | `120` | Segundos de validez de cada QR de pago. |
| `BACKUP_DIR` | `copias` junto a `instance/` | Carpeta de las copias de seguridad (mejor fuera de la carpeta pública de la web). |

## 11. Mantenimiento por línea de comandos

Desde la terminal de cPanel (tras el comando `source … && cd …` del paso 3.3) o, en Windows, desde la carpeta `monedero` con `.venv\Scripts\`:

| Para | Comando |
|---|---|
| Recuperar el acceso de administrador (crea el usuario o le pone contraseña nueva) | `flask --app app crear-admin usuario` |
| Lanzar a mano las tareas (caducidades, invitaciones, copia e informe si tocan) | `flask --app app tareas` |
| Hacer una copia de seguridad | `python scripts/copia_seguridad.py` |

## 12. Si algo falla

| Problema | Solución |
|---|---|
| **La web muestra «Incomplete response» o error 500** al abrirla en cPanel | Falta instalar los componentes: «Setup Python App» → *Run Pip Install* → *Restart*. El detalle del error está en el fichero `stderr.log` de la carpeta `monedero`. |
| **No aparece el asistente, sale «Entrar»** | Ya hay usuarios creados (la instalación está hecha). Si has perdido la contraseña: [punto 10](#11-mantenimiento-por-línea-de-comandos). |
| **No encuentro el código de instalación** | Fichero `instance/codigo_instalacion.txt` dentro de la carpeta `monedero`. Si no existe, reinicia la aplicación (*Restart*) y vuelve a mirar. |
| **El asistente dice «sin https» aunque el certificado está activo** | Si hay un proxy delante (Cloudflare, Caddy), define `PROXY_COUNT=1` y reinicia. Entra siempre con `https://`. |
| **En el móvil no se abre la cámara** | La web debe ir por https y el navegador necesita permiso de cámara (Ajustes del móvil → navegador → Cámara). En iPhone, usar Safari o la app instalada desde Safari. |
| **En Android no aparece «Instalar aplicación»** | Necesita https. Si ya está instalada, no vuelve a ofrecerlo. |
| **El puerto 8765 está ocupado** (Windows) | Otro programa lo usa. `iniciar.bat 9000`. |
| **El informe no llega** | *Informes* → *Envíos recientes* muestra el error. Revisa servidor, puerto, seguridad y contraseña ([punto 6](#6-correo-para-los-informes-e-invitaciones)). Mira también la carpeta de spam. |
| **Las invitaciones no llegan** | En *Usuarios*, filtra «Pendientes de activar»: la ficha de cada persona muestra si la invitación se envió o el error. Revisa el correo ([punto 6](#6-correo-para-los-informes-e-invitaciones)) y la carpeta de spam. Mientras, «Obtener enlace para enviarlo yo» da el enlace para mandarlo por WhatsApp. |
| **«App no instalada» al instalar la APK** | Hay una versión instalada firmada con otra clave (por ejemplo, de otra instalación o tras perder `instance/android/`). Desinstala la app del móvil y vuelve a instalarla. |
| **La APK no se descarga (error 503)** | Revisa `stderr.log`. Suele ser que falta *Run Pip Install* tras actualizar (componente `cryptography`). |
| **Aviso «La última copia de seguridad…» en Estadísticas** | Las copias no se están haciendo: mira el motivo en *Copias → Historial* y prueba **Hacer copia ahora**. Si no hay visitas de madrugada, añade el cron ([punto 3.5](#35-tareas-programadas-cron)). |
| **El informe llega tarde o no se envía en su hora** | Falta el cron ([punto 3.5](#35-tareas-programadas-cron)). Sin él, se envía con la primera visita a la web después de la hora. |
| **El icono de la app no cambia en los móviles** | Android e iOS guardan el icono al instalar la app: hay que borrarla de la pantalla de inicio y volver a instalarla. |
