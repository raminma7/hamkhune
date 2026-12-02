import uuid

from fastapi import APIRouter, Request
from pydantic import BaseModel, Field
from sqlalchemy import select

from app.core import ratelimit
from app.core.config import get_settings
from app.core.deps import CurrentSession, CurrentUser, Db, client_ip
from app.core.errors import ApiError, not_found
from app.core.security import hash_password, verify_password
from app.models import City, Country, Session
from app.models.base import utcnow
from app.schemas import EmailChangeIn, PasswordIn, ProfileIn, SessionOut, UserOut
from app.services import email as mail
from app.services.audit import audit
from app.services.auth import check_password, issue_email_token, revoke_sessions
from app.services.notifications import notify
from app.services.search import visible_cities
from app.services.users import user_out

router = APIRouter(prefix="/me", tags=["me"])


@router.get("", response_model=UserOut)
async def me(pair: CurrentSession, db: Db):
    return await user_out(db, pair[1], pair[0], own=True)


@router.patch("", response_model=UserOut)
async def update_profile(body: ProfileIn, pair: CurrentSession, db: Db):
    sess, user = pair
    changed = body.model_dump(exclude_none=True)
    for k, v in changed.items():
        setattr(user, k, v)
    if changed:
        await db.commit()
    return await user_out(db, user, sess, own=True)


class LocationIn(BaseModel):
    # ISO code of an enabled country, or None to forget the saved place.
    country: str | None = Field(default=None, pattern=r"^[A-Za-z]{2}$")
    city_id: uuid.UUID | None = None


@router.put("/location", response_model=UserOut)
async def set_location(body: LocationIn, pair: CurrentSession, db: Db):
    """Saves the place the person wants to see first. Only public places; the city must be in the country."""
    sess, user = pair
    if body.country is None:
        if body.city_id is not None:
            raise ApiError(422, "invalid_input", "Choose the country too.", field="country")
        user.home_country_id = user.home_city_id = None
    else:
        country = (await db.execute(select(Country).where(Country.code == body.country.upper(), Country.enabled))).scalar_one_or_none()
        if country is None:
            raise ApiError(404, "place_not_found", "This place isn't available.", field="country")
        city_id = None
        if body.city_id is not None:
            city = (await db.execute(visible_cities().where(City.id == body.city_id))).scalar_one_or_none()
            if city is None or city.country_id != country.id:
                raise ApiError(404, "place_not_found", "This place isn't available.", field="city_id")
            city_id = city.id
        user.home_country_id, user.home_city_id = country.id, city_id
    await db.commit()
    return await user_out(db, user, sess, own=True)


@router.post("/password", status_code=204)
async def change_password(body: PasswordIn, request: Request, pair: CurrentSession, db: Db):
    sess, user = pair
    await ratelimit.hit(f"password:{user.id}", get_settings().rl_login)
    if not verify_password(body.current_password, user.password_hash):
        raise ApiError(400, "wrong_password", "The current password is wrong.", field="current_password")
    check_password(body.new_password, field="new_password")
    user.password_hash = hash_password(body.new_password)
    user.password_changed_at = utcnow()
    signed_out = await revoke_sessions(db, user.id, keep=sess.id)
    audit(
        db, "user.password_changed", actor_id=user.id, target_type="user", target_id=user.id, ip=client_ip(request), signed_out=signed_out
    )
    await notify(db, user, "account.password_changed", link="/account/security")
    await db.commit()
    await mail.send(user.email, "password_changed", user.locale, name=user.display_name)


@router.post("/email", status_code=202)
async def request_email_change(body: EmailChangeIn, request: Request, user: CurrentUser, db: Db):
    s = get_settings()
    await ratelimit.hit(f"email:change:{user.id}", s.rl_email)
    if not verify_password(body.password, user.password_hash):
        raise ApiError(400, "wrong_password", "The password is wrong.", field="password")
    new_email = body.new_email.lower()
    if new_email == user.email:
        raise ApiError(422, "same_email", "This is already your email.", field="new_email")
    # Whether the address belongs to someone else is only checked on confirmation, so this can't reveal accounts.
    token = await issue_email_token(db, user, "email_change", new_email=new_email)
    audit(db, "user.email_change_requested", actor_id=user.id, target_type="user", target_id=user.id, ip=client_ip(request))
    await db.commit()
    await mail.send(
        new_email,
        "email_change",
        user.locale,
        name=user.display_name,
        link=mail.link(f"/confirm-email?token={token}", user.locale),
        hours=s.email_change_ttl_hours,
    )
    return {"status": "sent"}


@router.get("/sessions", response_model=list[SessionOut])
async def sessions(pair: CurrentSession, db: Db):
    sess, user = pair
    rows = (
        await db.execute(
            select(Session)
            .where(Session.user_id == user.id, Session.revoked_at.is_(None), Session.expires_at > utcnow())
            .order_by(Session.last_seen_at.desc())
        )
    ).scalars()
    return [
        SessionOut(id=r.id, ip=r.ip, user_agent=r.user_agent, created_at=r.created_at, last_seen_at=r.last_seen_at, current=r.id == sess.id)
        for r in rows
    ]


@router.delete("/sessions/{session_id}", status_code=204)
async def revoke_session(session_id: uuid.UUID, request: Request, pair: CurrentSession, db: Db):
    _, user = pair
    row = await db.get(Session, session_id)
    # Another person's session looks exactly like a missing one.
    if row is None or row.user_id != user.id or row.revoked_at is not None:
        raise not_found("Session")
    row.revoked_at = utcnow()
    audit(db, "user.session_revoked", actor_id=user.id, target_type="session", target_id=row.id, ip=client_ip(request))
    await db.commit()


@router.post("/sessions/revoke-others")
async def revoke_other_sessions(request: Request, pair: CurrentSession, db: Db):
    sess, user = pair
    n = await revoke_sessions(db, user.id, keep=sess.id)
    audit(db, "user.sessions_revoked", actor_id=user.id, target_type="user", target_id=user.id, ip=client_ip(request), count=n)
    await db.commit()
    return {"revoked": n}
