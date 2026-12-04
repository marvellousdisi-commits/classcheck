"""Taking payment for the monthly plan with Paystack.

How it works:
1. start_payment asks Paystack for a checkout page and gives back its link.
2. The teacher pays on Paystack's page (card, bank transfer, USSD...).
3. Paystack sends them back to the app with the payment reference.
4. check_payment asks Paystack directly whether that reference was paid.
   The app only trusts Paystack's answer, never the link itself.

The secret key lives in Streamlit Secrets as PAYSTACK_SECRET_KEY.
Only Python's built-in tools are used, so nothing new goes in requirements.txt.
"""
import json
import secrets
import urllib.error
import urllib.parse
import urllib.request

API = "https://api.paystack.co"


class PaymentError(Exception):
    """Something went wrong talking to Paystack, with a message to show the teacher."""


def is_test_key(secret_key):
    return str(secret_key).startswith("sk_test_")


def new_reference(teacher_id):
    """A unique, hard-to-guess reference for one payment attempt."""
    return f"cc-{teacher_id}-{secrets.token_hex(8)}"


def _call(secret_key, method, path, body=None):
    data = json.dumps(body).encode() if body is not None else None
    request = urllib.request.Request(
        API + path, data=data, method=method,
        headers={"Authorization": f"Bearer {secret_key}",
                 "Content-Type": "application/json",
                 "User-Agent": "ClassCheck/1.0"})
    try:
        with urllib.request.urlopen(request, timeout=20) as response:
            payload = json.loads(response.read().decode())
    except urllib.error.HTTPError as error:
        try:
            payload = json.loads(error.read().decode())
        except Exception:
            payload = {}
        raise PaymentError(payload.get("message") or f"Paystack returned an error ({error.code}).")
    except Exception:
        raise PaymentError("Could not reach Paystack. Check your connection and try again.")
    if not payload.get("status"):
        raise PaymentError(payload.get("message") or "Paystack could not process the request.")
    return payload.get("data") or {}


def start_payment(secret_key, email, amount_kobo, reference, callback_url, teacher_id):
    """Create a Paystack checkout page and return its link."""
    data = _call(secret_key, "POST", "/transaction/initialize", {
        "email": email,
        "amount": int(amount_kobo),          # Paystack counts naira in kobo: ₦2,500 = 250000
        "currency": "NGN",
        "reference": reference,
        "callback_url": callback_url,
        "metadata": {"teacher_id": teacher_id, "plan": "monthly"},
    })
    link = data.get("authorization_url")
    if not link:
        raise PaymentError("Paystack did not return a payment page. Please try again.")
    return link


def check_payment(secret_key, reference):
    """Ask Paystack whether a payment went through."""
    data = _call(secret_key, "GET", "/transaction/verify/" + urllib.parse.quote(reference, safe=""))
    return {
        "paid": data.get("status") == "success",
        "status": data.get("status") or "unknown",
        "amount": int(data.get("amount") or 0),
        "currency": data.get("currency") or "",
        "reference": data.get("reference") or "",
    }
