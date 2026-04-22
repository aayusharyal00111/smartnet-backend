import os
from jose import jwt
import requests
from dotenv import load_dotenv
from functools import wraps
from flask import request, jsonify

load_dotenv()

SUPABASE_URL = "https://azsyqjjfdgqxshyqgqaj.supabase.co"
SUPABASE_ANON_KEY = os.getenv("SUPABASE_ANON_KEY")
SUPABASE_JWKS_URL = f"{SUPABASE_URL}/auth/v1/.well-known/jwks.json"

# Add header
_jwks_response = requests.get(SUPABASE_JWKS_URL, headers={"apikey": SUPABASE_ANON_KEY}).json()

if "keys" not in _jwks_response:
    raise RuntimeError(f"Failed to fetch JWKS from Supabase: {_jwks_response}")

jwks = _jwks_response

def verify_token(token):
    try:
        unverified_header = jwt.get_unverified_header(token)
        matching_key = None

        for key in jwks["keys"]:
            if key["kid"] == unverified_header["kid"]:
                matching_key = key  # pass the full key object as-is
                break

        if not matching_key:
            print("JWT ERROR: No matching key found for kid:", unverified_header.get("kid"))
            return None

        payload = jwt.decode(
            token,
            matching_key,
            algorithms=["RS256", "ES256"],  # support both RSA and EC keys
            audience="authenticated"
        )
        return payload

    except Exception as e:
        print("JWT ERROR:", e)
        return None




def supabase_protected(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        auth_header = request.headers.get("Authorization")
        if not auth_header:
            return jsonify({"error": "Missing token"}), 401

        try:
            token = auth_header.split(" ")[1]
        except IndexError:
            return jsonify({"error": "Invalid Authorization header"}), 401

        user = verify_token(token)
        if not user:
            return jsonify({"error": "Invalid token"}), 401

        # Attach user info to request context if needed
        request.user = user
        return f(*args, **kwargs)
    return decorated