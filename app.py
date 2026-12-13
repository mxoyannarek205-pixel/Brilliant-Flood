import os, json, threading, itertools, re, time, traceback, hmac
from flask import Flask, request, jsonify
from flask_cors import CORS
import requests
import firebase_admin
from firebase_admin import credentials, firestore

BOT_TOKEN = os.environ["BOT_TOKEN"]
CHAT_ID = int(os.environ["CHAT_ID"])
WEBHOOK_SECRET = os.environ["WEBHOOK_SECRET"]
GEMINI_KEY = os.environ["GEMINI_API_KEY"]
ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD", "")
PUBLIC_URL = "https://brilliant-flood.onrender.com"
API = f"https://api.telegram.org/bot{BOT_TOKEN}"
GEMINI_URL = ("https://generativelanguage.googleapis.com/v1beta/models/"
              "gemini-3.5-flash-lite:generateContent")

SYSTEM_PROMPT = """Ты помощник сообщества Brilliant Flood. Отвечай коротко, дружелюбно, по-русски.
Ты можешь объяснить правила и наказания, рест и норму (50 сообщений в неделю, 17:00 по КЗ / 16:00 по МСК, по субботам),
а также помочь выбрать свободную роль.
Бронь роли и решения по спорным вопросам делают администраторы. Ты НЕ подтверждаешь бронь сам.
Чтобы передать запрос администрации, собери три вещи: имя, юзернейм Telegram (начинается с @) и роль.
Когда всё собрано, в конце ответа добавь строку ровно в таком виде:
[HANDOFF] имя | @юзернейм | роль
Если юзернейм введён без @, попроси уточнить. Не выдумывай правила, которых нет."""

# ---------- Firestore ----------
cred = credentials.Certificate(json.loads(os.environ["FIREBASE_KEY"]))
firebase_admin.initialize_app(cred)
db = firestore.client()
ROLES_COL = "roles"

