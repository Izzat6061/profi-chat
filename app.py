from flask import Flask, render_template, request, redirect, session, abort, jsonify, Response
import sqlite3
import random
from datetime import datetime, timedelta
import time
import json

# ===== APP =====
app = Flask(__name__)
app.secret_key = "SUPER_SECRET_PROFI_KEY"

# ===== CONFIG =====
ACCESS_CODE = "profistudent"
CLEAR_ALL_PASSWORD = "5509"
DB_NAME = "chat.db"

ADMIN_EMAIL = "izzattohirzonov@gmail.com"
ADMIN_PASSWORD = "sobir6061"

# ===== DATABASE =====
def get_db():
    conn = sqlite3.connect(DB_NAME, check_same_thread=False)
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.execute("PRAGMA synchronous=NORMAL;")
    return conn

def init_db():
    db = get_db()
    c = db.cursor()

    c.execute("""
        CREATE TABLE IF NOT EXISTS messages (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            anon_name TEXT NOT NULL,
            message TEXT NOT NULL,
            reply_to INTEGER,
            created_at TEXT NOT NULL
        )
    """)

    c.execute("""
        CREATE TABLE IF NOT EXISTS user_chat_state (
            anon_name TEXT PRIMARY KEY,
            cleared_at INTEGER
        )
    """)

    db.commit()
    db.close()

init_db()

# ===== HELPERS =====
def generate_anon():
    animals = ["Wolf", "Fox", "Eagle", "Tiger", "Bear"]
    return f"Anon_{random.choice(animals)}_{random.randint(100,999)}"

def auto_cleanup():
    db = get_db()
    c = db.cursor()
    limit_time = (datetime.now() - timedelta(days=2)).isoformat()
    c.execute("DELETE FROM messages WHERE created_at < ?", (limit_time,))
    db.commit()
    db.close()

# ===== ROUTES =====
@app.route("/")
def index():
    return redirect("/login")

# ----- LOGIN -----
@app.route("/login", methods=["GET", "POST"])
def login():
    error = None
    if request.method == "POST":
        if request.form.get("code") != ACCESS_CODE:
            error = "Неверный код"
        else:
            session.clear()
            session["anon_name"] = generate_anon()
            return redirect("/chat")
    return render_template("login.html", error=error)

# ----- CHAT -----
@app.route("/chat", methods=["GET", "POST"])
def chat():
    if "anon_name" not in session:
        return redirect("/login")

    auto_cleanup()

    db = get_db()
    c = db.cursor()

    if request.method == "POST":
        text = request.form.get("message", "").strip()
        reply_to = request.form.get("reply_to")
        reply_to = int(reply_to) if reply_to else None

        if text:
            c.execute("""
                INSERT INTO messages (anon_name, message, reply_to, created_at)
                VALUES (?, ?, ?, ?)
            """, (
                session["anon_name"],
                text,
                reply_to,
                datetime.now().isoformat()
            ))
            db.commit()

    c.execute("SELECT cleared_at FROM user_chat_state WHERE anon_name = ?", (session["anon_name"],))
    row = c.fetchone()
    cleared_at = row[0] if row else 0

    c.execute("""
        SELECT 
            m.id,
            m.anon_name,
            m.message,
            r.message,
            m.created_at
        FROM messages m
        LEFT JOIN messages r ON m.reply_to = r.id
        WHERE m.id > ?
        ORDER BY m.id ASC
        LIMIT 300
    """, (cleared_at,))
    messages = c.fetchall()

    db.close()
    return render_template("chat.html", messages=messages)

# ===== SSE STREAM (0.5s, WITH REPLY) =====
@app.route("/stream")
def stream():
    def event_stream():
        last_id = 0
        while True:
            db = get_db()
            c = db.cursor()

            c.execute("""
                SELECT 
                    m.id,
                    m.anon_name,
                    m.message,
                    r.message,
                    m.created_at
                FROM messages m
                LEFT JOIN messages r ON m.reply_to = r.id
                WHERE m.id > ?
                ORDER BY m.id ASC
            """, (last_id,))
            rows = c.fetchall()
            db.close()

            for r in rows:
                last_id = r[0]
                yield f"data: {json.dumps({
                    'id': r[0],
                    'anon': r[1],
                    'message': r[2],
                    'reply': r[3],
                    'time': r[4]
                })}\n\n"

            time.sleep(0.5)

    return Response(event_stream(), mimetype="text/event-stream")

# ----- CLEAR SELF -----
@app.route("/clear_chat_self", methods=["POST"])
def clear_chat_self():
    if "anon_name" not in session:
        abort(403)

    db = get_db()
    c = db.cursor()
    c.execute("SELECT IFNULL(MAX(id), 0) FROM messages")
    last_id = c.fetchone()[0]

    c.execute("""
        INSERT INTO user_chat_state (anon_name, cleared_at)
        VALUES (?, ?)
        ON CONFLICT(anon_name) DO UPDATE SET cleared_at = ?
    """, (session["anon_name"], last_id, last_id))

    db.commit()
    db.close()
    return jsonify(success=True)

# ----- CLEAR ALL -----
@app.route("/clear_chat_all", methods=["POST"])
def clear_chat_all():
    if request.form.get("password") != CLEAR_ALL_PASSWORD:
        abort(403)

    db = get_db()
    c = db.cursor()
    c.execute("DELETE FROM messages")
    c.execute("DELETE FROM user_chat_state")
    c.execute("DELETE FROM sqlite_sequence WHERE name='messages'")
    db.commit()
    db.close()
    return jsonify(success=True)

# ----- ADMIN -----
@app.route("/admin", methods=["GET", "POST"])
def admin_login():
    error = None
    if request.method == "POST":
        if request.form.get("email") == ADMIN_EMAIL and request.form.get("password") == ADMIN_PASSWORD:
            session["admin"] = True
            return redirect("/admin/panel")
        error = "Неверный email или пароль"
    return render_template("admin.html", error=error)

@app.route("/admin/panel")
def admin_panel():
    if not session.get("admin"):
        return redirect("/admin")

    db = get_db()
    c = db.cursor()
    c.execute("SELECT anon_name, message, created_at FROM messages ORDER BY id DESC")
    messages = c.fetchall()
    db.close()

    return render_template("admin_panel.html", messages=messages)

# ----- LOGOUT -----
@app.route("/logout")
def logout():
    session.clear()
    return redirect("/login")

# ===== RUN =====
if __name__ == "__main__":
    import os
    port = int(os.environ.get("PORT", 5000))
    app.run(host="0.0.0.0", port=port)