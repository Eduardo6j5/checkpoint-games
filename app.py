import os
import secrets
import copy
import re
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from functools import wraps
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from dotenv import load_dotenv
from flask import Flask, current_app, jsonify, request, send_from_directory, session
import oracledb
from werkzeug.security import check_password_hash, generate_password_hash

from conexion_oracle import conectar_oracle


BASE_DIR = Path(__file__).resolve().parent
GENRES = {"Aventura", "Acción", "Estrategia", "Simulación"}
SEED_GAMES = [
    {"title": "Minecraft", "description": "Construye, explora y crea tu propio mundo bloque a bloque.", "genre": "Aventura", "platform": "PC · Consolas · Móvil", "icon": "⛏️"},
    {"title": "Fortnite", "description": "Combates dinámicos, construcción y eventos para jugar en equipo.", "genre": "Acción", "platform": "PC · Consolas · Móvil", "icon": "🎯"},
    {"title": "Grand Theft Auto V", "description": "Recorre una ciudad abierta llena de historias y actividades.", "genre": "Aventura", "platform": "PC · PlayStation · Xbox", "icon": "🚘"},
    {"title": "Roblox", "description": "Descubre experiencias creadas por la comunidad y juega con amigos.", "genre": "Simulación", "platform": "PC · Consolas · Móvil", "icon": "🧱"},
    {"title": "VALORANT", "description": "Un shooter táctico por equipos donde cada ronda cuenta.", "genre": "Acción", "platform": "PC · Consolas", "icon": "⚡"},
    {"title": "League of Legends", "description": "Forma equipo, elige tu campeón y busca la victoria en la Grieta.", "genre": "Estrategia", "platform": "PC", "icon": "🛡️"},
    {"title": "Elden Ring", "description": "Explora las Tierras Intermedias y enfréntate a desafíos épicos.", "genre": "Aventura", "platform": "PC · PlayStation · Xbox", "icon": "🗡️"},
    {"title": "Stardew Valley", "description": "Cuida tu granja, conoce al pueblo y disfruta a tu propio ritmo.", "genre": "Simulación", "platform": "PC · Consolas · Móvil", "icon": "🌱"},
]

load_dotenv(BASE_DIR / ".env")

app = Flask(__name__)
app.secret_key = os.getenv("SECRET_KEY") or secrets.token_bytes(32)
app.config.update(
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Strict",
    SESSION_COOKIE_SECURE=os.getenv("SESSION_COOKIE_SECURE", "false").strip().lower() == "true",
)
app.config["DEMO_MODE"] = False
app.config["DEMO_GAMES"] = copy.deepcopy(SEED_GAMES)
for index, game in enumerate(app.config["DEMO_GAMES"], start=1):
    game["id"] = index
    game["price_cents"] = game.get("price_cents", 0)
app.config["DEMO_REVIEWS"] = {}


def get_database():
    if current_app.config.get("DEMO_MODE"):
        return None
    return conectar_oracle(os.getenv("ORACLE_PASSWORD"))


