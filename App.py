import os, time, threading
from flask import Flask, request, jsonify
from flask_cors import CORS
import requests

BOT_TOKEN = os.environ["9287255960:AAHbBvFTKWPFyJPgUagJzQS31cU8_dZXPA4"]
CHAT_ID = int(os.environ["-1005783721876"])
API = f"https://api.telegram.org/bot9287255960:AAHbBvFTKWPFyJPgUagJzQS31cU8_dZXPA4"

app = Flask(__name__)
CORS(app, origins=["https://твой-сайт.example"])  # замени на адрес, где лежит сайт

messages = []  # последние сообщения из группы
lock = threading.Lock()
last_update = 0

@app.post("/send")
def send():
    data = request.get_json(silent=True) or {}
    name = str(data.get("name", "Гость")).strip()[:30] or "Гость"
    text = str(data.get("text", "")).strip()[:500]
    if not text:
        return jsonify(ok=False), 400
    r = requests.post(f"{API}/sendMessage",
                      json={"chat_id": CHAT_ID, "text": f"{name} (сайт):\n{text}"},
                      timeout=10)
    return jsonify(ok=r.ok)

@app.get("/messages")
def get_messages():
    after = int(request.args.get("after", 0))
    with lock:
        return jsonify([m for m in messages if m["id"] > after])

def poll():
    global last_update
    while True:
        try:
            r = requests.get(f"{API}/getUpdates",
                             params={"offset": last_update + 1, "timeout": 30},
                             timeout=40).json()
            for upd in r.get("result", []):
                last_update = upd["update_id"]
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
        except Exception:
            time.sleep(5)

threading.Thread(target=poll, daemon=True).start()

if __name__ == "__main__":
    app.run(port=int(os.environ.get("PORT", 5000)))