SEED = """
Twisted Roles|Твистед Леталы|Тв. Денди|f
Twisted Roles|Твистед Леталы|Тв. Дайл|f
Twisted Roles|Твистед Мейны|Тв. Астро|f
Twisted Roles|Твистед Мейны|Тв. Спраут|b
Twisted Roles|Твистед Мейны|Тв. Шелли|f
Twisted Roles|Твистед Мейны|Тв. Ви|f
Twisted Roles|Твистед Мейны|Тв. Пеббл|b
Twisted Roles|Твистед Мейны|Тв. Горди|b
Twisted Roles|Твистед Мейны|Тв. Басси|f
Twisted Roles|Твистед Мейны|Тв. Бобетта|f
Twisted Roles|Твистед Туны|Тв. Поппи|f
Twisted Roles|Твистед Туны|Тв. Бокстен|f
Twisted Roles|Твистед Туны|Тв. Шримпо|f
Twisted Roles|Твистед Туны|Тв. Финн|f
Twisted Roles|Твистед Туны|Тв. Тиган|f
Twisted Roles|Твистед Туны|Тв. Флаттер|f
Twisted Roles|Твистед Туны|Тв. Брайтни|f
Twisted Roles|Твистед Туны|Тв. Скрэпс|f
Twisted Roles|Твистед Туны|Тв. Губ|f
Twisted Roles|Твистед Туны|Тв. Луи|b
Twisted Roles|Твистед Туны|Тв. Блот|f
Twisted Roles|Твистед Туны|Тв. Ятта|f
Twisted Roles|Твистед Туны|Тв. Джиджи|f
Twisted Roles|Твистед Туны|Тв. Роджер|f
Twisted Roles|Твистед Туны|Тв. Тиша|f
Twisted Roles|Твистед Туны|Тв. Тоддлз|f
Twisted Roles|Твистед Туны|Тв. Космо|b
Twisted Roles|Твистед Туны|Тв. Бруша|f
Twisted Roles|Твистед Туны|Тв. Глистен|b
Twisted Roles|Твистед Туны|Тв. Раззл и Даззл|f
Twisted Roles|Твистед Туны|Тв. Конни|f
Twisted Roles|Твистед Туны|Тв. Сквирм (фан-перс)|f
Twisted Roles|Твистед Туны|Тв. Ваксвелл (фан-перс)|f
Twisted Roles|Ивентовые Твистед Туны|Тв. Коал|f
Twisted Roles|Ивентовые Твистед Туны|Тв. Джинджер|f
Twisted Roles|Ивентовые Твистед Туны|Тв. Руди|f
Twisted Roles|Ивентовые Твистед Туны|Тв. Эггсон|f
Twisted Roles|Ивентовые Твистед Туны|Тв. Флайт|f
Twisted Roles|Ивентовые Твистед Туны|Тв. Коко|f
Twisted Roles|Ивентовые Твистед Туны|Тв. Ребекка|f
Twisted Roles|Ивентовые Твистед Туны|Тв. Эклипс|f
Twisted Roles|Ивентовые Твистед Туны|Тв. Соулвестер|f
Roles|Леталы|Денди|b
Roles|Леталы|Дайл|b
Roles|Леталы|Десса|b
Roles|Леталы|Диода|f
Roles|Мейны|Астро|b
Roles|Мейны|Спраут|b
Roles|Мейны|Шелли|b
Roles|Мейны|Ви|b
Roles|Мейны|Пеббл|f
Roles|Мейны|Горди|f
Roles|Мейны|Басси|f
Roles|Мейны|Бобетта|b
Roles|Туны|Поппи|b
Roles|Туны|Бокстен|f
Roles|Туны|Шримпо|b
Roles|Туны|Финн|f
Roles|Туны|Тиган|f
Roles|Туны|Флаттер|f
Roles|Туны|Брайтни|f
Roles|Туны|Скрэпс|b
Roles|Туны|Губ|f
Roles|Туны|Луи|b
Roles|Туны|Блот|f
Roles|Туны|Ятта|b
Roles|Туны|Джиджи|b
Roles|Туны|Роджер|f
Roles|Туны|Тиша|f
Roles|Туны|Тоддлз|b
Roles|Туны|Космо|f
Roles|Туны|Бруша|b
Roles|Туны|Глистен|b
Roles|Туны|Раззл и Даззл|f
Roles|Туны|Конни|b
Roles|Туны|Сквирм (фан-перс)|f
Roles|Туны|Ваксвелл (фан-перс)|f
Roles|Ивентовые Туны|Коал|f
Roles|Ивентовые Туны|Джинджер|f
Roles|Ивентовые Туны|Руди|f
Roles|Ивентовые Туны|Эггсон|b
Roles|Ивентовые Туны|Флайт|f
Roles|Ивентовые Туны|Коко|b
Roles|Ивентовые Туны|Ребекка|f
Roles|Ивентовые Туны|Эклипс|f
Roles|Ивентовые Туны|Соулвестер|f
Roles|Ивентовые Туны|Мать Горди (фан-перс)|f
Roles|Ивентовые Туны|Отец Горди (фан-перс)|f
Roles|Toonhandlers|Шэннон (Тунхэндлер Шелли)|f
Roles|Toonhandlers|Сэм (Тунхэндлер Спраута)|f
Roles|Toonhandlers|Вероника (Тунхэндлер Ви)|f
Roles|Toonhandlers|Дэван (Тунхэндлер Денди)|f
Roles|Toonhandlers|Остин (Тунхэндлер Астро)|b
Roles|Toonhandlers|Делайла|f
Roles|Toonhandlers|Артур|b
"""

def seed_if_empty():
    col = db.collection(ROLES_COL)
    if next(col.limit(1).stream(), None) is not None:
        return
    batch = db.batch()
    for order, line in enumerate(SEED.strip().splitlines()):
        if not line.strip():
            continue
        block, group, name, st = [p.strip() for p in line.split("|")]
        batch.set(col.document(), {"block": block, "group": group, "name": name,
                                   "status": st, "order": order})
    batch.commit()
    print("roles: seeded", flush=True)

try:
    seed_if_empty()
except Exception:
    print("seed failed:\n" + traceback.format_exc(), flush=True)

roles_cache = {"t": 0, "data": None}
ROLES_TTL = 30  # секунд, чтобы не тратить лимит чтений Firestore

def build_structure():
    docs = sorted(db.collection(ROLES_COL).stream(), key=lambda d: d.to_dict().get("order", 0))
    blocks = []
    for d in docs:
        r = d.to_dict()
        block = next((b for b in blocks if b["title"] == r["block"]), None)
        if not block:
            block = {"title": r["block"], "groups": []}
            blocks.append(block)
        group = next((g for g in block["groups"] if g["title"] == r["group"]), None)
        if not group:
            group = {"title": r["group"], "items": []}
            block["groups"].append(group)
        group["items"].append([r["name"], r.get("status", "f")])
    return blocks

