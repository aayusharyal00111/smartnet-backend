"""
Auth API endpoints.

POST /api/auth/login         – get access + refresh tokens
POST /api/auth/refresh       – exchange refresh token for new access token
POST /api/auth/logout        – revoke refresh token
GET  /api/auth/me            – current user profile
PUT  /api/auth/me/password   – change own password

Admin only:
POST   /api/auth/users        – create a new user
GET    /api/auth/users        – list all users
DELETE /api/auth/users/<id>   – delete a user
"""

from datetime import datetime, timezone
from flask import Blueprint, jsonify, request
from flask_jwt_extended import (
    create_access_token, create_refresh_token,
    jwt_required, get_jwt, get_jwt_identity,
    current_user,
)
from app.extensions import db
from app.models import User, TokenBlocklist

auth_bp = Blueprint("auth", __name__, url_prefix="/api/auth")


# ── Login ─────────────────────────────────────────────────────────────────────

@auth_bp.post("/login")
def login():
    data = request.get_json(silent=True) or {}
    email = data.get("email", "").strip().lower()
    password = data.get("password", "")

    if not email or not password:
        return jsonify({"error": "Email and password are required"}), 400

    user = User.query.filter_by(email=email, is_active=True).first()
    if not user or not user.check_password(password):
        return jsonify({"error": "Invalid credentials"}), 401

    user.last_login = datetime.utcnow()
    db.session.commit()


    refresh_token = create_refresh_token(identity=str(user.id))

    return jsonify({
        "refresh_token": refresh_token,
        "user": user.to_dict(),
    })


# ── Refresh ───────────────────────────────────────────────────────────────────

@auth_bp.post("/refresh")
@jwt_required(refresh=True)
def refresh():
    user_id = get_jwt_identity()
    new_access_token = create_access_token(identity=user_id)
    return jsonify({"access_token": new_access_token})


# ── Logout ────────────────────────────────────────────────────────────────────

@auth_bp.post("/logout")
@jwt_required(refresh=True)
def logout():
    jti = get_jwt()["jti"]
    db.session.add(TokenBlocklist(jti=jti))
    db.session.commit()
    return jsonify({"message": "Successfully logged out"})


# ── Profile ───────────────────────────────────────────────────────────────────

@auth_bp.get("/me")
@jwt_required()
def me():
    return jsonify(current_user.to_dict())


@auth_bp.put("/me/password")
@jwt_required()
def change_password():
    data = request.get_json(silent=True) or {}
    old_pw = data.get("old_password", "")
    new_pw = data.get("new_password", "")

    if not old_pw or not new_pw:
        return jsonify({"error": "old_password and new_password are required"}), 400
    if len(new_pw) < 8:
        return jsonify({"error": "New password must be at least 8 characters"}), 400
    if not current_user.check_password(old_pw):
        return jsonify({"error": "Old password is incorrect"}), 401

    current_user.set_password(new_pw)
    db.session.commit()
    return jsonify({"message": "Password updated successfully"})


# ── Admin: user management ────────────────────────────────────────────────────

def admin_required(fn):
    """Decorator: requires a valid JWT + admin role."""
    from functools import wraps
    @wraps(fn)
    @jwt_required()
    def wrapper(*args, **kwargs):
        if current_user.role != "admin":
            return jsonify({"error": "Admin access required"}), 403
        return fn(*args, **kwargs)
    return wrapper


@auth_bp.post("/users")

def create_user():
    data = request.get_json(silent=True) or {}
    email = data.get("email", "").strip().lower()
    password = data.get("password", "")
    role = data.get("role", "viewer")

    if not email or not password:
        return jsonify({"error": "Email and password are required"}), 400
    if len(password) < 8:
        return jsonify({"error": "Password must be at least 8 characters"}), 400
    if User.query.filter_by(email=email).first():
        return jsonify({"error": "Email already registered"}), 409

    user = User(email=email, role=role)
    user.set_password(password)
    db.session.add(user)
    db.session.commit()
    return jsonify(user.to_dict()), 201


@auth_bp.get("/users")
@admin_required
def list_users():
    users = User.query.order_by(User.created_at.desc()).all()
    return jsonify([u.to_dict() for u in users])


@auth_bp.delete("/users/<int:user_id>")
@admin_required
def delete_user(user_id):
    if user_id == current_user.id:
        return jsonify({"error": "Cannot delete yourself"}), 400
    user = db.get_or_404(User, user_id)
    db.session.delete(user)
    db.session.commit()
    return jsonify({"message": "User deleted"})