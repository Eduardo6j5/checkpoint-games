
import getpass
import os
import oracledb
from dotenv import load_dotenv

load_dotenv()

# Obtener las credenciales desde las variables
# de entorno de Windows.
usuario = os.getenv("ORACLE_USER")
host = os.getenv("ORACLE_HOST")
puerto = os.getenv("ORACLE_PORT")
servicio = os.getenv("ORACLE_SERVICE")

def conectar_oracle(contrasena=None):

    if not all([usuario, host, puerto, servicio]):
        raise ValueError(
            "Faltan datos de conexión de Oracle."
        )

    protocolo = os.getenv(
        "ORACLE_PROTOCOL",
        "tcps" if puerto == "2484" else "tcp"
    ).strip().lower()
    if protocolo not in ("tcp", "tcps"):
        raise ValueError(
            "ORACLE_PROTOCOL debe ser 'tcp' o 'tcps'."
        )

    cadena = f"{protocolo}://{host}:{puerto}/{servicio}"

    password = contrasena or os.getenv("ORACLE_PASSWORD")
    if not password:
        raise ValueError("Falta ORACLE_PASSWORD.")

    conexion = oracledb.connect(
        user=usuario,
        password=password,
        dsn=cadena
    )

    return conexion


if __name__ == "__main__":

    try:
        print(
            "Ingresa la contraseña de Oracle (no se mostrará al escribir):",
            flush=True
        )
        contrasena = getpass.getpass()
        conexion = conectar_oracle(contrasena)

        cursor = conexion.cursor()

        cursor.execute("""
            SELECT USER, SYSDATE
            FROM DUAL
        """)

        resultado = cursor.fetchone()

        print("¡Conexión exitosa con Oracle FreeSQL!")
        print("Usuario:", resultado[0])
        print("Fecha:", resultado[1])

        cursor.close()
        conexion.close()

    except Exception as error:
        print("Error de conexión:")
        print(error)
        if "DPY-4011" in str(error):
            print(
                "El servidor cerró la conexión. Verifica el host, puerto y "
                "servicio con tu proveedor, que el puerto sea accesible y "
                "que ORACLE_PROTOCOL coincida con el protocolo requerido."
            )