def invalidate_roles():
    with lock:
        roles_cache["t"] = 0

# ---------- Чат и боты ----------
lock = threading.Lock()
counter = itertools.count(1)
route = {}
inbox = {}
history = {}
hits = {}
MAX_ROUTES = 5000
MAX_INBOX = 200
MAX_HISTORY = 12
HIT_LIMIT = 15

app = Flask(__name__)
CORS(app,
     origins=["https://mxoyannarek205-pixel.github.io"],
     allow_headers=["Content-Type", "X-Admin-Password"],
     methods=["GET", "POST", "DELETE", "OPTIONS"])

def push(sid, author, text):
    items = inbox.setdefault(sid, [])
    items.append({"id": next(counter), "author": author, "text": text})
    del items[:-MAX_INBOX]

def tg(method, payload):
    try:
        return requests.post(f"{API}/{method}", json=payload, timeout=10).json()
    except Exception as e:
        print("tg error:", method, e, flush=True)
        return {"ok": False}

def ask_gemini(sid, user_text):
    with lock:
        h = list(history.get(sid, []))
    contents = h + [{"role": "user", "parts": [{"text": user_text}]}]
    body = {
        "systemInstruction": {"parts": [{"text": SYSTEM_PROMPT}]},
        "contents": contents,
        "generationConfig": {"maxOutputTokens": 400, "temperature": 0.6},
    }
    try:
        resp = requests.post(GEMINI_URL, params={"key": GEMINI_KEY}, json=body, timeout=30)
        data = resp.json()
    except Exception as e:
        print("gemini request error:", e, flush=True)
        return None, "Не удалось связаться с ИИ"
    if resp.status_code != 200:
        print("gemini status:", resp.status_code, str(data)[:500], flush=True)
        return None, "ИИ временно недоступен, попробуйте позже"
    try:
        return data["candidates"][0]["content"]["parts"][0]["text"].strip(), None
    except (KeyError, IndexError, TypeError):
        print("gemini bad response:", str(data)[:500], flush=True)
        return None, "ИИ не смог ответить, попробуйте иначе"

