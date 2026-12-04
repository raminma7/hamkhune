from fastapi import APIRouter, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.core import ratelimit
from app.core.config import get_settings
from app.core.deps import CurrentSession, Db, client_ip, load_session
from app.core.errors import ApiError
from app.core.security import hash_password, needs_rehash, verify_password
from app.models import User
from app.models.base import utcnow
from app.schemas import EmailIn, LoginIn, RegisterIn, ResetIn, TokenIn, UserOut
from app.services import email as mail
from app.services import engagement, mfa, trust
from app.services.audit import audit
from app.services.auth import (
    check_password,
    clear_session_cookie,
    consume_email_token,
    issue_email_token,
    revoke_sessions,
    start_session,
)
from app.services.notifications import send_outgoing
from app.services.rbac import effective_permissions, grant_default_roles
from app.services.registry import get_setting
from app.services.users import user_out

router = APIRouter(prefix="/auth", tags=["auth"])

# One answer whether or not an account exists, so these endpoints can't be used to discover accounts.
SENT = {"status": "sent"}


async def _send_verification(user: User, token: str) -> None:
    """Call after the commit that stored the token."""
    await mail.send(
        user.email,
        "verify",
        user.locale,
        name=user.display_name,
        link=mail.link(f"/verify-email?token={token}", user.locale),
        hours=get_settings().verify_token_ttl_hours,
    )


@router.post("/register", status_code=202)
async def register(body: RegisterIn, request: Request, db: Db):
    s = get_settings()
    await trust.limit(db, f"register:{client_ip(request)}", s.rl_register, ip=client_ip(request))
    if not await get_setting(db, "registration.open"):
        raise ApiError(403, "registration_closed", "New sign-ups are closed for now.")
    check_password(body.password)
    email = body.email.lower()
    existing = (await db.execute(select(User).where(User.email == email))).scalar_one_or_none()
    if existing is not None:
        # Already registered: an unverified account gets a fresh link; a verified one gets nothing. Same answer.
        if not existing.is_verified:
            token = await issue_email_token(db, existing, "verify")
            await db.commit()
            await _send_verification(existing, token)
        return SENT
    user = User(email=email, password_hash=hash_password(body.password), display_name=body.display_name, locale=body.locale)
    db.add(user)
    try:
        await db.flush()
    except IntegrityError:  # registered at the same moment by another request
        await db.rollback()
        return SENT
    await grant_default_roles(db, user.id)
    await trust.record_signup(db, client_ip(request), user)
    await engagement.attach_referral(db, user, body.ref)
    token = await issue_email_token(db, user, "verify")
    audit(db, "user.registered", actor_id=user.id, target_type="user", target_id=user.id, ip=client_ip(request))
    await db.commit()
    await _send_verification(user, token)
    return SENT


@router.post("/resend-verification", status_code=202)
async def resend_verification(body: EmailIn, request: Request, db: Db):
    s = get_settings()
    email = body.email.lower()
    await ratelimit.hit(f"email:ip:{client_ip(request)}", s.rl_email)
    await ratelimit.hit(f"email:verify:{email}", s.rl_email)
    user = (await db.execute(select(User).where(User.email == email))).scalar_one_or_none()
    if user is not None and not user.is_verified and user.status == "active":
        token = await issue_email_token(db, user, "verify")
        await db.commit()
        await _send_verification(user, token)
    return SENT


@router.post("/verify-email", response_model=UserOut)
async def verify_email(body: TokenIn, request: Request, response: Response, db: Db):
    row = await consume_email_token(db, body.token, "verify")
    user = await db.get(User, row.user_id, with_for_update=True)
    if user.status != "active":
        raise ApiError(403, "account_suspended", "This account is suspended.")
    out: list = []
    if not user.is_verified:
        user.email_verified_at = utcnow()
        audit(db, "user.email_verified", actor_id=user.id, target_type="user", target_id=user.id, ip=client_ip(request))
        out = await engagement.confirm_referral(db, user)
    sess = await start_session(db, request, response, user)
    code = await _admin_code(db, user, sess, request)
    await db.commit()
    await send_outgoing(out)
    if code:
        await mfa.send(user, code, "sign_in")
    return await user_out(db, user, sess, own=True)


async def _admin_code(db, user: User, sess, request: Request) -> str | None:
    """An administrator's new session needs the emailed code before any administrative permission works."""
    _, _, pending = await effective_permissions(db, user, sess)
    return await mfa.issue(db, user, sess, "sign_in", client_ip(request)) if pending else None


@router.post("/login", response_model=UserOut)
async def login(body: LoginIn, request: Request, response: Response, db: Db):
    s = get_settings()
    email = body.email.lower()
    await ratelimit.hit(f"login:ip:{client_ip(request)}", s.rl_login)
    locked = await ratelimit.login_locked(email)
    if locked:
        raise ApiError(429, "account_locked", "Too many failed attempts. Try again later.", retry_after=locked)
    user = (await db.execute(select(User).where(User.email == email))).scalar_one_or_none()
    if not verify_password(body.password, user.password_hash if user else None):
        await ratelimit.record_login_failure(email)
        if user is not None:
            audit(db, "user.login_failed", actor_id=user.id, target_type="user", target_id=user.id, ip=client_ip(request))
            await db.commit()
        raise ApiError(401, "invalid_credentials", "The email or password is wrong.")
    if user.status != "active":
        raise ApiError(403, "account_suspended", "This account is suspended.")
    await ratelimit.clear_login_failures(email)
    if needs_rehash(user.password_hash):
        user.password_hash = hash_password(body.password)
    sess = await start_session(db, request, response, user)
    audit(db, "user.login", actor_id=user.id, target_type="user", target_id=user.id, ip=client_ip(request))
    code = await _admin_code(db, user, sess, request)
    await db.commit()
    if code:
        await mfa.send(user, code, "sign_in")
    return await user_out(db, user, sess, own=True)


