import os, time, threading
from flask import Flask, request, jsonify
from flask_cors import CORS
import requests

BOT_TOKEN = os.environ["BOT_TOKEN"]
CHAT_ID = int(os.environ["CHAT_ID"])
API = f"https://api.telegram.org/bot{BOT_TOKEN}"

app = Flask(__name__)
CORS(app, origins=["https://mxoyannarek205-pixel.github.io"])

messages = []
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
    # Если был включён webhook, getUpdates не работает. Снимаем его на старте.
    try:
        r = requests.post(f"{API}/deleteWebhook", timeout=10).json()
        print("poll: deleteWebhook", r, flush=True)
    except Exception as e:
        print("poll: deleteWebhook failed", e, flush=True)

    print("poll: started", flush=True)
    while True:
        try:
            r = requests.get(f"{API}/getUpdates",
                             params={"offset": last_update + 1,
                                     "timeout": 25,
                                     "allowed_updates": '["message"]'},
                             timeout=40).json()
            if not r.get("ok"):
                print("poll error:", r.get("error_code"), r.get("description"), flush=True)
                time.sleep(5)
                continue

            for upd in r.get("result", []):
                last_update = upd["update_id"]
                msg = upd.get("message")
                if msg:
                    print("poll: got message from chat", msg["chat"]["id"], flush=True)
                if (msg and msg["chat"]["id"] == CHAT_ID and "text" in msg
                        and not msg["from"].get("is_bot")):
                    with lock:
                        messages.append({
                            "id": msg["message_id"],
                            "author": msg["from"].get("first_name", "Участник"),
                            "text": msg["text"],
                        })
                        del messages[:-200]
        except Exception as e:
            print("poll exception:", e, flush=True)
            time.sleep(5)

threading.Thread(target=poll, daemon=True).start()

if __name__ == "__main__":
    app.run(port=int(os.environ.get("PORT", 5000)))
