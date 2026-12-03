import os
import secrets

from flask import Flask, jsonify, redirect, request, session
from flask_login import LoginManager, UserMixin, current_user, login_user, logout_user
from flask_sqlalchemy import SQLAlchemy
from google.auth.transport import requests as grequests
from google.oauth2 import id_token
from werkzeug.security import check_password_hash, generate_password_hash

from rag import get_resp, nearby, recommend

GOOGLE_CLIENT_ID = os.getenv("GOOGLE_CLIENT_ID", "").strip()
MAX_TRIES = 5

app = Flask(__name__, static_folder="public", static_url_path="")
# Configure instance path to a writable directory in serverless environments like Vercel (/tmp)
if os.getenv("VERCEL"):
    app.instance_path = "/tmp"


db_url = os.getenv("DATABASE_URL", "sqlite:///medictn.db")
if db_url.startswith("postgres://"):
    db_url = db_url.replace("postgres://", "postgresql://", 1)

# Set SECRET_KEY in .env (and in Vercel). Without it, sign-ins reset on every restart.
app.config["SECRET_KEY"] = os.getenv("SECRET_KEY") or secrets.token_hex(32)
app.config["SQLALCHEMY_DATABASE_URI"] = db_url
app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
app.config["SESSION_COOKIE_SECURE"] = bool(os.getenv("VERCEL"))

db = SQLAlchemy(app)
login_manager = LoginManager(app)