@router.post("/logout", status_code=204)
async def logout(request: Request, response: Response, db: Db):
    loaded = await load_session(request, db)
    if loaded is not None:
        loaded[0].revoked_at = utcnow()
        await db.commit()
    clear_session_cookie(response)
    response.status_code = 204
    return response


@router.post("/forgot-password", status_code=202)
async def forgot_password(body: EmailIn, request: Request, db: Db):
    s = get_settings()
    email = body.email.lower()
    await ratelimit.hit(f"email:ip:{client_ip(request)}", s.rl_email)
    await ratelimit.hit(f"email:reset:{email}", s.rl_email)
    user = (await db.execute(select(User).where(User.email == email))).scalar_one_or_none()
    if user is not None and user.status == "active":
        token = await issue_email_token(db, user, "reset")
        audit(db, "user.password_reset_requested", actor_id=user.id, target_type="user", target_id=user.id, ip=client_ip(request))
        await db.commit()
        await mail.send(
            user.email,
            "reset",
            user.locale,
            name=user.display_name,
            link=mail.link(f"/reset-password?token={token}", user.locale),
            minutes=s.reset_token_ttl_minutes,
        )
    return SENT


@router.post("/reset-password", status_code=204)
async def reset_password(body: ResetIn, request: Request, db: Db):
    check_password(body.password)
    row = await consume_email_token(db, body.token, "reset")
    user = await db.get(User, row.user_id, with_for_update=True)
    if user.status != "active":
        raise ApiError(403, "account_suspended", "This account is suspended.")
    user.password_hash = hash_password(body.password)
    user.password_changed_at = utcnow()
    # The link proves control of the inbox, so it also confirms the address.
    if not user.is_verified:
        user.email_verified_at = utcnow()
    await revoke_sessions(db, user.id)
    await ratelimit.clear_login_failures(user.email)
    audit(db, "user.password_reset", actor_id=user.id, target_type="user", target_id=user.id, ip=client_ip(request))
    await db.commit()
    await mail.send(user.email, "password_changed", user.locale, name=user.display_name)


class CodeSendIn(BaseModel):
    purpose: str = Field(default="sign_in", pattern="^(sign_in|step_up)$")


class CodeIn(CodeSendIn):
    code: str = Field(min_length=6, max_length=12)


@router.post("/mfa/send", status_code=202)
async def mfa_send(body: CodeSendIn, request: Request, pair: CurrentSession, db: Db):
    """Emails a new code: to finish an administrator's sign-in, or to confirm a sensitive action (for administrators,
    and since Phase 7 for anyone moving money, e.g. an organizer approving a refund or opening a payout account)."""
    sess, user = pair
    _, _, pending = await effective_permissions(db, user, sess)
    if body.purpose == "sign_in" and not pending:
        raise ApiError(409, "mfa_not_needed", "No code is needed.")
    if body.purpose != "sign_in" and not user.is_verified:
        raise ApiError(403, "email_not_verified", "Confirm your email address to continue.")
    code = await mfa.issue(db, user, sess, body.purpose, client_ip(request))
    await db.commit()
    await mfa.send(user, code, body.purpose)
    return SENT


@router.post("/mfa/verify", response_model=UserOut)
async def mfa_verify(body: CodeIn, request: Request, pair: CurrentSession, db: Db):
    sess, user = pair
    await ratelimit.hit(f"mfa:verify:{client_ip(request)}", get_settings().rl_login)
    await mfa.verify(db, user, sess, body.code, body.purpose, client_ip(request))
    await db.commit()
    return await user_out(db, user, sess, own=True)


@router.post("/confirm-email-change", response_model=UserOut)
async def confirm_email_change(body: TokenIn, request: Request, db: Db):
    row = await consume_email_token(db, body.token, "email_change")
    user = await db.get(User, row.user_id, with_for_update=True)
    if user.status != "active":
        raise ApiError(403, "account_suspended", "This account is suspended.")
    new_email = (row.new_email or "").lower()
    taken = (await db.execute(select(User.id).where(User.email == new_email, User.id != user.id))).first()
    if not new_email or taken:
        raise ApiError(409, "email_taken", "This address is already used by another account.")
    old_email = user.email
    user.email = new_email
    user.email_verified_at = utcnow()
    audit(db, "user.email_changed", actor_id=user.id, target_type="user", target_id=user.id, ip=client_ip(request))
    await db.commit()
    await mail.send(old_email, "email_changed", user.locale, name=user.display_name, new_email=new_email)
    return await user_out(db, user, None, own=True)