def rate_ok(sid):
    now = int(time.time() // 60)
    with lock:
        win, n = hits.get(sid, (now, 0))
        if win != now:
            win, n = now, 0
        n += 1
        hits[sid] = (win, n)
        if len(hits) > 5000:
            hits.clear()
    return n <= HIT_LIMIT

@app.post("/chat")
def chat():
    try:
        data = request.get_json(silent=True) or {}
        sid = str(data.get("sid", ""))[:64]
        name = str(data.get("name", "Гость")).strip()[:30] or "Гость"
        text = str(data.get("text", "")).strip()[:500]
        if not sid or not text:
            return jsonify(ok=False, error="Пустое сообщение"), 400
        if not rate_ok(sid):
            return jsonify(ok=False, error="Слишком много сообщений, подождите минуту"), 429

        reply, err = ask_gemini(sid, text)
        if not reply:
            return jsonify(ok=False, error=err), 502

        handoff = None
        m = re.search(r"\[HANDOFF\]\s*(.+?)\s*\|\s*(@\S+)\s*\|\s*(.+)", reply)
        if m:
            handoff = {"name": m.group(1).strip(), "username": m.group(2).strip(), "role": m.group(3).strip()}
            reply = re.sub(r"\[HANDOFF\].*", "", reply).strip()
            reply = (reply + "\n\nОтправляю запрос администрации. С вами свяжутся в личные сообщения в ближайшее время. Удачи!").strip()
            card = (f"Новый запрос с сайта\n"
                    f"Имя: {handoff['name']}\n"
                    f"Юзернейм: {handoff['username']}\n"
                    f"Роль: {handoff['role']}\n"
                    f"Посетитель с сайта: {name}")
            tg("sendMessage", {"chat_id": CHAT_ID, "text": card})

        with lock:
            h = history.setdefault(sid, [])
            h.append({"role": "user", "parts": [{"text": text}]})
            h.append({"role": "model", "parts": [{"text": reply}]})
            del h[:-MAX_HISTORY]
            if len(history) > 5000:
                history.clear()
        return jsonify(ok=True, reply=reply, handoff=bool(handoff))
    except Exception:
        print("chat crash:\n" + traceback.format_exc(), flush=True)
        return jsonify(ok=False, error="Внутренняя ошибка, попробуйте позже"), 500

@app.post("/send")
def send():
    try:
        data = request.get_json(silent=True) or {}
        sid = str(data.get("sid", ""))[:64]
        name = str(data.get("name", "Гость")).strip()[:30] or "Гость"
        text = str(data.get("text", "")).strip()[:500]
        if not sid or not text:
            return jsonify(ok=False), 400
        r = tg("sendMessage", {"chat_id": CHAT_ID, "text": f"{name} (сайт):\n{text}"})
        if not r.get("ok"):
            return jsonify(ok=False), 502
        with lock:
            route[r["result"]["message_id"]] = sid
            if len(route) > MAX_ROUTES:
                route.pop(next(iter(route)))
        return jsonify(ok=True)
    except Exception:
        print("send crash:\n" + traceback.format_exc(), flush=True)
        return jsonify(ok=False), 500

@app.get("/messages")
def get_messages():
    sid = request.args.get("sid", "")[:64]
    try:
        after = int(request.args.get("after", 0))
    except ValueError:
        after = 0
    with lock:
        return jsonify([m for m in inbox.get(sid, []) if m["id"] > after])

@app.post("/tg")
def telegram_webhook():
    if request.headers.get("X-Telegram-Bot-Api-Secret-Token") != WEBHOOK_SECRET:
        return "forbidden", 403
    upd = request.get_json(silent=True) or {}
    msg = upd.get("message")
    if not msg or msg["chat"]["id"] != CHAT_ID or "text" not in msg:
        return "ok", 200
    if msg["from"].get("is_bot"):
        return "ok", 200
    reply = msg.get("reply_to_message")
    if reply:
        reply_id = reply.get("message_id")
        with lock:
            sid = route.get(reply_id)
            if sid:
                push(sid, msg["from"].get("first_name", "Администрация"), msg["text"])
    return "ok", 200

@app.get("/setup")
def setup_webhook():
    r = requests.post(f"{API}/setWebhook", json={
        "url": f"{PUBLIC_URL}/tg",
        "secret_token": WEBHOOK_SECRET,
        "allowed_updates": ["message"],
    }, timeout=10)
    return jsonify(r.json())

# ---------- Роли (публично, для сайта) ----------
@app.get("/roles")
def public_roles():
    now = time.time()
    with lock:
        if roles_cache["data"] is not None and now - roles_cache["t"] < ROLES_TTL:
            return jsonify(roles_cache["data"])
    data = build_structure()
    with lock:
        roles_cache.update({"t": now, "data": data})
    return jsonify(data)

# ---------- Админка ----------
def require_admin():
    pw = request.headers.get("X-Admin-Password", "")
    if not ADMIN_PASSWORD or not hmac.compare_digest(pw, ADMIN_PASSWORD):
        return jsonify(error="Неверный пароль"), 401
    return None

@app.get("/admin/roles")
def admin_list():
    err = require_admin()
    if err:
        return err
    docs = sorted(db.collection(ROLES_COL).stream(), key=lambda d: d.to_dict().get("order", 0))
    out = []
    for d in docs:
        r = d.to_dict()
        out.append({"id": d.id, "block": r["block"], "group": r["group"],
                    "name": r["name"], "status": r.get("status", "f")})
    return jsonify(out)

@app.post("/admin/roles")
def admin_add():
    err = require_admin()
    if err:
        return err
    data = request.get_json(silent=True) or {}
    block = str(data.get("block", "")).strip()[:50]
    group = str(data.get("group", "")).strip()[:60]
    name = str(data.get("name", "")).strip()[:80]
    status = data.get("status", "f")
    if not (block and group and name) or status not in ("f", "b"):
        return jsonify(error="Заполните все поля"), 400
    ref = db.collection(ROLES_COL).document()
    ref.set({"block": block, "group": group, "name": name,
             "status": status, "order": int(time.time() * 1000)})
    invalidate_roles()
    return jsonify(ok=True, id=ref.id)

@app.route("/admin/roles/<rid>", methods=["POST", "DELETE"])
def admin_role(rid):
    err = require_admin()
    if err:
        return err
    ref = db.collection(ROLES_COL).document(rid)
    if request.method == "DELETE":
        ref.delete()
    else:
        status = (request.get_json(silent=True) or {}).get("status")
        if status not in ("f", "b"):
            return jsonify(error="Неверный статус"), 400
        ref.update({"status": status})
    invalidate_roles()
    return jsonify(ok=True)

if __name__ == "__main__":
    app.run(port=int(os.environ.get("PORT", 5000)))
