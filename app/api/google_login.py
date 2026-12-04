"""Optional invitation and Google endpoints; absent entirely when the flag is off."""

import hmac
import time

from fastapi import APIRouter, Depends, Header, HTTPException, Request, Response
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from pydantic import BaseModel, ConfigDict, Field

from app.api.employment import Confirm
from app.core.auth import csrf_for, digest, hasher, write_access
from app.repositories.database import audit, connection
from app.security.policy import authorize_feature
from app.services import feature_actions, google_login, invitations

router = APIRouter(prefix="/api/auth", tags=["Invited sign-in"])
CLAIM = "aido_invite_claim"
OAUTH = "aido_oauth_state"


class Token(BaseModel):
    model_config = ConfigDict(extra="forbid")
    token: str = Field(min_length=1, max_length=128)


class NewPassword(BaseModel):
    model_config = ConfigDict(extra="forbid")
    password: str = Field(min_length=8, max_length=256)


@router.post("/invites/validate")
def validate(body: Token, response: Response):
    with connection() as db:
        db.execute("BEGIN IMMEDIATE")
        raw, data = invitations.claim(db, body.token)
    response.set_cookie(
        CLAIM, raw, max_age=900, httponly=True, secure=True, samesite="lax", path="/api/auth"
    )
    response.headers["Referrer-Policy"] = "no-referrer"
    return {**data, "csrf_token": csrf_for(raw)}


@router.post("/invites/password")
def password(
    body: NewPassword,
    request: Request,
    response: Response,
    csrf: str | None = Header(default=None, alias="X-CSRF-Token"),
):
    raw = request.cookies.get(CLAIM, "")
    if not raw or not hmac.compare_digest(csrf or "", csrf_for(raw)):
        raise HTTPException(403, "Invitation validation required.")
    with connection() as db:
        _, user = invitations.claimed(db, raw)
    invitations.throttle(user["email"], request.client.host if request.client else "unknown")
    with connection() as db:
        db.execute("BEGIN IMMEDIATE")
        invitation, user = invitations.claimed(db, raw)
        if not invitations.login_policy(db, user)["allow_password"]:
            raise HTTPException(403, "Use Google sign-in for this company.")
        from app.services.employment import check_login

        check_login(user)
        db.execute(
            "UPDATE users SET password=?,password_set=1 WHERE id=?",
            (hasher.hash(body.password), user["id"]),
        )
        invitations.consume(db, invitation, user)
        audit(db, None, user["id"], "login_succeeded", "invited_password")
        result = invitations.session(db, user, response)
    response.delete_cookie(CLAIM, path="/api/auth")
    return result


@router.get("/google/start")
def start(request: Request):
    url, cookie = google_login.start(
        request.cookies.get(CLAIM), ip=request.client.host if request.client else "unknown"
    )
    response = RedirectResponse(url, status_code=302)
    response.set_cookie(
        OAUTH,
        cookie,
        max_age=600,
        httponly=True,
        secure=True,
        samesite="lax",
        path="/api/auth/google",
    )
    return response


@router.get("/google/callback")
def callback(request: Request, code: str = "", state: str = ""):
    # Strict session cookies are deliberately absent on Google's cross-site return.
    # For explicit linking only, load a same-origin document first, then complete
    # with a same-origin fetch carrying the existing Strict session. No cookie
    # policy is weakened and the normal OIDC state/nonce/PKCE checks still run.
    if code and state and len(state) <= 128 and not request.cookies.get("session"):
        with connection() as db:
            row = db.execute(
                "SELECT link_user,expires,used FROM oauth_login_states WHERE state_hash=?",
                (invitations.hashed(state),),
            ).fetchone()
        if row and row["link_user"] and not row["used"] and row["expires"] > time.time():
            return HTMLResponse(
                '<!doctype html><html><head><meta name="referrer" content="no-referrer"><title>Complete Google sign-in</title></head><body><p id="status">Completing secure sign-in…</p><script src="/api/auth/google/continue.js" defer></script></body></html>'
            )
    return finish_callback(request, code, state)


