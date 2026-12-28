# Rings the user's phone so it can be found ("Hey John, where is my phone?"): over the Wi-Fi when the phone is on the
# same one as Nestor, and through Google's push service (Firebase) so it works anywhere with internet
import json
import logging
import os
import secrets
import time
import urllib.error
import urllib.request
from nestor import datebook
from nestor.config import DATA_DIR
from nestor.storage import read_json
from nestor.storage import write_json
KEY_PATH = os.path.join(DATA_DIR, "firebase_key.json")  # The Firebase project's service account key (a secret)
PUSH_PATH = os.path.join(DATA_DIR, "push.json")  # The phone's push address, which Datebook sends
TOKEN_URL = "https://oauth2.googleapis.com/token"
PUSH_URL = "https://fcm.googleapis.com/v1/projects/{project}/messages:send"
SCOPE = "https://www.googleapis.com/auth/firebase.messaging"
TIMEOUT_SECONDS = 10
RING_MINUTES = 2  # How long Datebook rings if nobody stops it
log = logging.getLogger(__name__)

# Remember where Google can reach the phone (Datebook sends it whenever it's on the same Wi-Fi)
def save_push_token(token):
    # An empty one is a mistake
    if not str(token or "").strip():
        raise ValueError("send the phone's push token")
    write_json(PUSH_PATH, {"token": str(token).strip()})

# Send a request and return its JSON reply
def post(url, body, headers):
    request = urllib.request.Request(url, data=body, method="POST", headers=headers)
    with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as reply:
        return json.loads(reply.read().decode())

# Sign in to Google with the service account's key and return a short-lived access token
def access_token(account):
    import jwt  # Only needed here, so Nestor still starts without it
    now = int(time.time())
    claim = jwt.encode({"iss": account["client_email"], "scope": SCOPE, "aud": TOKEN_URL, "iat": now,
                        "exp": now + 3600}, account["private_key"], algorithm="RS256")
    body = f"grant_type=urn%3Aietf%3Aparams%3Aoauth%3Agrant-type%3Ajwt-bearer&assertion={claim}".encode()
    return post(TOKEN_URL, body, {"Content-Type": "application/x-www-form-urlencoded"})["access_token"]

# Ask Google to ring the phone; returns "" once Google has taken the message, or why it couldn't
def push(ring_id):
    account = read_json(KEY_PATH, None)
    token = read_json(PUSH_PATH, {}).get("token")

    # Both halves of the setup are needed
    if not account:
        return "ringing it away from Nestor's Wi-Fi isn't set up yet"
    elif not token:
        return "Datebook hasn't told Nestor how to reach the phone over the internet yet"

    # A message Google can't deliver within the ringing time is dropped, so the phone never rings long after
    message = {"message": {"token": token, "data": {"action": "ring", "id": ring_id},
                           "android": {"priority": "high", "ttl": f"{RING_MINUTES * 60}s"}}}

    # A refused or failed request is explained, without the key or the phone's address
    try:
        post(PUSH_URL.format(project=account["project_id"]), json.dumps(message).encode(),
             {"Content-Type": "application/json", "Authorization": f"Bearer {access_token(account)}"})
        return ""
    except urllib.error.HTTPError as error:
        log.warning("Google refused to ring the phone: HTTP %s", error.code)

        # The phone's address has run out (Datebook was reinstalled, for example)
        if error.code == 404:
            write_json(PUSH_PATH, {})
            return "the phone's push address has run out; it's renewed when Datebook is next on Nestor's Wi-Fi"
        return f"Google refused the message (HTTP {error.code})"
    except Exception as error:
        log.warning("Couldn't ask Google to ring the phone: %s", type(error).__name__)
        return "Google couldn't be reached"

# Ring the phone every way there is; returns how it was asked, or raises ValueError when there's no way to reach it
def ring():
    ring_id = secrets.token_hex(6)  # The same for both ways, so the phone only rings once
    ways = []

    # Straight over the Wi-Fi when the phone is on it
    if datebook.phone_home():
        datebook.add_action("ring", ring_id)
        ways.append("wifi")
    problem = push(ring_id)

    # And through Google
    if not problem:
        ways.append("internet")
    seen = datebook.last_seen
    heard = f"{seen:%A} at {seen.hour % 12 or 12}:{seen:%M %p}" if seen else "not since Nestor started"

    # No way to reach it
    if not ways:
        raise ValueError(f"couldn't ring the phone. It isn't on Nestor's Wi-Fi (last heard from: {heard}), and "
                         f"{problem}")
    log.info("Asked the phone to ring (%s)", " and ".join(ways))
    return {"asked_to_ring": True, "through": ways, "rings_for_minutes": RING_MINUTES, "last_heard_from": heard,
            "note": "The phone was asked to ring, but Nestor can't tell whether it did. A volume button stops it."}
