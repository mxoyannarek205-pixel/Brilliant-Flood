import os, threading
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

messages = []
lock = threading.Lock()

@app.post("/send")
def send():
    data = request.get_json(silent=True) or {}
    name = str(data.get("name", "Гость")).strip()[:30] or "Гость"
    text = str(data.get("text", "")).strip()[:500]
    if not text:
        return jsonify(ok=False), 400
    try:
        r = requests.post(f"{API}/sendMessage",
                          json={"chat_id": CHAT_ID, "text": f"{name} (сайт):\n{text}"},
                          timeout=10)
        return jsonify(ok=r.ok)
    except Exception as e:
        return jsonify(ok=False, error=str(e)), 502

@app.get("/messages")
def get_messages():
    after = int(request.args.get("after", 0))
    with lock:
        return jsonify([m for m in messages if m["id"] > after])

@app.post("/tg")
def telegram_webhook():
    if request.headers.get("X-Telegram-Bot-Api-Secret-Token") != WEBHOOK_SECRET:
        return "forbidden", 403
    upd = request.get_json(silent=True) or {}
    msg = upd.get("message")
    if (msg and msg["chat"]["id"] == CHAT_ID and "text" in msg
            and not msg["from"].get("is_bot")):
        with lock:
            messages.append({
                "id": msg["message_id"],
                "author": msg["from"].get("first_name", "Участник"),
                "text": msg["text"],
            })
            del messages[:-200]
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
