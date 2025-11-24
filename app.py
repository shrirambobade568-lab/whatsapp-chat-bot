# app.py
from flask import Flask, request, jsonify
import requests
import os
import json
from datetime import datetime

app = Flask(_name_)

# Environment
VERIFY_TOKEN = os.environ.get("VERIFY_TOKEN", "my_verify_token_123")
ADMIN_SECRET = os.environ.get("ADMIN_SECRET", "change_this_admin_secret")
CLIENTS_FILE = os.environ.get("CLIENTS_FILE", "clients.json")  # file to store client tokens

# Ensure clients file exists
if not os.path.exists(CLIENTS_FILE):
    with open(CLIENTS_FILE, "w") as f:
        json.dump({}, f)

def load_clients():
    with open(CLIENTS_FILE, "r") as f:
        return json.load(f)

def save_clients(data):
    with open(CLIENTS_FILE, "w") as f:
        json.dump(data, f, indent=2)

def send_msg_using_client(client_id, to, text):
    clients = load_clients()
    client = clients.get(client_id)
    if not client:
        return {"error": "client_not_found"}, 404
    token = client.get("WHATSAPP_TOKEN")
    phone_id = client.get("PHONE_NUMBER_ID")
    if not token or not phone_id:
        return {"error": "client_not_configured"}, 400

    url = f"https://graph.facebook.com/v19.0/{phone_id}/messages"
    headers = {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json"
    }
    payload = {
        "messaging_product": "whatsapp",
        "to": to,
        "text": {"body": text},
        "type": "text"
    }
    res = requests.post(url, headers=headers, json=payload, timeout=30)
    try:
        return res.json(), res.status_code
    except Exception:
        return {"raw_text": res.text}, res.status_code

@app.route("/webhook", methods=["GET", "POST"])
def webhook():
    if request.method == "GET":
        # Verification
        mode = request.args.get("hub.mode")
        token = request.args.get("hub.verify_token")
        challenge = request.args.get("hub.challenge")
        if mode == "subscribe" and token == VERIFY_TOKEN:
            return challenge, 200
        else:
            return "Verification failed", 403

    # POST -> incoming messages from WhatsApp Cloud API
    data = request.get_json()
    if not data:
        return "No payload", 400

    # Example structure: data['entry'][0]['changes'][0]['value']
    # We'll try to be defensive and log
    try:
        entry = data.get("entry", [])[0]
        changes = entry.get("changes", [])[0]
        value = changes.get("value", {})
        metadata = value.get("metadata", {})
        phone_account = metadata.get("display_phone_number") or metadata.get("phone_number_id")
        # identify client by phone_number_id if present in metadata
        phone_id = metadata.get("phone_number_id")
        # Try to map client_id by phone_id
        clients = load_clients()
        client_id = None
        for k, v in clients.items():
            if v.get("PHONE_NUMBER_ID") == phone_id:
                client_id = k
                break
        # parse messages
        messages = value.get("messages", [])
        for msg in messages:
            from_number = msg.get("from")
            text = None
            if msg.get("text"):
                text = msg["text"].get("body")
            elif msg.get("button"):
                text = msg["button"].get("text")
            # Log messages locally
            print(f"{datetime.utcnow().isoformat()} - From:{from_number} - Msg:{text} - ClientID:{client_id}")
            # Simple autoresponse logic: echo or keyword
            if text:
                resp_text = None
                text_low = text.strip().lower()
                if text_low in ("hi","hello"):
                    resp_text = "Hello! This is automated reply. How can I help?"
                elif text_low.startswith("price"):
                    resp_text = "Our plans start from ₹499/month. Send 'plan' for details."
                else:
                    # echo fallback
                    resp_text = f"You said: {text}"

                if client_id:
                    out, status = send_msg_using_client(client_id, from_number, resp_text)
                    print("Sent:", status, out)
                else:
                    print("No client mapping for incoming phone_id; cannot reply automatically.")
        return "EVENT_RECEIVED", 200
    except Exception as e:
        print("Exception processing webhook:", e, data)
        return "Error", 500

# Admin endpoint to add clients (protected by ADMIN_SECRET)
@app.route("/admin/add_client", methods=["POST"])
def add_client():
    secret = request.headers.get("X-ADMIN-SECRET")
    if secret != ADMIN_SECRET:
        return jsonify({"error":"unauthorized"}), 401
    body = request.get_json()
    required = ["client_id","WHATSAPP_TOKEN","PHONE_NUMBER_ID"]
    if not body or not all(k in body for k in required):
        return jsonify({"error":"missing_fields","required":required}), 400
    clients = load_clients()
    cid = body["client_id"]
    clients[cid] = {
        "WHATSAPP_TOKEN": body["WHATSAPP_TOKEN"],
        "PHONE_NUMBER_ID": body["PHONE_NUMBER_ID"],
        "created_at": datetime.utcnow().isoformat()
    }
    save_clients(clients)
    return jsonify({"status":"ok","client":cid}), 201

# Simple endpoint to list clients (admin only)
@app.route("/admin/list_clients", methods=["GET"])
def list_clients():
    secret = request.headers.get("X-ADMIN-SECRET")
    if secret != ADMIN_SECRET:
        return jsonify({"error":"unauthorized"}), 401
    clients = load_clients()
    return jsonify(clients), 200

if _name_ == "_main_":
    # Use port from env (Railway provides) or default 5000
    port = int(os.environ.get("PORT", 5000))
    app.run(host="0.0.0.0", port=port, debug=True)