def finish_callback(request, code, state):
    response = RedirectResponse("/", status_code=303)
    try:
        google_login.callback(
            code,
            state,
            request.cookies.get(OAUTH),
            response,
            request.cookies.get(CLAIM),
            digest(request.cookies.get("session", "")),
            request.client.host if request.client else "unknown",
        )
    except HTTPException as exc:
        if exc.status_code >= 500:
            raise
        error = (
            "email_mismatch"
            if exc.detail == "Use the Google account matching your invitation."
            else "google_unavailable"
        )
        response = RedirectResponse("/login?error=" + error, status_code=303)
    response.delete_cookie(OAUTH, path="/api/auth/google")
    if response.headers["location"] == "/":
        response.delete_cookie(CLAIM, path="/api/auth")
    return response


class OAuthReturn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    code: str = Field(min_length=1, max_length=4096)
    state: str = Field(min_length=1, max_length=128)


@router.get("/google/continue.js", include_in_schema=False)
def continuation_script():
    return Response(
        """const q=new URLSearchParams(location.search);
const payload={code:q.get('code')||'',state:q.get('state')||''};
history.replaceState(null,'','/login');
fetch('/api/auth/google/complete',{method:'POST',credentials:'same-origin',
headers:{'Content-Type':'application/json'},body:JSON.stringify(payload)})
.then(async r=>{const data=await r.json();if(!r.ok)throw new Error();location.replace(data.next);})
.catch(()=>{document.getElementById('status').textContent='Sign-in could not be completed. Return to the sign-in page and try again.';});""",
        media_type="application/javascript",
        headers={"Cache-Control": "no-store"},
    )


@router.post("/google/complete", include_in_schema=False)
def complete(body: OAuthReturn, request: Request):
    result = finish_callback(request, body.code, body.state)
    response = JSONResponse({"next": result.headers["location"]})
    for key, value in result.raw_headers:
        if key == b"set-cookie":
            response.raw_headers.append((key, value))
    return response


@router.post("/google/link")
def link(request: Request, response: Response, user=Depends(write_access)):
    authorize_feature(user, "identity.link")
    url, cookie = google_login.start(
        link_user=user["id"],
        link_session=digest(request.cookies.get("session", "")),
        ip=request.client.host if request.client else "unknown",
    )
    response.set_cookie(
        OAUTH,
        cookie,
        max_age=600,
        httponly=True,
        secure=True,
        samesite="lax",
        path="/api/auth/google",
    )
    return {"url": url}


@router.post("/google/unlink/preview")
def unlink_preview(user=Depends(write_access)):
    authorize_feature(user, "identity.unlink")
    return feature_actions.propose(user, "google.unlink", {})


@router.post("/google/unlink/confirm")
def unlink(body: Confirm, user=Depends(write_access)):
    authorize_feature(user, "identity.unlink")

    def apply(db, payload):
        row = db.execute("SELECT * FROM users WHERE id=?", (user["id"],)).fetchone()
        if not row["password_set"] or not invitations.login_policy(db, row)["allow_password"]:
            raise HTTPException(409, "Set an allowed password before unlinking Google.")
        db.execute(
            "DELETE FROM user_identities WHERE user_id=? AND provider='google'", (user["id"],)
        )
        db.execute(
            "UPDATE users SET google_link_blocked=1,account_version=account_version+1 WHERE id=?",
            (user["id"],),
        )
        db.execute("DELETE FROM auth_sessions WHERE user_id=?", (user["id"],))
        audit(db, None, user["id"], "google_identity_unlinked")
        return {"sign_in_required": True}

    return feature_actions.consume(user, body.confirmation_id, "google.unlink", apply)


@router.post("/password/create")
def create_password(body: NewPassword, user=Depends(write_access)):
    with connection() as db:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute("SELECT * FROM users WHERE id=?", (user["id"],)).fetchone()
        if (
            row["password_set"]
            or not db.execute(
                "SELECT user_id FROM user_identities WHERE user_id=? AND provider='google'",
                (user["id"],),
            ).fetchone()
        ):
            raise HTTPException(409, "Use the existing password-change flow.")
        if not invitations.login_policy(db, row)["allow_password"]:
            raise HTTPException(403, "Password login is disabled for this company.")
        db.execute(
            "UPDATE users SET password=?,password_set=1,account_version=account_version+1 WHERE id=?",
            (hasher.hash(body.password), user["id"]),
        )
        db.execute("DELETE FROM auth_sessions WHERE user_id=?", (user["id"],))
        audit(db, None, user["id"], "password_created")
    return {"sign_in_required": True}
