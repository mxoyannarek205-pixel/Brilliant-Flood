import os, threading, itertools
from flask import Flask, request, jsonify
from flask_cors import CORS
import requests

BOT_TOKEN = os.environ["BOT_TOKEN"]
CHAT_ID = int(os.environ["CHAT_ID"])
WEBHOOK_SECRET = os.environ["WEBHOOK_SECRET"]
PUBLIC_URL = "https://brilliant-flood.onrender.com"
API = f"https://api.telegram.org/bot{BOT_TOKEN}"

app = Flask(__name__)
CORS(app, origins=["https://mxoyannarek205-pixel.github.io"])

lock = threading.Lock()
counter = itertools.count(1)
route = {}   # message_id сообщения в группе -> sid посетителя
inbox = {}   # sid -> ответы администратора этому посетителю
MAX_ROUTES = 5000
MAX_INBOX = 200

def push(sid, author, text):
    items = inbox.setdefault(sid, [])
    items.append({"id": next(counter), "author": author, "text": text})
    del items[:-MAX_INBOX]

@app.post("/send")
def send():
    data = request.get_json(silent=True) or {}
    sid = str(data.get("sid", ""))[:64]
    name = str(data.get("name", "Гость")).strip()[:30] or "Гость"
    text = str(data.get("text", "")).strip()[:500]
    if not sid or not text:
        return jsonify(ok=False), 400
    try:
        r = requests.post(f"{API}/sendMessage",
                          json={"chat_id": CHAT_ID, "text": f"{name} (сайт):\n{text}"},
                          timeout=10).json()
    except Exception as e:
        return jsonify(ok=False, error=str(e)), 502
    if not r.get("ok"):
        return jsonify(ok=False), 502
    with lock:
        route[r["result"]["message_id"]] = sid
        if len(route) > MAX_ROUTES:
            route.pop(next(iter(route)))
    return jsonify(ok=True)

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