class User(UserMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    google_id = db.Column(db.String(64), unique=True, nullable=False)
    email = db.Column(db.String(255), nullable=True)
    username = db.Column(db.String(40), unique=True, nullable=False)
    password_hash = db.Column(db.String(255), nullable=False)


@login_manager.user_loader
def load_user(user_id):
    return db.session.get(User, int(user_id))


@login_manager.unauthorized_handler
def unauthorized():
    return jsonify(error="Please sign in first."), 401


# Sign-in needs a real database. On Vercel the local SQLite file is read-only, so
# sign-in switches off there (the app then works without it) unless DATABASE_URL
# points to a hosted database.
ACCOUNTS = True
try:
    with app.app_context():
        db.create_all()
except Exception:
    ACCOUNTS = False
    app.logger.warning("Sign-in is off: database is not available")

PROTECTED = {"/api/chat", "/api/recommend", "/api/nearby"}


@app.before_request
def gate():
    path, signed_in = request.path, current_user.is_authenticated
    if ACCOUNTS and path in PROTECTED and not signed_in:
        return jsonify(error="Please sign in first."), 401
    if path in ("/login", "/signin"):
        return redirect("/login.html")
    if ACCOUNTS and path in ("/", "/index.html") and not signed_in:
        return redirect("/login.html")  # the chatbot page opens only after sign-in
    if ACCOUNTS and path == "/login.html" and signed_in:
        return redirect("/")


@app.route("/")
def home():
    return app.send_static_file("index.html")


@app.route("/api/config")
def config():
    # The Client ID is public by design. Never put the Client Secret anywhere in this project.
    return jsonify(google_client_id=GOOGLE_CLIENT_ID)


def _pending_stage():
    pend = session.get("pending")
    if not pend:
        return None
    return "confirm" if User.query.filter_by(google_id=pend["sub"]).first() else "setup"


@app.route("/api/user")
def get_user():
    user = {"username": current_user.username} if current_user.is_authenticated else None
    stage = None if user or not ACCOUNTS else _pending_stage()
    return jsonify(user=user, accounts=ACCOUNTS, stage=stage)


# Step 1: Google. The server checks Google's signed token itself. It never trusts an
# email or name sent by the page.
@app.route("/api/google-login", methods=["POST"])
def google_login():
    if not ACCOUNTS:
        return jsonify(error="Sign-in is not available right now."), 503
    if not GOOGLE_CLIENT_ID:
        return jsonify(error="Google sign-in is not set up."), 503
    token = (request.get_json(silent=True) or {}).get("credential")
    if not token:
        return jsonify(error="Missing Google credential."), 400
    try:
        info = id_token.verify_oauth2_token(
            token, grequests.Request(), GOOGLE_CLIENT_ID, clock_skew_in_seconds=10
        )
    except ValueError:
        return jsonify(error="Google sign-in could not be verified."), 401
    except Exception:
        app.logger.exception("google login failed")
        return jsonify(error="Could not reach Google to verify sign-in. Try again."), 503
    if not info.get("email_verified"):
        return jsonify(error="Your Google email is not verified."), 401

    logout_user()
    session["pending"] = {"sub": info["sub"], "email": info.get("email", ""), "tries": 0}
    return jsonify(stage=_pending_stage(), name=info.get("name", ""))


# Step 2 (first visit only): create a username and password.
@app.route("/api/setup", methods=["POST"])
def setup():
    pend = session.get("pending")
    if not pend:
        return jsonify(error="Please sign in with Google first."), 401
    if User.query.filter_by(google_id=pend["sub"]).first():
        return jsonify(error="Your account is already set up. Please confirm instead."), 400
    data = request.get_json(silent=True) or {}
    username = (data.get("username") or "").strip().lower()
    password = data.get("password") or ""
    if not (3 <= len(username) <= 40) or not username.replace("_", "").isalnum():
        return jsonify(error="Username must be 3-40 letters, numbers or underscores."), 400
    if not (8 <= len(password) <= 128):
        return jsonify(error="Password must be 8 to 128 characters."), 400
    if User.query.filter_by(username=username).first():
        return jsonify(error="That username is taken."), 400
    db.session.add(User(
        google_id=pend["sub"], email=pend["email"], username=username,
        password_hash=generate_password_hash(password),
    ))
    db.session.commit()
    return jsonify(stage="confirm")  # not signed in yet: confirm next


# Step 3: confirm with the username and password. This is what completes the sign-in.
@app.route("/api/confirm", methods=["POST"])
def confirm():
    pend = session.get("pending")
    if not pend:
        return jsonify(error="Please sign in with Google first."), 401
    user = User.query.filter_by(google_id=pend["sub"]).first()
    if not user:
        return jsonify(error="Create your username and password first."), 400
    data = request.get_json(silent=True) or {}
    username = (data.get("username") or "").strip().lower()
    password = data.get("password") or ""
    if user.username == username and check_password_hash(user.password_hash, password):
        session.pop("pending", None)
        login_user(user)
        return jsonify(user={"username": user.username})
    pend["tries"] = pend.get("tries", 0) + 1
    if pend["tries"] >= MAX_TRIES:
        session.pop("pending", None)
        return jsonify(error="Too many wrong attempts. Please sign in with Google again."), 429
    session["pending"] = pend
    return jsonify(error="Wrong username or password."), 401


@app.route("/api/logout", methods=["POST"])
def logout():
    logout_user()
    session.pop("pending", None)
    return jsonify(message="Signed out.")


@app.route("/api/chat", methods=["POST"])
def chat():
    data = request.get_json(silent=True) or {}
    question = (data.get("question") or "").strip()
    if not question:
        return jsonify(error="Please type a question."), 400
    try:
        return jsonify(get_resp(question, data.get("city") or None))
    except Exception:
        app.logger.exception("chat failed")
        return jsonify(error="Something went wrong. Please try again."), 500


@app.route("/api/recommend", methods=["POST"])
def recommend_route():
    data = request.get_json(silent=True) or {}
    specialty = (data.get("specialty") or "").strip().lower()
    if not specialty:
        return jsonify(error="Please choose a specialty."), 400
    try:
        return jsonify(
            recommend(specialty, data.get("city") or None, data.get("shown_ids") or [])
        )
    except Exception:
        app.logger.exception("recommend failed")
        return jsonify(error="Something went wrong. Please try again."), 500


@app.route("/api/nearby", methods=["POST"])
def nearby_route():
    data = request.get_json(silent=True) or {}
    try:
        lat = float(data["lat"])
        lng = float(data["lng"])
    except (KeyError, TypeError, ValueError):
        return jsonify(error="Location is missing or invalid."), 400
    if not (-90 <= lat <= 90 and -180 <= lng <= 180):
        return jsonify(error="Location is invalid."), 400
    try:
        return jsonify(
            nearby(lat, lng, data.get("type") or None, data.get("shown_ids") or [])
        )
    except Exception:
        app.logger.exception("nearby failed")  # coordinates are never logged
        return jsonify(error="Something went wrong. Please try again."), 500