def require_csrf(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        expected = session.get("csrf_token", "")
        supplied = request.headers.get("X-CSRF-Token", "")
        if not expected or not secrets.compare_digest(expected, supplied):
            return jsonify(error="La sesión del formulario venció. Recarga la página."), 403
        return view(*args, **kwargs)

    return wrapped


def require_admin(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if session.get("user", {}).get("role") != "admin":
            return jsonify(error="Necesitas una cuenta administradora para realizar cambios."), 403
        return view(*args, **kwargs)

    return wrapped


def require_user(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if session.get("user", {}).get("role") != "user":
            return jsonify(error="Inicia sesión con una cuenta de usuario para continuar."), 403
        return view(*args, **kwargs)

    return wrapped


def read_game_payload():
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        return None, "Envía los datos del juego en formato JSON."

    fields = ("title", "description", "genre", "platform", "icon")
    values = {field: payload.get(field) for field in fields}
    if any(not isinstance(value, str) for value in values.values()):
        return None, "Completa todos los campos."
    raw_video_url = payload.get("videoUrl", "")
    if not isinstance(raw_video_url, str):
        return None, "El enlace del video debe ser texto."

    values = {field: value.strip() for field, value in values.items()}
    limits = {"title": 100, "description": 500, "platform": 160, "icon": 16}
    if any(not values[field] for field in fields):
        return None, "Completa todos los campos."
    for field, limit in limits.items():
        if len(values[field]) > limit:
            return None, f"El campo {field} supera el máximo de {limit} caracteres."
    if values["genre"] not in GENRES:
        return None, "Selecciona un género válido."
    try:
        values["video_url"] = normalize_video_url(raw_video_url)
    except ValueError as error:
        return None, str(error)

    raw_price = payload.get("price")
    if isinstance(raw_price, bool):
        return None, "Escribe un precio válido."
    try:
        price = Decimal(str(raw_price))
    except (InvalidOperation, ValueError):
        return None, "Escribe un precio válido."
    if (
        not price.is_finite()
        or price < 0
        or price > Decimal("1000000")
        or price != price.quantize(Decimal("0.01"))
    ):
        return None, "El precio debe estar entre 0 y 1,000,000 MXN, con máximo dos decimales."
    values["price_cents"] = int(price * 100)

    return values, None


def normalize_video_url(value):
    value = value.strip()
    if not value:
        return None

    try:
        parsed = urlparse(value)
    except ValueError as error:
        raise ValueError("Escribe un enlace válido de YouTube.") from error
    if parsed.scheme != "https" or not parsed.hostname:
        raise ValueError("El video debe ser un enlace HTTPS de YouTube.")

    host = parsed.hostname.lower()
    video_id = None
    if host in {"youtube.com", "www.youtube.com", "m.youtube.com"}:
        if parsed.path == "/watch":
            video_id = parse_qs(parsed.query).get("v", [None])[0]
        else:
            match = re.fullmatch(r"/(?:embed|shorts|live)/([A-Za-z0-9_-]{11})/?", parsed.path)
            if match:
                video_id = match.group(1)
    elif host == "youtu.be":
        match = re.fullmatch(r"/([A-Za-z0-9_-]{11})/?", parsed.path)
        if match:
            video_id = match.group(1)

    if not video_id or not re.fullmatch(r"[A-Za-z0-9_-]{11}", video_id):
        raise ValueError("El enlace no contiene un video válido de YouTube.")
    return f"https://www.youtube-nocookie.com/embed/{video_id}"


def serialize_game(game):
    return {
        "id": str(game[0]),
        "title": game[1],
        "description": game[2],
        "genre": game[3],
        "platform": game[4],
        "icon": game[5],
        "priceCents": game[6] or 0,
        "videoUrl": game[7] or "",
    }


def parse_game_id(game_id):
    try:
        value = int(game_id)
    except (TypeError, ValueError):
        return None
    return value if value > 0 else None


def serialize_review(review):
    return {
        "username": review[0],
        "rating": review[1],
        "comment": review[2],
        "createdAt": review[3],
    }


@app.get("/")
def home():
    return send_from_directory(BASE_DIR, "index.html")


@app.get("/admin")
def admin():
    return send_from_directory(BASE_DIR, "admin.html")


@app.get("/api/session")
def get_session_info():
    session.setdefault("csrf_token", secrets.token_urlsafe(32))
    return jsonify(csrfToken=session["csrf_token"], user=session.get("user"))


@app.post("/api/auth/login")
@require_csrf
def login():
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        return jsonify(error="Escribe tu usuario y contraseña."), 400
    username = payload.get("username")
    password = payload.get("password")
    if not isinstance(username, str) or not isinstance(password, str) or not username.strip():
        return jsonify(error="Escribe tu usuario y contraseña."), 400
    username = username.strip()

    if current_app.config.get("DEMO_MODE"):
        demo_accounts = {
            os.getenv("ADMIN_USERNAME", "").strip(): (
                os.getenv("ADMIN_PASSWORD", ""),
                "admin",
            ),
            os.getenv("USER_USERNAME", "").strip(): (
                os.getenv("USER_PASSWORD", ""),
                "user",
            ),
        }
        account = demo_accounts.get(username)
        if not account or not secrets.compare_digest(account[0], password):
            return jsonify(error="Usuario o contraseña incorrectos."), 401
        session.clear()
        session["user"] = {"username": username, "role": account[1]}
        session["csrf_token"] = secrets.token_urlsafe(32)
        return jsonify(user=session["user"], csrfToken=session["csrf_token"])

    database = get_database()
    try:
        cursor = database.cursor()
        cursor.execute(
            "SELECT username, password_hash, role FROM users WHERE LOWER(username) = LOWER(:1)",
            [username],
        )
        user = cursor.fetchone()
        cursor.close()
    finally:
        database.close()
    if not user or not check_password_hash(user[1], password):
        return jsonify(error="Usuario o contraseña incorrectos."), 401

    session.clear()
    session["user"] = {"username": user[0], "role": user[2]}
    session["csrf_token"] = secrets.token_urlsafe(32)
    return jsonify(user=session["user"], csrfToken=session["csrf_token"])


@app.post("/api/auth/register")
@require_csrf
def register():
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        return jsonify(error="Completa el usuario y la contraseña."), 400

    username = payload.get("username")
    password = payload.get("password")
    if not isinstance(username, str) or not isinstance(password, str):
        return jsonify(error="Completa el usuario y la contraseña."), 400

    username = username.strip().lower()
    if not re.fullmatch(r"[a-z0-9_.-]{3,30}", username):
        return jsonify(
            error="El usuario debe tener entre 3 y 30 caracteres: letras, números, punto, guion o guion bajo."
        ), 400
    if not 12 <= len(password) <= 128:
        return jsonify(error="La contraseña debe tener entre 12 y 128 caracteres."), 400
    if current_app.config.get("DEMO_MODE"):
        return jsonify(
            error="Oracle no está disponible. No se creó la cuenta; inténtalo cuando se restablezca la conexión."
        ), 503

    database = get_database()
    try:
        cursor = database.cursor()
        cursor.execute(
            "SELECT id FROM users WHERE LOWER(username) = :1",
            [username],
        )
        if cursor.fetchone() is not None:
            cursor.close()
            return jsonify(error="Ese nombre de usuario ya está registrado."), 409
        cursor.execute(
            "INSERT INTO users (username, password_hash, role) VALUES (:1, :2, 'user')",
            [username, generate_password_hash(password)],
        )
        database.commit()
        cursor.close()
    except oracledb.IntegrityError:
        database.rollback()
        return jsonify(error="Ese nombre de usuario ya está registrado."), 409
    finally:
        database.close()

    session.clear()
    session["user"] = {"username": username, "role": "user"}
    session["csrf_token"] = secrets.token_urlsafe(32)
    return jsonify(user=session["user"], csrfToken=session["csrf_token"]), 201


@app.post("/api/auth/logout")
@require_csrf
def logout():
    session.clear()
    session["csrf_token"] = secrets.token_urlsafe(32)
    return jsonify(csrfToken=session["csrf_token"])


@app.get("/api/games")
def get_games():
    if current_app.config.get("DEMO_MODE"):
        games = []
        for game in current_app.config["DEMO_GAMES"]:
            games.append({
                "id": str(game["id"]),
                "title": game["title"],
                "description": game["description"],
                "genre": game["genre"],
                "platform": game["platform"],
                "icon": game["icon"],
                "priceCents": game["price_cents"],
                "videoUrl": game.get("video_url") or "",
            })
        return jsonify(games)
    database = get_database()
    try:
        cursor = database.cursor()
        cursor.execute(
            "SELECT id, title, description, genre, platform, icon, price_cents, video_url "
            "FROM games ORDER BY id"
        )
        games = cursor.fetchall()
        cursor.close()
    finally:
        database.close()
    return jsonify([serialize_game(game) for game in games])


@app.get("/api/games/<game_id>")
def get_game(game_id):
    object_id = parse_game_id(game_id)
    if object_id is None:
        return jsonify(error="No se encontró ese juego."), 404
    if current_app.config.get("DEMO_MODE"):
        game = next(
            (item for item in current_app.config["DEMO_GAMES"] if item["id"] == object_id),
            None,
        )
        if game is None:
            return jsonify(error="No se encontró ese juego."), 404
        return jsonify({
            "id": str(game["id"]),
            "title": game["title"],
            "description": game["description"],
            "genre": game["genre"],
            "platform": game["platform"],
            "icon": game["icon"],
            "priceCents": game["price_cents"],
            "videoUrl": game.get("video_url") or "",
        })
    database = get_database()
    try:
        cursor = database.cursor()
        cursor.execute(
            "SELECT id, title, description, genre, platform, icon, price_cents, video_url "
            "FROM games WHERE id = :1",
            [object_id],
        )
        game = cursor.fetchone()
        cursor.close()
    finally:
        database.close()
    if game is None:
        return jsonify(error="No se encontró ese juego."), 404
    return jsonify(serialize_game(game))


@app.get("/api/games/<game_id>/reviews")
def get_game_reviews(game_id):
    object_id = parse_game_id(game_id)
    if object_id is None:
        return jsonify(error="No se encontró ese juego."), 404
    if current_app.config.get("DEMO_MODE"):
        reviews = current_app.config["DEMO_REVIEWS"].get(object_id, [])
        return jsonify([
            {
                "username": review["username"],
                "rating": review["rating"],
                "comment": review["comment"],
                "createdAt": review["created_at"],
            }
            for review in reversed(reviews)
        ])
    database = get_database()
    try:
        cursor = database.cursor()
        cursor.execute("SELECT id FROM games WHERE id = :1", [object_id])
        if cursor.fetchone() is None:
            cursor.close()
            database.close()
            return jsonify(error="No se encontró ese juego."), 404
        cursor.execute(
            "SELECT username, rating, review_text, created_at FROM reviews "
            "WHERE game_id = :1 ORDER BY created_at DESC",
            [object_id],
        )
        reviews = cursor.fetchall()
        cursor.close()
    finally:
        database.close()
    return jsonify([serialize_review(review) for review in reviews])


@app.post("/api/games/<game_id>/reviews")
@require_csrf
@require_user
def create_game_review(game_id):
    object_id = parse_game_id(game_id)
    if object_id is None:
        return jsonify(error="No se encontró ese juego."), 404

    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        return jsonify(error="Escribe una calificación y una reseña."), 400
    rating = payload.get("rating")
    comment = payload.get("comment")
    if not isinstance(rating, int) or isinstance(rating, bool) or not 1 <= rating <= 5:
        return jsonify(error="La calificación debe ser un número del 1 al 5."), 400
    if not isinstance(comment, str) or not comment.strip() or len(comment.strip()) > 1000:
        return jsonify(error="La reseña debe tener entre 1 y 1,000 caracteres."), 400

    username = session["user"]["username"]
    created_at = datetime.now(timezone.utc).isoformat()
    if current_app.config.get("DEMO_MODE"):
        reviews = current_app.config["DEMO_REVIEWS"].setdefault(object_id, [])
        existing = next(
            (review for review in reviews if review["username"] == username),
            None,
        )
        review = {
            "username": username,
            "rating": rating,
            "comment": comment.strip(),
            "created_at": created_at,
        }
        if existing:
            existing.update(review)
        else:
            reviews.append(review)
        return jsonify(review={
            "username": username,
            "rating": rating,
            "comment": comment.strip(),
            "createdAt": created_at,
        }), 200 if existing else 201
    database = get_database()
    try:
        cursor = database.cursor()
        cursor.execute("SELECT id FROM games WHERE id = :1", [object_id])
        if cursor.fetchone() is None:
            cursor.close()
            return jsonify(error="No se encontró ese juego."), 404
        cursor.execute(
            "SELECT id FROM reviews WHERE game_id = :1 AND username = :2",
            [object_id, username],
        )
        existing = cursor.fetchone() is not None
        cursor.execute(
            "MERGE INTO reviews r USING (SELECT :1 game_id, :2 username FROM dual) d "
            "ON (r.game_id = d.game_id AND r.username = d.username) "
            "WHEN MATCHED THEN UPDATE SET r.rating = :3, r.review_text = :4, r.created_at = :5 "
            "WHEN NOT MATCHED THEN INSERT (game_id, username, rating, review_text, created_at) "
            "VALUES (:1, :2, :3, :4, :5)",
            [
                object_id, username, rating, comment.strip(), created_at,
                object_id, username, rating, comment.strip(), created_at,
            ],
        )
        database.commit()
        cursor.close()
    finally:
        database.close()
    review = (username, rating, comment.strip(), created_at)
    return jsonify(review=serialize_review(review)), 200 if existing else 201


@app.post("/api/games/<game_id>/purchase")
@require_csrf
@require_user
def simulate_game_purchase(game_id):
    object_id = parse_game_id(game_id)
    if object_id is None:
        return jsonify(error="No se encontró ese juego."), 404
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        return jsonify(error="Selecciona un método de pago."), 400
    payment_method = payload.get("paymentMethod")
    if payment_method not in {"Tarjeta", "PayPal", "Efectivo"}:
        return jsonify(error="Selecciona un método de pago válido."), 400
    if current_app.config.get("DEMO_MODE"):
        return jsonify(
            error=(
                "Oracle no está disponible. No se registró la compra; "
                "revisa la conexión e inténtalo de nuevo."
            )
        ), 503
    database = get_database()
    try:
        cursor = database.cursor()
        cursor.execute(
            "SELECT title, price_cents FROM games WHERE id = :1",
            [object_id],
        )
        game = cursor.fetchone()
        if game is None:
            cursor.close()
            return jsonify(error="No se encontró ese juego."), 404
        receipt_id = cursor.var(int)
        created_at = datetime.now(timezone.utc).isoformat()
        cursor.execute(
            "INSERT INTO purchases (game_id, username, amount_cents, payment_method, created_at) "
            "VALUES (:1, :2, :3, :4, :5) RETURNING id INTO :6",
            [object_id, session["user"]["username"], game[1] or 0,
             payment_method, created_at, receipt_id],
        )
        database.commit()
        receipt = receipt_id.getvalue()[0]
        cursor.close()
    finally:
        database.close()
    return jsonify(
        message="Compra completada.",
        receiptId=f"CP-{receipt:08d}",
        amountCents=game[1] or 0,
        gameTitle=game[0],
        paymentMethod=payment_method,
    )


@app.post("/api/games")
@require_csrf
@require_admin
def create_game():
    values, error = read_game_payload()
    if error:
        return jsonify(error=error), 400
    if current_app.config.get("DEMO_MODE"):
        inserted_id = max((game["id"] for game in current_app.config["DEMO_GAMES"]), default=0) + 1
        game = {
            "id": inserted_id,
            "title": values["title"],
            "description": values["description"],
            "genre": values["genre"],
            "platform": values["platform"],
            "icon": values["icon"],
            "price_cents": values["price_cents"],
            "video_url": values["video_url"],
        }
        current_app.config["DEMO_GAMES"].append(game)
        return jsonify(id=str(inserted_id)), 201
    database = get_database()
    try:
        cursor = database.cursor()
        game_id = cursor.var(int)
        cursor.execute(
            "INSERT INTO games (title, description, genre, platform, icon, price_cents, video_url) "
            "VALUES (:1, :2, :3, :4, :5, :6, :7) RETURNING id INTO :8",
            [values["title"], values["description"], values["genre"], values["platform"],
             values["icon"], values["price_cents"], values["video_url"], game_id],
        )
        database.commit()
        inserted_id = game_id.getvalue()[0]
        cursor.close()
    finally:
        database.close()
    return jsonify(id=str(inserted_id)), 201


@app.put("/api/games/<game_id>")
@require_csrf
@require_admin
def update_game(game_id):
    object_id = parse_game_id(game_id)
    if object_id is None:
        return jsonify(error="No se encontró ese juego."), 404
    values, error = read_game_payload()
    if error:
        return jsonify(error=error), 400
    if current_app.config.get("DEMO_MODE"):
        game = next(
            (item for item in current_app.config["DEMO_GAMES"] if item["id"] == object_id),
            None,
        )
        if game is None:
            return jsonify(error="No se encontró ese juego."), 404
        game.update({
            "title": values["title"],
            "description": values["description"],
            "genre": values["genre"],
            "platform": values["platform"],
            "icon": values["icon"],
            "price_cents": values["price_cents"],
            "video_url": values["video_url"],
        })
        return jsonify(ok=True)
    database = get_database()
    try:
        cursor = database.cursor()
        cursor.execute(
            "UPDATE games SET title=:1, description=:2, genre=:3, platform=:4, "
            "icon=:5, price_cents=:6, video_url=:7 WHERE id=:8",
            [values["title"], values["description"], values["genre"], values["platform"],
             values["icon"], values["price_cents"], values["video_url"], object_id],
        )
        matched = cursor.rowcount
        database.commit()
        cursor.close()
    finally:
        database.close()
    if matched == 0:
        return jsonify(error="No se encontró ese juego."), 404
    return jsonify(ok=True)


@app.delete("/api/games/<game_id>")
@require_csrf
@require_admin
def delete_game(game_id):
    object_id = parse_game_id(game_id)
    if object_id is None:
        return jsonify(error="No se encontró ese juego."), 404
    if current_app.config.get("DEMO_MODE"):
        games = current_app.config["DEMO_GAMES"]
        game = next((item for item in games if item["id"] == object_id), None)
        if game is None:
            return jsonify(error="No se encontró ese juego."), 404
        games.remove(game)
        return jsonify(ok=True)
    database = get_database()
    try:
        cursor = database.cursor()
        cursor.execute("DELETE FROM games WHERE id=:1", [object_id])
        deleted = cursor.rowcount
        database.commit()
        cursor.close()
    finally:
        database.close()
    if deleted == 0:
        return jsonify(error="No se encontró ese juego."), 404
    return jsonify(ok=True)


def initialize_database():
    admin_username = os.getenv("ADMIN_USERNAME", "").strip()
    admin_password = os.getenv("ADMIN_PASSWORD", "")
    user_username = os.getenv("USER_USERNAME", "").strip()
    user_password = os.getenv("USER_PASSWORD", "")

    if not all((admin_username, admin_password, user_username, user_password)):
        raise RuntimeError(
            "Configura ADMIN_USERNAME, ADMIN_PASSWORD, USER_USERNAME y USER_PASSWORD en .env."
        )
    if admin_username == user_username:
        raise RuntimeError("El usuario administrador y el usuario normal deben ser diferentes.")
    if admin_password == user_password:
        raise RuntimeError("Usa contraseñas diferentes para las dos cuentas.")
    if len(admin_password) < 12 or len(user_password) < 12:
        raise RuntimeError("Las contraseñas de las cuentas deben tener al menos 12 caracteres.")

    database = conectar_oracle(os.getenv("ORACLE_PASSWORD"))
    cursor = database.cursor()

    cursor.execute("SELECT table_name FROM user_tables")
    existing = {row[0].lower() for row in cursor.fetchall()}
    if "users" not in existing:
        cursor.execute(
            "CREATE TABLE users ("
            "id NUMBER GENERATED BY DEFAULT AS IDENTITY PRIMARY KEY,"
            "username VARCHAR2(100) UNIQUE NOT NULL,"
            "password_hash VARCHAR2(255) NOT NULL,"
            "role VARCHAR2(20) NOT NULL)"
        )
    if "games" not in existing:
        cursor.execute(
            "CREATE TABLE games ("
            "id NUMBER GENERATED BY DEFAULT AS IDENTITY PRIMARY KEY,"
            "title VARCHAR2(100) NOT NULL,"
            "description VARCHAR2(500) NOT NULL,"
            "genre VARCHAR2(30) NOT NULL,"
            "platform VARCHAR2(160) NOT NULL,"
            "icon VARCHAR2(16) NOT NULL,"
            "price_cents NUMBER DEFAULT 0 NOT NULL,"
            "video_url VARCHAR2(500))"
        )
    cursor.execute(
        "SELECT COUNT(*) FROM user_tab_columns "
        "WHERE table_name = 'GAMES' AND column_name = 'VIDEO_URL'"
    )
    if cursor.fetchone()[0] == 0:
        cursor.execute("ALTER TABLE games ADD (video_url VARCHAR2(500))")
    if "reviews" not in existing:
        cursor.execute(
            "CREATE TABLE reviews ("
            "id NUMBER GENERATED BY DEFAULT AS IDENTITY PRIMARY KEY,"
            "game_id NUMBER NOT NULL,"
            "username VARCHAR2(100) NOT NULL,"
            "rating NUMBER NOT NULL,"
            "review_text VARCHAR2(1000) NOT NULL,"
            "created_at VARCHAR2(40) NOT NULL,"
            "CONSTRAINT reviews_game_fk FOREIGN KEY (game_id) REFERENCES games(id) ON DELETE CASCADE,"
            "CONSTRAINT reviews_unique UNIQUE (game_id, username))"
        )
    cursor.execute(
        "SELECT column_name FROM user_tab_columns "
        "WHERE table_name = 'REVIEWS'"
    )
    review_columns = {row[0].lower() for row in cursor.fetchall()}
    if "comment" in review_columns and "review_text" not in review_columns:
        cursor.execute(
            'ALTER TABLE reviews RENAME COLUMN "COMMENT" TO review_text'
        )
    if "purchases" not in existing:
        cursor.execute(
            "CREATE TABLE purchases ("
            "id NUMBER GENERATED BY DEFAULT AS IDENTITY PRIMARY KEY,"
            "game_id NUMBER NOT NULL,"
            "username VARCHAR2(100) NOT NULL,"
            "amount_cents NUMBER DEFAULT 0 NOT NULL,"
            "payment_method VARCHAR2(20) NOT NULL,"
            "created_at VARCHAR2(40) NOT NULL,"
            "CONSTRAINT purchases_game_fk FOREIGN KEY (game_id) REFERENCES games(id) ON DELETE CASCADE)"
        )

    for username, password, role in (
        (admin_username, admin_password, "admin"),
        (user_username, user_password, "user"),
    ):
        password_hash = generate_password_hash(password)
        cursor.execute(
            "MERGE INTO users u USING (SELECT :1 username FROM dual) d "
            "ON (u.username = d.username) "
            "WHEN MATCHED THEN UPDATE SET u.password_hash=:2, u.role=:3 "
            "WHEN NOT MATCHED THEN INSERT (username, password_hash, role) "
            "VALUES (:1, :2, :3)",
            [
                username, password_hash, role,
                username, password_hash, role,
            ],
        )

    cursor.execute("SELECT COUNT(*) FROM games")
    if cursor.fetchone()[0] == 0:
        for game in SEED_GAMES:
            cursor.execute(
                "INSERT INTO games (title, description, genre, platform, icon, price_cents) "
                "VALUES (:1, :2, :3, :4, :5, 0)",
                [game["title"], game["description"], game["genre"], game["platform"], game["icon"]],
            )

    database.commit()
    cursor.close()
    database.close()


@app.errorhandler(oracledb.Error)
def handle_database_error(error):
    current_app.logger.error("Error en una operación de Oracle: %s", error)
    return jsonify(error="No se pudo completar la operación en Oracle."), 503


if __name__ == "__main__":
    try:
        initialize_database()
    except (oracledb.Error, RuntimeError, ValueError) as error:
        app.config["DEMO_MODE"] = True
        print(
            f"Oracle no disponible; iniciando modo demostración: {error}",
            flush=True,
        )
    print("Servidor local en http://127.0.0.1:5000", flush=True)
    app.run(host="127.0.0.1", port=5000, debug=False)
