import os, threading, itertools, re, time, traceback
from flask import Flask, request, jsonify
from flask_cors import CORS
import requests

BOT_TOKEN = os.environ["BOT_TOKEN"]
CHAT_ID = int(os.environ["CHAT_ID"])
WEBHOOK_SECRET = os.environ["WEBHOOK_SECRET"]
GEMINI_KEY = os.environ["GEMINI_API_KEY"]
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

app = Flask(__name__)
CORS(app, origins=["https://mxoyannarek205-pixel.github.io", "https://surl.li/nbtjal"])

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
        with lock:
            sid = route.get(reply.get("message_id"))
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

if __name__ == "__main__":
    app.run(port=int(os.environ.get("PORT", 5000)))
