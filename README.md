# Checkpoint

La aplicación guarda los videojuegos y las cuentas de acceso en Oracle Database.

## Conexión con Oracle FreeSQL en Windows

1. Inicia sesión en [Oracle FreeSQL](https://freesql.com) y crea o abre tu esquema personal. El esquema de ejemplo `HR` no es tu esquema de la aplicación.
2. Busca los datos de conexión SQL*Net de tu esquema. Necesitas el usuario y contraseña de base de datos, host, puerto y nombre de servicio. No uses `localhost` ni la contraseña de tu cuenta de Oracle.com.
3. En esta carpeta, crea `.env` con `Copy-Item .env.example .env`. Sustituye `ORACLE_USER`, `ORACLE_PASSWORD`, `ORACLE_HOST`, `ORACLE_PORT` y `ORACLE_SERVICE` con los datos que te dio FreeSQL. Configura `ORACLE_PROTOCOL` como `tcps` si FreeSQL indica TCPS; de lo contrario, usa el protocolo indicado por sus datos.
4. No compartas ni subas `.env`. Instala dependencias y prueba la conexión:

   ```powershell
   python -m pip install -r requirements.txt
   python conexion_oracle.py
   ```

   Si muestra “Conexión exitosa”, inicia la aplicación:

   ```powershell
   python app.py
   ```

5. Abre `http://127.0.0.1:5000/admin` e inicia sesión con una de las cuentas configuradas (`ADMIN_USERNAME` / `ADMIN_PASSWORD` en `.env`).

La aplicación crea las tablas `GAMES`, `USERS`, `REVIEWS` y `PURCHASES` al iniciar. Si `GAMES` está vacía, agrega los juegos de ejemplo.

## Publicar en Render

1. Sube el proyecto a un repositorio de GitHub. Incluye los archivos de la aplicación, pero no agregues `.env` ni publiques credenciales. Si el repositorio contiene más carpetas, configura en Render **Root Directory** como `OneDrive/Escritorio/oracle` (o la ruta relativa donde estén `app.py` y `render.yaml`).
2. En Render, crea un **Blueprint** y conecta el repositorio. Render detectará `render.yaml`, instalará dependencias y arrancará con Gunicorn. `wsgi.py` inicializa las tablas de Oracle al iniciar; si Oracle falla, el servicio no se publica como si estuviera funcionando.
3. Cuando Render solicite las variables marcadas como secretas, agrega los valores de Oracle FreeSQL y las cuentas configuradas: `ORACLE_USER`, `ORACLE_PASSWORD`, `ORACLE_HOST`, `ORACLE_PORT`, `ORACLE_SERVICE`, `ORACLE_PROTOCOL`, `ADMIN_USERNAME`, `ADMIN_PASSWORD`, `USER_USERNAME` y `USER_PASSWORD`. Render genera `SECRET_KEY` automáticamente y activa cookies seguras para HTTPS. No uses aquí los valores de ejemplo de `.env.example`.
4. Espera a que termine el despliegue y abre la URL `https://...onrender.com` que Render muestra en el servicio.

El proveedor debe permitir conexiones salientes al host, puerto y servicio de FreeSQL. Si el despliegue falla al inicializar Oracle, revisa los logs de Render y confirma con FreeSQL que permite conexiones desde ese proveedor. La compra sigue siendo una simulación: no se realizan cobros reales.

## Cuentas y permisos

- `ADMIN_USERNAME` / `ADMIN_PASSWORD`: puede agregar, editar y eliminar juegos.
- `USER_USERNAME` / `USER_PASSWORD`: puede consultar juegos, dejar reseñas y probar compras simuladas, pero no modificar juegos ni precios.

Las contraseñas de configuración deben tener al menos 12 caracteres. Las cuentas configuradas se crean o actualizan al iniciar la aplicación; sus contraseñas se guardan como hashes. La página principal permite iniciar sesión o crear una cuenta. El registro guarda el usuario nuevo en Oracle con rol `user` y un hash de la contraseña. Los nombres de usuario admiten letras, números, punto, guion y guion bajo (3 a 30 caracteres); las contraseñas deben tener entre 12 y 128 caracteres. Si Oracle no está disponible, el registro se rechaza y no crea una cuenta temporal.

En la página principal, selecciona un juego para ver su precio y reseñas. La cuenta de usuario puede enviar o actualizar una reseña y realizar una compra de demostración; no se realiza ningún cobro. Con Oracle conectado, cada compra se guarda en `PURCHASES` con el juego, usuario, importe, método de pago y fecha. Si Oracle no está disponible, la compra se rechaza para no mostrar como guardada una operación que no se registró. Los datos ficticios de tarjeta no se envían ni se guardan. La cuenta de administrador puede modificar el precio desde `/admin`. Los precios se expresan en MXN.

Al agregar o editar un juego, el administrador puede pegar un enlace de YouTube opcional para mostrar su video en los detalles. La aplicación valida el enlace y actualiza automáticamente la tabla `GAMES` si aún no tiene la columna de video.

Al iniciar sesión desde `/admin` con una cuenta de usuario, la aplicación te lleva a la tienda para usar esas funciones. La cuenta de administrador permanece en el panel de administración.

Configura `ORACLE_HOST`, `ORACLE_PORT`, `ORACLE_SERVICE`, `ORACLE_USER` y `ORACLE_PASSWORD` en `.env`. No pongas credenciales reales en archivos versionados.

Para validar roles y operaciones de escritura sin modificar la base real, ejecuta `python -m unittest`.

Para consultar las compras registradas, conecta Oracle como el dueño de la aplicación y ejecuta:

```sql
SELECT id, game_id, username, amount_cents, payment_method, created_at
FROM purchases
ORDER BY id DESC;
```
