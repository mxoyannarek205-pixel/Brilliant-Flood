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

# ---------- Firestore (роли) ----------
cred = credentials.Certificate(json.loads(os.environ["FIREBASE_KEY"]))
firebase_admin.initialize_app(cred)
db = firestore.client()
ROLES_COL = "roles"
VALID_STATUS = ("f", "k", "b")  # f — свободна, k — бронь, b — занята

lock = threading.Lock()
roles_cache = {"t": 0, "data": None}
ROLES_TTL = 30  # секунд кэша, чтобы не тратить лимит чтений Firestore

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
    if not (block and group and name) or status not in VALID_STATUS:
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
        if status not in VALID_STATUS:
            return jsonify(error="Неверный статус"), 400
        ref.update({"status": status})
    invalidate_roles()
    return jsonify(ok=True)

# ---------- Настройки сайта (новый год, звук) ----------
SETTINGS_DOC = ("settings", "site")
SETTINGS_TTL = 30
settings_cache = {"t": 0, "data": None}
DEFAULT_SETTINGS = {
    "decor_mode": "auto",         # auto — по датам, on — всегда, off — выключен
    "fw_mode": "auto",            # auto — по датам, on — всегда, off — выключен
    "decor_from": [12, 15],       # [месяц, день]
    "decor_to": [1, 10],
    "fw_from": [1, 1, 0],         # [месяц, день, час] по МСК
    "fw_to": [1, 3, 20],
    "every_year": True,           # False — только до last_year
    "last_year": 2027,
    "show_ms": 9000,              # длительность салюта
    "snow": True,
    "garland": True,
    "hat": True,
    "sound": 0.6,                 # громкость капель стекла, 0..1
    "fire_token": 0,              # время (мс), когда админ нажал «Салют сейчас»
}

def _int_in(v, lo, hi):
    v = int(v)
    if not lo <= v <= hi:
        raise ValueError
    return v

def _date(v, n):
    if not isinstance(v, list) or len(v) != n:
        raise ValueError
    out = [_int_in(v[0], 1, 12), _int_in(v[1], 1, 31)]
    if n == 3:
        out.append(_int_in(v[2], 0, 23))
    return out

def clean_settings(raw):
    """Принимает только известные поля, проверяет значения."""
    out = {}
    for k in ("decor_mode", "fw_mode"):
        if k in raw:
            if raw[k] not in ("auto", "on", "off"):
                raise ValueError(k)
            out[k] = raw[k]
    for k, n in (("decor_from", 2), ("decor_to", 2), ("fw_from", 3), ("fw_to", 3)):
        if k in raw:
            out[k] = _date(raw[k], n)
    for k in ("every_year", "snow", "garland", "hat"):
        if k in raw:
            out[k] = bool(raw[k])
    if "last_year" in raw:
        out["last_year"] = _int_in(raw["last_year"], 2024, 2100)
    if "show_ms" in raw:
        out["show_ms"] = _int_in(raw["show_ms"], 3000, 30000)
    if "sound" in raw:
        out["sound"] = max(0.0, min(1.0, float(raw["sound"])))
    return out

def load_settings(force=False):
    now = time.time()
    with lock:
        if not force and settings_cache["data"] is not None and now - settings_cache["t"] < SETTINGS_TTL:
            return dict(settings_cache["data"])
    data = dict(DEFAULT_SETTINGS)
    try:
        snap = db.collection(SETTINGS_DOC[0]).document(SETTINGS_DOC[1]).get()
        if snap.exists:
            stored = snap.to_dict() or {}
            data.update(clean_settings(stored))
            if isinstance(stored.get("fire_token"), (int, float)):
                data["fire_token"] = int(stored["fire_token"])
    except Exception:
        print("settings load error:\n" + traceback.format_exc(), flush=True)
    with lock:
        settings_cache.update({"t": now, "data": data})
    return dict(data)

def save_settings(patch):
    db.collection(SETTINGS_DOC[0]).document(SETTINGS_DOC[1]).set(patch, merge=True)
    with lock:
        settings_cache["t"] = 0

@app.get("/settings")
def public_settings():
    return jsonify(load_settings())

@app.get("/admin/settings")
def admin_get_settings():
    err = require_admin()
    if err:
        return err
    return jsonify(load_settings(force=True))

@app.post("/admin/settings")
def admin_set_settings():
    err = require_admin()
    if err:
        return err
    try:
        patch = clean_settings(request.get_json(silent=True) or {})
    except (ValueError, TypeError):
        return jsonify(error="Некорректные значения настроек"), 400
    if not patch:
        return jsonify(error="Нечего сохранять"), 400
    save_settings(patch)
    return jsonify(ok=True, settings=load_settings(force=True))

@app.post("/admin/fire")
def admin_fire():
    err = require_admin()
    if err:
        return err
    save_settings({"fire_token": int(time.time() * 1000)})
    return jsonify(ok=True)

if __name__ == "__main__":
    app.run(port=int(os.environ.get("PORT", 5000)))
