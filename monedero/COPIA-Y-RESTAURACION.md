# Monedero · Copias de seguridad y restauración

Este manual explica cómo protege el Monedero los datos, cómo programar las copias automáticas, cómo tener una copia fuera del servidor, cómo restaurar y cómo llevar el Monedero a otro servidor.

Otros manuales: [INSTALACION.md](INSTALACION.md) · [MANUAL.md](MANUAL.md)

---

## 1. Resumen: qué hace el Monedero solo

Sin configurar nada, desde la instalación:

- Hace una **copia de seguridad cada día a las 3:00**.
- Las conserva con **rotación**: todas las de los últimos 14 días, la más reciente de cada semana (8 semanas) y la de cada mes (12 meses). Las 3 últimas no se borran nunca.
- **Comprueba cada copia** al hacerla: la integridad de la base de datos y la huella SHA-256 de cada fichero.
- Hace una copia automática **antes de cada actualización** del programa y **antes de cada restauración**.
- **Avisa por correo** a la administración si una copia falla (si el correo está configurado). En el panel de Estadísticas aparece un aviso si hace demasiado que no hay una copia correcta.

Lo único que conviene añadir es la **copia fuera del servidor** ([punto 3](#3-copia-fuera-del-servidor-muy-recomendable)): si el servidor se estropea o se pierde, las copias guardadas en él se pierden también.

Todo se gestiona en **Administración → Copias**.

## 2. Qué lleva cada copia

Cada copia es un fichero `monedero-copia-AAAAMMDD-HHMMSS-<tipo>.zip` en la carpeta **`copias`** (junto a la carpeta del programa, fuera de la web):

| Contenido | Qué es |
|---|---|
| `monedero.db` | La base de datos completa: usuarios, saldos, contenedores, movimientos, paquetes, productos, ajustes… Se toma con el método de copia segura de SQLite, así que es coherente **aunque se esté cobrando en ese momento**. |
| `datos.json` | Las mismas tablas en formato de texto. Sirve si usas MySQL y para consultar los datos sin el programa. |
| `secret_key` | La clave que firma sesiones y QR. |
| `branding/` | El logo y la imagen de icono subidos. |
| `android/` | La **clave de firma de la app Android**. Sin ella, los móviles no podrían actualizar la app: habría que desinstalarla e instalar la nueva. |
| `manifiesto.json` | Versión, fecha, número de filas de cada tabla y huella de cada fichero (para verificarla). |

**Las copias contienen datos personales** (nombres, emails, teléfonos, movimientos) y contraseñas de configuración. Trátalas como un documento confidencial.

## 3. Copia fuera del servidor (muy recomendable)

En *Administración → Copias → Copia fuera del servidor*:

1. **Enviar cada copia a**: una dirección de correo que **no esté en el mismo servidor** (por ejemplo, una cuenta de Gmail u Outlook de la tesorería).
2. **Contraseña de cifrado** (mínimo 12 caracteres), dos veces.
3. **Guardar**.

A partir de entonces, cada copia se envía además por correo **cifrada con AES-256** (fichero `.zip.cifrado`). Sin la contraseña nadie puede abrirla, ni siquiera quien tenga acceso a ese correo.

⚠ **Apunta la contraseña de cifrado en un lugar seguro, fuera del servidor y fuera de ese correo** (por ejemplo, en un gestor de contraseñas o en papel en la caja fuerte). Sin ella, las copias enviadas no sirven de nada. Si la cambias, las copias anteriores siguen necesitando la antigua.

Necesita el correo de salida configurado ([INSTALACION.md, punto 6](INSTALACION.md#6-correo-para-los-informes-e-invitaciones)). Las copias de más de 20 MB no se envían por correo (lo indica el historial); en ese caso descárgalas a mano de vez en cuando ([punto 5](#5-descargar-una-copia)).

## 4. Programar las copias

En *Administración → Copias → Programación*:

| Opción | Valores |
|---|---|
| Frecuencia | **Cada 6 horas**, **cada 12 horas**, **diaria** o **semanal** (con el día). |
| Hora | La hora de la copia diaria o semanal, o la de referencia para las de cada 6 o 12 horas (por ejemplo, con «cada 6 horas» y las 3:00 se hacen a las 3, 9, 15 y 21). |
| Conservar todas las copias de los últimos (días) | Por defecto 14. Además se guarda una por semana (8 semanas) y una por mes (12 meses). |
| Avisar si una copia falla | Correo a los destinatarios de los informes y a los administradores con email. |

**Recomendación**: diaria si hay actividad todos los días; **cada 6 horas** durante unas fiestas o jornadas con mucho movimiento.

Las copias se lanzan solas aprovechando las visitas a la web. Para que salgan a su hora aunque nadie entre (por ejemplo, de madrugada), configura el **cron** de [INSTALACION.md, punto 3.5](INSTALACION.md#35-tareas-programadas-cron): la misma tarea hace las copias, envía las invitaciones pendientes y los informes.

**Hacer copia ahora** hace una copia en el momento (y la envía fuera si está configurado). Úsalo antes de cualquier cambio importante.

## 5. Descargar una copia

En *Copias guardadas*, **Descargar** baja el `.zip` a tu ordenador. **Verificar** vuelve a comprobar una copia (integridad y huellas) y muestra cuántos usuarios y movimientos contiene.

Descargar una copia de vez en cuando (por ejemplo, una vez al mes, a un disco o a la nube de la asociación) es una buena costumbre aunque tengas la copia por correo.

## 6. Restaurar una copia

Restaurar **sustituye todos los datos actuales** por los de la copia: se pierde lo ocurrido después de la copia. Antes de restaurar, el Monedero hace automáticamente una copia del estado actual («antes de restaurar»), por si hay que volver atrás.

Desde *Administración → Copias → Restaurar una copia*:

1. Elige una **copia guardada** del listado, **o sube un fichero** (`.zip`, o `.zip.cifrado` de los que llegan por correo).
2. Si es una copia cifrada, escribe la **contraseña de cifrado** (si la dejas vacía se usa la guardada en el panel).
3. Escribe **tu contraseña de administrador** y la palabra **RESTAURAR**.
4. Pulsa **Restaurar**. Al terminar tendrás que volver a entrar.

Antes de tocar nada se verifica la copia completa: si está dañada o la contraseña no es correcta, no se cambia nada.

Si la copia es de una **versión anterior** del Monedero, se actualiza sola. Si trae **otra clave secreta** (por ejemplo, de otro servidor), la aplicación se reinicia y todos tendrán que volver a entrar.

### Si no se puede entrar al panel

Si el problema es que la web no arranca, restaura a mano:

1. Para la aplicación (cPanel: «Setup Python App» → **Stop App**; Windows: cierra la ventana de `iniciar.bat`; Docker: `docker compose stop app`).
2. Descomprime la copia. Si es `.zip.cifrado`, primero hay que descifrarla con el programa (en otro equipo con el Monedero: *Copias → Restaurar* lo hace solo).
3. Copia `monedero.db`, `secret_key` y las carpetas `branding/` y `android/` dentro de `monedero/instance/`, sustituyendo las existentes.
   - Docker: `docker compose cp ./instance/. app:/app/instance/` y después `docker compose run --rm -u root app chown -R appuser /app/instance`.
4. Arranca de nuevo.

También están las copias previas a cada actualización (`monedero-copia-…-antes-de-actualizar-….db` en la carpeta `copias`): son la base de datos tal cual; para usarlas, renómbrala a `monedero.db` y ponla en `instance/` con la aplicación parada.

## 7. Llevar el Monedero a otro servidor o hosting

1. En el servidor antiguo: **Hacer copia ahora** y **Descargar** esa copia.
2. En el nuevo: instala el Monedero ([INSTALACION.md](INSTALACION.md)) y completa el asistente con datos provisionales (luego se sustituyen).
3. *Copias → Restaurar una copia* → **sube el fichero** descargado. Al terminar, entra con tu usuario de siempre.
4. Si cambia el **dominio**: *Ajustes → Dirección web*, vuelve a imprimir el **cartel** y avisa a los socios: la app Android se regenera con la nueva dirección (tienen que instalarla de nuevo; como la clave de firma viaja en la copia, se actualiza sobre la anterior).
5. Crea el **cron** en el nuevo hosting (la dirección secreta está en *Informes*) y revisa el **correo**.
6. Cuando todo funcione, apaga la aplicación del servidor antiguo para que nadie siga pagando allí.

## 8. Copias desde la línea de comandos (opcional)

```
python scripts/copia_seguridad.py              # copia + verificación + rotación + envío externo
python scripts/copia_seguridad.py --sin-envio  # sin enviarla por correo
```

Hace lo mismo que **Hacer copia ahora**. No suele hacer falta: las copias automáticas se programan en el panel.

## 9. Volver a empezar desde cero

Para borrar todos los datos y que vuelva a aparecer el asistente de instalación (por ejemplo, tras unas pruebas):

1. **Hacer copia ahora** por si acaso, y para la aplicación.
2. Borra (o renombra) `instance/monedero.db`. Para quitar también el logo, borra `instance/branding/`.
3. Arranca. Aparece el asistente con un código de instalación nuevo en `instance/codigo_instalacion.txt`.

Si vas a seguir usando la app Android ya instalada en los móviles, **no borres** `instance/android/` (la clave de firma).

## 10. Si usas MySQL

Las copias automáticas incluyen `datos.json` con todas las tablas, y la restauración desde el panel lo carga en MySQL. Aun así, conviene tener también la copia propia de MySQL:

- **cPanel** → **phpMyAdmin** → la base de datos → **Exportar** → SQL. Para restaurar: **Importar** ese fichero en la base vacía.
- **Terminal**: `mysqldump -u usuario -p basededatos > monedero.sql`.

La mayoría de hostings hacen además copias diarias de las bases de datos MySQL.
