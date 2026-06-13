import os
import stripe
from flask import Flask, request, jsonify
from supabase import create_client

app = Flask(__name__)

stripe.api_key = os.environ.get("STRIPE_SECRET_KEY")
STRIPE_WEBHOOK_SECRET = os.environ.get("STRIPE_WEBHOOK_SECRET")
SUPABASE_URL = os.environ.get("SUPABASE_URL")
SUPABASE_KEY = os.environ.get("SUPABASE_KEY")

supabase = create_client(SUPABASE_URL, SUPABASE_KEY)

TOKEN_PACKAGES = {
    "price_1TgtD76ng13JhR6oyCCBYNLD": 1,
    "price_1TgtDW6ng13JhR6okqTZgMiw": 3,
    "price_1TgtDp6ng13JhR6o2eMTXe5J": 10,
}

def get_user_tokens(user_id):
    try:
        result = supabase.table("users").select("tokens").eq("id", user_id).execute()
        if result.data:
            return result.data[0].get("tokens", 0) or 0
        return 0
    except:
        return 0

def set_premium(user_id, value):
    try:
        supabase.table("users").upsert({
            "id": user_id,
            "is_premium": value
        }).execute()
    except Exception as e:
        print(f"set_premium error: {e}")

def add_tokens(user_id, amount):
    try:
        current = get_user_tokens(user_id)
        supabase.table("users").upsert({
            "id": user_id,
            "tokens": current + amount
        }).execute()
    except Exception as e:
        print(f"add_tokens error: {e}")

@app.route("/webhook", methods=["POST"])
def stripe_webhook():
    payload = request.get_data(as_text=True)
    sig_header = request.headers.get("Stripe-Signature")

    try:
        event = stripe.Webhook.construct_event(payload, sig_header, STRIPE_WEBHOOK_SECRET)
    except stripe.error.SignatureVerificationError:
        return jsonify({"error": "Invalid signature"}), 400
    except Exception as e:
        return jsonify({"error": str(e)}), 400

    event_type = event["type"]
    data = event["data"]["object"]

    # ── Token-Kauf (einmalige Zahlung) ──
    if event_type == "checkout.session.completed":
        user_id = data.get("metadata", {}).get("user_id")
        tokens_str = data.get("metadata", {}).get("tokens")
        mode = data.get("mode")

        if mode == "payment" and user_id and tokens_str:
            # Token-Kauf
            try:
                tokens = int(tokens_str)
                add_tokens(user_id, tokens)
                print(f"Added {tokens} tokens to user {user_id}")
            except:
                pass

        elif mode == "subscription" and user_id:
            # Premium-Kauf
            set_premium(user_id, True)
            print(f"Set premium=true for user {user_id}")

    # ── Abo verlängert ──
    elif event_type == "invoice.paid":
        customer_id = data.get("customer")
        if customer_id:
            try:
                subs = stripe.Subscription.list(customer=customer_id, limit=1)
                if subs.data:
                    user_id = subs.data[0].get("metadata", {}).get("user_id")
                    if user_id:
                        set_premium(user_id, True)
            except Exception as e:
                print(f"invoice.paid error: {e}")

    # ── Abo gekündigt ──
    elif event_type == "customer.subscription.deleted":
        customer_id = data.get("customer")
        if customer_id:
            try:
                subs = stripe.Subscription.list(customer=customer_id, limit=1)
                if subs.data:
                    user_id = subs.data[0].get("metadata", {}).get("user_id")
                    if user_id:
                        set_premium(user_id, False)
            except Exception as e:
                print(f"subscription.deleted error: {e}")

    # ── Zahlung fehlgeschlagen ──
    elif event_type == "invoice.payment_failed":
        customer_id = data.get("customer")
        if customer_id:
            try:
                subs = stripe.Subscription.list(customer=customer_id, limit=1)
                if subs.data:
                    user_id = subs.data[0].get("metadata", {}).get("user_id")
                    if user_id:
                        set_premium(user_id, False)
            except Exception as e:
                print(f"payment_failed error: {e}")

    return jsonify({"status": "ok"}), 200

@app.route("/health", methods=["GET"])
def health():
    return jsonify({"status": "running"}), 200

if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    app.run(host="0.0.0.0", port=port)
