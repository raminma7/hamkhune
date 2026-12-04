"""Platform settings and feature switches (administration), and the public configuration the web app reads."""

from typing import Annotated, Any

from fastapi import APIRouter, Path, Request
from pydantic import BaseModel, Field
from sqlalchemy import select

from app.core.config import LOCALES
from app.core.deps import Db, Principal, client_ip, require, require_fresh
from app.core.errors import ApiError, not_found
from app.models import Country, FeatureFlag, PlatformSetting
from app.models.base import utcnow
from app.services.audit import audit
from app.services.geoip import get_geoip
from app.services.registry import (
    FEATURES,
    FEATURES_BY_KEY,
    SETTINGS,
    SETTINGS_BY_KEY,
    all_settings,
    clean_value,
    commercial_ready,
    is_enabled,
)

public = APIRouter(tags=["config"])
admin = APIRouter(prefix="/admin", tags=["admin-config"])


@public.get("/config")
async def config(db: Db):
    values = await all_settings(db)
    return {
        "locales": list(LOCALES),
        "settings": {s.key: values[s.key] for s in SETTINGS if s.public},
        "features": [f.key for f in FEATURES if await is_enabled(db, f.key)],
        # Whether "find my city from my internet address" can be offered (the setting is on and a database exists).
        "ip_location": bool(values["discovery.ip_location"]) and get_geoip() is not None,
    }


# ---------- settings ----------


@admin.get("/settings")
async def get_settings_(db: Db, p: Principal = require("settings.manage")):
    values = await all_settings(db)
    rows = {r.key: r for r in (await db.execute(select(PlatformSetting))).scalars()}
    return [
        {
            "key": s.key,
            "type": s.type,
            "group": s.group,
            "public": s.public,
            "min": s.min,
            "max": s.max,
            "default": s.default,
            "value": values[s.key],
            "updated_at": rows[s.key].updated_at if s.key in rows else None,
        }
        for s in SETTINGS
    ]


class SettingsIn(BaseModel):
    values: dict[str, Any] = Field(max_length=50)


@admin.put("/settings")
async def put_settings(body: SettingsIn, request: Request, db: Db, p: Principal = require_fresh("settings.manage")):
    unknown = [k for k in body.values if k not in SETTINGS_BY_KEY]
    if unknown:
        raise ApiError(422, "unknown_setting", "Unknown setting.", field=unknown[0])
    clean = {k: clean_value(SETTINGS_BY_KEY[k], v) for k, v in body.values.items()}
    current = await all_settings(db)
    changed = {k: [current[k], v] for k, v in clean.items() if current[k] != v}
    for k, (_, v) in changed.items():
        row = await db.get(PlatformSetting, k)
        if row is None:
            db.add(PlatformSetting(key=k, value=v, updated_by=p.user.id, updated_at=utcnow()))
        else:
            row.value, row.updated_by = v, p.user.id
    if "analytics.timezone" in changed:
        from app.services.analytics import forget_zone  # noqa: PLC0415

        forget_zone()
    if changed:
        audit(db, "settings.updated", actor_id=p.user.id, target_type="settings", ip=client_ip(request), changes=changed)
        await db.commit()
    return await get_settings_(db, p)


# ---------- features ----------


async def _feature_out(db, key: str, row: FeatureFlag | None) -> dict:
    f = FEATURES_BY_KEY[key]
    return {
        "key": key,
        "paid": f.paid,
        "commercial_ready": (not f.paid) or await commercial_ready(db, key),
        "enabled": bool(row and row.enabled),
        "country_codes": row.country_codes if row else None,
        "updated_at": row.updated_at if row else None,
    }


@admin.get("/features")
async def list_features(db: Db, p: Principal = require("features.manage")):
    rows = {r.key: r for r in (await db.execute(select(FeatureFlag))).scalars()}
    return [await _feature_out(db, f.key, rows.get(f.key)) for f in FEATURES]


class FeatureIn(BaseModel):
    enabled: bool
    # None: every country. A list: only these (ISO codes of countries added in Geography).
    country_codes: list[Annotated[str, Field(pattern=r"^[A-Z]{2}$")]] | None = Field(default=None, max_length=300)


@admin.put("/features/{key}")
async def put_feature(
    body: FeatureIn,
    request: Request,
    db: Db,
    key: Annotated[str, Path(max_length=64)],
    p: Principal = require("features.manage"),
):
    f = FEATURES_BY_KEY.get(key)
    if f is None:
        raise not_found("Feature")
    if body.enabled and f.paid and not await commercial_ready(db, key):
        raise ApiError(409, "commercial_not_configured", "Paid features stay off until their commercial configuration exists.")
    codes = sorted(set(body.country_codes)) if body.country_codes else None
    if codes:
        known = set((await db.execute(select(Country.code).where(Country.code.in_(codes)))).scalars())
        missing = [c for c in codes if c not in known]
        if missing:
            raise ApiError(422, "unknown_country", "Add these countries in Geography first.", field="country_codes", codes=missing)
    row = await db.get(FeatureFlag, key)
    before = await _feature_out(db, key, row)
    if row is None:
        row = FeatureFlag(key=key)
        db.add(row)
    row.enabled, row.country_codes, row.updated_by, row.updated_at = body.enabled, codes, p.user.id, utcnow()
    if (before["enabled"], before["country_codes"]) != (body.enabled, codes):
        audit(
            db,
            "feature.updated",
            actor_id=p.user.id,
            target_type="feature",
            target_id=key,
            ip=client_ip(request),
            enabled=body.enabled,
            country_codes=codes,
        )
    await db.commit()
    return await _feature_out(db, key, row)
