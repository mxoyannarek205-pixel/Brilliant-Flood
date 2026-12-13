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
state = {"last_update": 0, "polls": 0, "last_error": None, "last_ok": None, "started": time.time()}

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

@app.get("/status")
def status():
    return jsonify({
        "uptime_sec": int(time.time() - state["started"]),
        "polls": state["polls"],
        "last_update": state["last_update"],
        "last_ok_ago_sec": int(time.time() - state["last_ok"]) if state["last_ok"] else None,
        "last_error": state["last_error"],
        "stored_messages": len(messages),
    })

def poll():
    try:
        r = requests.post(f"{API}/deleteWebhook", timeout=10).json()
        print("poll: deleteWebhook", r, flush=True)
    except Exception as e:
        print("poll: deleteWebhook failed", e, flush=True)

    while True:
        try:
            state["polls"] += 1
            r = requests.get(f"{API}/getUpdates",
                             params={"offset": state["last_update"] + 1,
                                     "timeout": 25,
                                     "allowed_updates": '["message"]'},
                             timeout=40).json()
            if not r.get("ok"):
                state["last_error"] = f"{r.get('error_code')} {r.get('description')}"
                print("poll error:", state["last_error"], flush=True)
                time.sleep(10 if r.get("error_code") == 409 else 5)
                continue

            state["last_ok"] = time.time()
            state["last_error"] = None

            for upd in r.get("result", []):
                state["last_update"] = upd["update_id"]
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
                    print("poll: got message", msg["message_id"], flush=True)
        except Exception as e:
            state["last_error"] = str(e)
            print("poll exception:", e, flush=True)
            time.sleep(5)

threading.Thread(target=poll, daemon=True).start()

if __name__ == "__main__":
    app.run(port=int(os.environ.get("PORT", 5000)))
