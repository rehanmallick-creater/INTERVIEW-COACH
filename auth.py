"""Sign in with Google (OpenID Connect, "authorization code" flow).

1. /api/auth/login     sends the browser to Google.
2. Google asks the person to approve, then sends the browser back to /api/auth/callback with a one-time code.
3. The backend exchanges that code with Google for the person's identity (name, email, picture),
   finds or creates a row in the users table, and stores the user's id in a signed cookie.
4. From then on every request carries the cookie, and `current_user` looks the user up.

The Google client secret never reaches the browser. If GOOGLE_CLIENT_ID / GOOGLE_CLIENT_SECRET are not set,
login is switched off and the app works as a guest-only app.
"""
import os

from authlib.integrations.starlette_client import OAuth
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import RedirectResponse
from sqlalchemy.orm import Session

from db import User, get_db, upsert_user

router = APIRouter(prefix="/api")

oauth = OAuth()
GOOGLE_METADATA_URL = "https://accounts.google.com/.well-known/openid-configuration"
_registered = False


def auth_enabled() -> bool:
    return bool(os.getenv("GOOGLE_CLIENT_ID") and os.getenv("GOOGLE_CLIENT_SECRET"))


def base_url() -> str:
    """Public address of the site, e.g. https://coach.example.com (no trailing slash)."""
    return os.getenv("BASE_URL", "http://localhost:5173").rstrip("/")


def _google():
    global _registered
    if not _registered:
        oauth.register(
            name="google",
            client_id=os.getenv("GOOGLE_CLIENT_ID"),
            client_secret=os.getenv("GOOGLE_CLIENT_SECRET"),
            server_metadata_url=GOOGLE_METADATA_URL,
            client_kwargs={"scope": "openid email profile"},
        )
        _registered = True
    return oauth.google


def current_user(request: Request, db: Session = Depends(get_db)) -> User | None:
    """The signed-in user, or None for a guest."""
    user_id = request.session.get("user_id")
    return db.get(User, user_id) if user_id else None


def require_user(user: User | None = Depends(current_user)) -> User:
    if user is None:
        raise HTTPException(401, "Please sign in first.")
    return user


@router.get("/me")
def me(user: User | None = Depends(current_user)):
    return {
        "auth_enabled": auth_enabled(),
        "user": {"name": user.name, "email": user.email, "picture": user.picture} if user else None,
    }


@router.get("/auth/login")
async def login(request: Request):
    if not auth_enabled():
        raise HTTPException(503, "Google sign-in is not configured on this server.")
    return await _google().authorize_redirect(request, f"{base_url()}/api/auth/callback")


@router.get("/auth/callback")
async def callback(request: Request, db: Session = Depends(get_db)):
    if not auth_enabled():
        raise HTTPException(503, "Google sign-in is not configured on this server.")
    try:
        token = await _google().authorize_access_token(request)
    except Exception:
        # Wrong or expired state, the person pressed Cancel, etc.
        return RedirectResponse(f"{base_url()}/?login=failed")
    info = token.get("userinfo") or {}
    if not info.get("sub") or not info.get("email"):
        return RedirectResponse(f"{base_url()}/?login=failed")
    user = upsert_user(db, info["sub"], info["email"], info.get("name", ""), info.get("picture", ""))
    request.session.clear()
    request.session["user_id"] = user.id
    return RedirectResponse(f"{base_url()}/")


@router.post("/auth/logout")
def logout(request: Request):
    request.session.clear()
    return {"ok": True}
