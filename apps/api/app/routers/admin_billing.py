"""Commercial administration (Phase 6): plans and prices, promotion packages and placements, discount codes, tax rates,
subscriptions (including administrators' grants), payments and refunds, disputes, invoices, campaigns and
reconciliation.

Reading needs `billing.read`. Changing the catalogue needs `billing.configure`; anything that sets an amount (prices,
discounts, tax) also needs a fresh code. Activating a plan or campaign without payment needs `billing.grant` and a fresh
code; refunds need `billing.refund` and a fresh code. Every change writes the activity log. Nothing is created here
unless an administrator creates it, and everything starts switched off.
"""

import re
import uuid
from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Annotated, Literal

from fastapi import APIRouter, Query, Request
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import func, or_, select

from app.core.deps import Db, Principal, client_ip, require, require_fresh
from app.core.errors import ApiError, not_found
from app.models import (
    Business,
    Campaign,
    Country,
    Currency,
    DiscountCode,
    DiscountRedemption,
    Dispute,
    Event,
    Invoice,
    PackagePrice,
    Payment,
    PlacementSetting,
    Plan,
    PlanPrice,
    PromotionPackage,
    ReconciliationIssue,
    Refund,
    Region,
    Subscription,
    TaxRate,
    User,
)
from app.models.base import utcnow
from app.routers.common import like, page_bounds, paged
from app.services import billing, promotions
from app.services import events as ev
from app.services.audit import audit
from app.services.notifications import send_outgoing
from app.services.payments import provider
from app.services.privacy import mask_email

router = APIRouter(prefix="/admin/billing", tags=["admin-billing"])

KEY = re.compile(r"^[a-z0-9][a-z0-9_-]{1,47}$")


def _ip(request: Request) -> str | None:
    return client_ip(request)


async def _currency(db, currency_id: uuid.UUID) -> Currency:
    cur = await db.get(Currency, currency_id)
    if cur is None:
        raise ApiError(422, "unknown_currency", "Choose one of the currencies.", field="currency_id")
    if not billing.currency_supported(cur.code):
        raise ApiError(422, "currency_not_supported_by_provider", "This currency can't be charged yet.", field="currency_id")
    return cur


async def _country(db, country_id: uuid.UUID | None) -> Country | None:
    if country_id is None:
        return None
    c = await db.get(Country, country_id)
    if c is None:
        raise ApiError(422, "unknown_country", "Add this country in Geography first.", field="country_id")
    return c


# ---------- overview ----------


@router.get("/overview")
async def overview(db: Db, p: Principal = require("billing.read")):
    async def n(q) -> int:
        return int(await db.scalar(q) or 0)

    since = utcnow() - timedelta(days=30)
    statuses = dict((await db.execute(select(Subscription.status, func.count()).group_by(Subscription.status))).all())
    pay = dict((await db.execute(select(Payment.status, func.count()).where(Payment.created_at > since).group_by(Payment.status))).all())
    return {
        "provider": provider().name,
        "provider_configured": provider().configured,
        "ready": {k: await billing.ready(db, k) for k in ("memberships", "advertising", "event_promotion", "ticketing")},
        "subscriptions": {k: int(statuses.get(k, 0)) for k in ("trialing", "active", "past_due", "paused")},
        "payments_30d": {k: int(v) for k, v in pay.items()},
        "campaigns_pending": await n(select(func.count()).select_from(Campaign).where(Campaign.status == "pending")),
        "campaigns_live": await n(select(func.count()).select_from(Campaign).where(promotions.live_clause())),
        "disputes_open": await n(select(func.count()).select_from(Dispute).where(Dispute.closed_at.is_(None))),
        "reconciliation_open": await n(
            select(func.count()).select_from(ReconciliationIssue).where(ReconciliationIssue.resolved_at.is_(None))
        ),
        "plans": await n(select(func.count()).select_from(Plan)),
        "packages": await n(select(func.count()).select_from(PromotionPackage)),
    }


# ---------- plans ----------


class BenefitIn(BaseModel):
    en: str = Field(max_length=200)
    fa: str = Field(max_length=200)


class PlanIn(BaseModel):
    key: str = Field(max_length=48)
    name_en: str = Field(min_length=1, max_length=80)
    name_fa: str = Field(min_length=1, max_length=80)
    description_en: str = Field(default="", max_length=500)
    description_fa: str = Field(default="", max_length=500)
    is_free: bool = False
    tier: int = Field(default=0, ge=0, le=100)
    enabled: bool = False
    trial_days: int = Field(default=0, ge=0, le=365)
    limits: dict[str, int] = Field(default_factory=dict)
    benefits: list[BenefitIn] = Field(default_factory=list, max_length=20)
    promotion_credits: dict[str, int] = Field(default_factory=dict)

    @field_validator("limits")
    @classmethod
    def _limits(cls, v: dict[str, int]) -> dict[str, int]:
        for k, n in v.items():
            if k not in billing.LIMITS or n < 0 or n > 100_000:
                raise ValueError("unknown limit")
        return v

    @field_validator("promotion_credits")
    @classmethod
    def _credits(cls, v: dict[str, int]) -> dict[str, int]:
        for k, n in v.items():
            pl = promotions.PLACEMENTS_BY_KEY.get(k)
            if pl is None or not pl.available or n < 0 or n > 366 or "business" not in pl.subjects:
                raise ValueError("unknown placement")
        return {k: n for k, n in v.items() if n}


class PlanPatch(BaseModel):
    name_en: str | None = Field(default=None, min_length=1, max_length=80)
    name_fa: str | None = Field(default=None, min_length=1, max_length=80)
    description_en: str | None = Field(default=None, max_length=500)
    description_fa: str | None = Field(default=None, max_length=500)
    tier: int | None = Field(default=None, ge=0, le=100)
    enabled: bool | None = None
    trial_days: int | None = Field(default=None, ge=0, le=365)
    limits: dict[str, int] | None = None
    benefits: list[BenefitIn] | None = Field(default=None, max_length=20)
    promotion_credits: dict[str, int] | None = None

    _limits = field_validator("limits")(lambda cls, v: v if v is None else PlanIn._limits(v))  # type: ignore[arg-type]
    _credits = field_validator("promotion_credits")(lambda cls, v: v if v is None else PlanIn._credits(v))  # type: ignore[arg-type]


async def _plan_full(db, plan: Plan) -> dict:
    rows = (
        await db.execute(
            select(PlanPrice, Currency)
            .join(Currency, Currency.id == PlanPrice.currency_id)
            .where(PlanPrice.plan_id == plan.id)
            .order_by(Currency.code, PlanPrice.interval)
        )
    ).all()
    subs = await db.scalar(
        select(func.count()).select_from(Subscription).where(Subscription.plan_id == plan.id, Subscription.status.in_(billing.LIVE))
    )
    return billing.plan_out(plan) | {
        "enabled": plan.enabled,
        "subscriptions": subs or 0,
        "prices": [
            {
                "id": pr.id,
                "interval": pr.interval,
                "country_id": pr.country_id,
                "enabled": pr.enabled,
                **billing.money_out(pr.amount_minor, cur),
            }
            for pr, cur in rows
        ],
        "created_at": plan.created_at,
        "updated_at": plan.updated_at,
    }


@router.get("/plans")
async def list_plans(db: Db, p: Principal = require("billing.read")):
    plans = (await db.execute(select(Plan).order_by(Plan.is_free.desc(), Plan.tier, Plan.name_en))).scalars().all()
    return {"items": [await _plan_full(db, x) for x in plans], "limits": list(billing.LIMITS)}


@router.get("/plans/{plan_id}")
async def get_plan(plan_id: uuid.UUID, db: Db, p: Principal = require("billing.read")):
    plan = await db.get(Plan, plan_id)
    if plan is None:
        raise not_found("Plan")
    return await _plan_full(db, plan)


@router.post("/plans", status_code=201)
async def create_plan(body: PlanIn, request: Request, db: Db, p: Principal = require("billing.configure")):
    if not KEY.match(body.key):
        raise ApiError(422, "invalid_input", "Use lower-case letters, digits, - and _.", field="key")
    if await db.scalar(select(Plan.id).where(Plan.key == body.key)):
        raise ApiError(409, "duplicate_key", "This key is taken.", field="key")
    if body.is_free and await db.scalar(select(Plan.id).where(Plan.is_free)):
        raise ApiError(409, "free_plan_exists", "There is already a free plan.", field="is_free")
    data = body.model_dump()
    data["benefits"] = [b.model_dump() for b in body.benefits]
    if body.is_free:
        data["trial_days"], data["promotion_credits"] = 0, {}
    plan = Plan(**data)
    db.add(plan)
    await db.flush()
    audit(
        db,
        "billing.plan_created",
        actor_id=p.user.id,
        target_type="plan",
        target_id=plan.id,
        ip=_ip(request),
        key=plan.key,
        enabled=plan.enabled,
    )
    await db.commit()
    return await _plan_full(db, plan)


@router.patch("/plans/{plan_id}")
async def update_plan(plan_id: uuid.UUID, body: PlanPatch, request: Request, db: Db, p: Principal = require("billing.configure")):
    plan = await db.get(Plan, plan_id)
    if plan is None:
        raise not_found("Plan")
    changes = body.model_dump(exclude_unset=True)
    if "benefits" in changes and body.benefits is not None:
        changes["benefits"] = [b.model_dump() for b in body.benefits]
    if plan.is_free:
        changes.pop("trial_days", None)
        changes.pop("promotion_credits", None)
    for k, v in changes.items():
        if v is not None:
            setattr(plan, k, v)
    if {"name_en", "name_fa"} & changes.keys():
        plan.provider_product_id = None  # a new product name at the provider next time
    audit(db, "billing.plan_updated", actor_id=p.user.id, target_type="plan", target_id=plan.id, ip=_ip(request), changes=sorted(changes))
    await db.commit()
    return await _plan_full(db, plan)


@router.delete("/plans/{plan_id}", status_code=204)
async def delete_plan(plan_id: uuid.UUID, request: Request, db: Db, p: Principal = require("billing.configure")):
    plan = await db.get(Plan, plan_id)
    if plan is None:
        raise not_found("Plan")
    if await db.scalar(select(Subscription.id).where(Subscription.plan_id == plan.id).limit(1)):
        raise ApiError(409, "in_use", "Businesses have had this plan; switch it off instead.")
    audit(db, "billing.plan_deleted", actor_id=p.user.id, target_type="plan", target_id=plan.id, ip=_ip(request), key=plan.key)
    await db.delete(plan)
    await db.commit()


class PriceIn(BaseModel):
    interval: Literal["month", "year"]
    currency_id: uuid.UUID
    country_id: uuid.UUID | None = None
    amount_minor: int = Field(gt=0, le=10**12)
    enabled: bool = False


class PricePatch(BaseModel):
    amount_minor: int | None = Field(default=None, gt=0, le=10**12)
    enabled: bool | None = None


@router.post("/plans/{plan_id}/prices", status_code=201)
async def add_plan_price(plan_id: uuid.UUID, body: PriceIn, request: Request, db: Db, p: Principal = require_fresh("billing.configure")):
    plan = await db.get(Plan, plan_id)
    if plan is None:
        raise not_found("Plan")
    if plan.is_free:
        raise ApiError(409, "free_plan_has_no_price", "The free plan has no price.")
    await _currency(db, body.currency_id)
    await _country(db, body.country_id)
    dup = select(PlanPrice.id).where(
        PlanPrice.plan_id == plan.id,
        PlanPrice.interval == body.interval,
        PlanPrice.currency_id == body.currency_id,
        PlanPrice.country_id.is_(None) if body.country_id is None else PlanPrice.country_id == body.country_id,
    )
    if await db.scalar(dup):
        raise ApiError(409, "duplicate_price", "This plan already has a price for this interval, currency and country.")
    pr = PlanPrice(plan_id=plan.id, **body.model_dump())
    db.add(pr)
    await db.flush()
    audit(
        db,
        "billing.price_created",
        actor_id=p.user.id,
        target_type="plan",
        target_id=plan.id,
        ip=_ip(request),
        price=pr.id,
        amount_minor=pr.amount_minor,
        interval=pr.interval,
        enabled=pr.enabled,
    )
    await db.commit()
    return await _plan_full(db, plan)


@router.patch("/prices/{price_id}")
async def update_plan_price(
    price_id: uuid.UUID, body: PricePatch, request: Request, db: Db, p: Principal = require_fresh("billing.configure")
):
    pr = await db.get(PlanPrice, price_id)
    if pr is None:
        raise not_found("Price")
    before = pr.amount_minor
    if body.amount_minor is not None:
        pr.amount_minor = body.amount_minor  # existing subscriptions keep their price until they change plan
    if body.enabled is not None:
        pr.enabled = body.enabled
    audit(
        db,
        "billing.price_updated",
        actor_id=p.user.id,
        target_type="plan",
        target_id=pr.plan_id,
        ip=_ip(request),
        price=pr.id,
        amount_from=before,
        amount_to=pr.amount_minor,
        enabled=pr.enabled,
    )
    await db.commit()
    return await _plan_full(db, await db.get(Plan, pr.plan_id))


@router.delete("/prices/{price_id}", status_code=204)
async def delete_plan_price(price_id: uuid.UUID, request: Request, db: Db, p: Principal = require_fresh("billing.configure")):
    pr = await db.get(PlanPrice, price_id)
    if pr is None:
        raise not_found("Price")
    if await db.scalar(select(Subscription.id).where(or_(Subscription.price_id == pr.id, Subscription.pending_price_id == pr.id)).limit(1)):
        raise ApiError(409, "in_use", "Subscriptions use this price; switch it off instead.")
    audit(db, "billing.price_deleted", actor_id=p.user.id, target_type="plan", target_id=pr.plan_id, ip=_ip(request), price=pr.id)
    await db.delete(pr)
    await db.commit()


# ---------- placements and packages ----------


class PlacementIn(BaseModel):
    enabled: bool
    max_live: int = Field(ge=1, le=50)
    priority: int = Field(default=0, ge=0, le=100)


@router.get("/placements")
async def list_placements(db: Db, p: Principal = require("billing.read")):
    out = []
    for pl in promotions.PLACEMENTS:
        st = await promotions.setting(db, pl.key)
        live = await db.scalar(select(func.count()).select_from(Campaign).where(promotions.live_clause(), Campaign.placement == pl.key))
        out.append(
            {
                "key": pl.key,
                "target": pl.target,
                "subjects": list(pl.subjects),
                "available": pl.available,
                "enabled": st.enabled,
                "max_live": st.max_live,
                "priority": st.priority,
                "live": live or 0,
            }
        )
    return {"items": out}


@router.put("/placements/{key}")
async def put_placement(key: str, body: PlacementIn, request: Request, db: Db, p: Principal = require("billing.configure")):
    pl = promotions.placement(key)
    if body.enabled and not pl.available:
        raise ApiError(409, "placement_unavailable", "This placement can't be switched on yet (the newsletter comes in a later phase).")
    row = await db.get(PlacementSetting, key)
    if row is None:
        row = PlacementSetting(key=key)
        db.add(row)
    row.enabled, row.max_live, row.priority, row.updated_by = body.enabled, body.max_live, body.priority, p.user.id
    audit(db, "billing.placement_updated", actor_id=p.user.id, target_type="placement", target_id=key, ip=_ip(request), **body.model_dump())
    await db.commit()
    return await list_placements(db, p)


class PackageIn(BaseModel):
    placement: str = Field(max_length=32)
    subject: Literal["business", "event"]
    name_en: str = Field(min_length=1, max_length=80)
    name_fa: str = Field(min_length=1, max_length=80)
    description_en: str = Field(default="", max_length=500)
    description_fa: str = Field(default="", max_length=500)
    duration_days: int = Field(ge=1, le=366)
    enabled: bool = False
    sort_order: int = Field(default=0, ge=0, le=1000)


class PackagePatch(BaseModel):
    name_en: str | None = Field(default=None, min_length=1, max_length=80)
    name_fa: str | None = Field(default=None, min_length=1, max_length=80)
    description_en: str | None = Field(default=None, max_length=500)
    description_fa: str | None = Field(default=None, max_length=500)
    duration_days: int | None = Field(default=None, ge=1, le=366)
    enabled: bool | None = None
    sort_order: int | None = Field(default=None, ge=0, le=1000)


async def _package_full(db, pkg: PromotionPackage) -> dict:
    rows = (
        await db.execute(
            select(PackagePrice, Currency)
            .join(Currency, Currency.id == PackagePrice.currency_id)
            .where(PackagePrice.package_id == pkg.id)
            .order_by(Currency.code)
        )
    ).all()
    return promotions.package_out(pkg) | {
        "prices": [
            {"id": pr.id, "country_id": pr.country_id, "enabled": pr.enabled, **billing.money_out(pr.amount_minor, cur)} for pr, cur in rows
        ],
        "available": promotions.PLACEMENTS_BY_KEY[pkg.placement].available if pkg.placement in promotions.PLACEMENTS_BY_KEY else False,
    }


@router.get("/packages")
async def list_packages(db: Db, p: Principal = require("billing.read")):
    rows = (
        (
            await db.execute(
                select(PromotionPackage).order_by(PromotionPackage.subject, PromotionPackage.sort_order, PromotionPackage.name_en)
            )
        )
        .scalars()
        .all()
    )
    return {"items": [await _package_full(db, x) for x in rows]}


@router.post("/packages", status_code=201)
async def create_package(body: PackageIn, request: Request, db: Db, p: Principal = require("billing.configure")):
    pl = promotions.placement(body.placement)
    if body.subject not in pl.subjects:
        raise ApiError(422, "invalid_input", "This placement isn't for this kind of item.", field="subject")
    if body.enabled and not pl.available:
        raise ApiError(409, "placement_unavailable", "This placement can't be sold yet.")
    pkg = PromotionPackage(**body.model_dump())
    db.add(pkg)
    await db.flush()
    audit(
        db,
        "billing.package_created",
        actor_id=p.user.id,
        target_type="package",
        target_id=pkg.id,
        ip=_ip(request),
        placement=pkg.placement,
        days=pkg.duration_days,
        enabled=pkg.enabled,
    )
    await db.commit()
    return await _package_full(db, pkg)


@router.patch("/packages/{package_id}")
async def update_package(package_id: uuid.UUID, body: PackagePatch, request: Request, db: Db, p: Principal = require("billing.configure")):
    pkg = await db.get(PromotionPackage, package_id)
    if pkg is None:
        raise not_found("Package")
    changes = body.model_dump(exclude_unset=True)
    if changes.get("enabled") and not promotions.placement(pkg.placement).available:
        raise ApiError(409, "placement_unavailable", "This placement can't be sold yet.")
    for k, v in changes.items():
        if v is not None:
            setattr(pkg, k, v)
    if {"name_en", "name_fa"} & changes.keys():
        pkg.provider_product_id = None
    audit(
        db, "billing.package_updated", actor_id=p.user.id, target_type="package", target_id=pkg.id, ip=_ip(request), changes=sorted(changes)
    )
    await db.commit()
    return await _package_full(db, pkg)


@router.delete("/packages/{package_id}", status_code=204)
async def delete_package(package_id: uuid.UUID, request: Request, db: Db, p: Principal = require("billing.configure")):
    pkg = await db.get(PromotionPackage, package_id)
    if pkg is None:
        raise not_found("Package")
    if await db.scalar(select(Campaign.id).where(Campaign.package_id == pkg.id).limit(1)):
        raise ApiError(409, "in_use", "Campaigns used this package; switch it off instead.")
    audit(db, "billing.package_deleted", actor_id=p.user.id, target_type="package", target_id=pkg.id, ip=_ip(request))
    await db.delete(pkg)
    await db.commit()


class PackagePriceIn(BaseModel):
    currency_id: uuid.UUID
    country_id: uuid.UUID | None = None
    amount_minor: int = Field(gt=0, le=10**12)
    enabled: bool = False


@router.post("/packages/{package_id}/prices", status_code=201)
async def add_package_price(
    package_id: uuid.UUID, body: PackagePriceIn, request: Request, db: Db, p: Principal = require_fresh("billing.configure")
):
    pkg = await db.get(PromotionPackage, package_id)
    if pkg is None:
        raise not_found("Package")
    await _currency(db, body.currency_id)
    await _country(db, body.country_id)
    dup = select(PackagePrice.id).where(
        PackagePrice.package_id == pkg.id,
        PackagePrice.currency_id == body.currency_id,
        PackagePrice.country_id.is_(None) if body.country_id is None else PackagePrice.country_id == body.country_id,
    )
    if await db.scalar(dup):
        raise ApiError(409, "duplicate_price", "This package already has a price for this currency and country.")
    pr = PackagePrice(package_id=pkg.id, **body.model_dump())
    db.add(pr)
    await db.flush()
    audit(
        db,
        "billing.package_price_created",
        actor_id=p.user.id,
        target_type="package",
        target_id=pkg.id,
        ip=_ip(request),
        price=pr.id,
        amount_minor=pr.amount_minor,
        enabled=pr.enabled,
    )
    await db.commit()
    return await _package_full(db, pkg)


@router.patch("/package-prices/{price_id}")
async def update_package_price(
    price_id: uuid.UUID, body: PricePatch, request: Request, db: Db, p: Principal = require_fresh("billing.configure")
):
    pr = await db.get(PackagePrice, price_id)
    if pr is None:
        raise not_found("Price")
    before = pr.amount_minor
    if body.amount_minor is not None:
        pr.amount_minor = body.amount_minor
    if body.enabled is not None:
        pr.enabled = body.enabled
    audit(
        db,
        "billing.package_price_updated",
        actor_id=p.user.id,
        target_type="package",
        target_id=pr.package_id,
        ip=_ip(request),
        price=pr.id,
        amount_from=before,
        amount_to=pr.amount_minor,
        enabled=pr.enabled,
    )
    await db.commit()
    return await _package_full(db, await db.get(PromotionPackage, pr.package_id))


@router.delete("/package-prices/{price_id}", status_code=204)
async def delete_package_price(price_id: uuid.UUID, request: Request, db: Db, p: Principal = require_fresh("billing.configure")):
    pr = await db.get(PackagePrice, price_id)
    if pr is None:
        raise not_found("Price")
    audit(
        db,
        "billing.package_price_deleted",
        actor_id=p.user.id,
        target_type="package",
        target_id=pr.package_id,
        ip=_ip(request),
        price=pr.id,
    )
    await db.delete(pr)
    await db.commit()


# ---------- discount codes ----------


class DiscountIn(BaseModel):
    code: str = Field(min_length=3, max_length=40)
    description: str = Field(default="", max_length=300)
    kind: Literal["percent", "fixed"]
    percent: Decimal | None = Field(default=None, gt=0, le=100)
    amount_minor: int | None = Field(default=None, gt=0, le=10**12)
    currency_id: uuid.UUID | None = None
    duration: Literal["once", "repeating", "forever"] = "once"
    duration_months: int | None = Field(default=None, ge=1, le=36)
    applies_to: Literal["all", "plans", "packages"] = "all"
    plan_ids: list[uuid.UUID] = Field(default_factory=list, max_length=50)
    package_ids: list[uuid.UUID] = Field(default_factory=list, max_length=50)
    country_codes: list[Annotated[str, Field(pattern=r"^[A-Z]{2}$")]] = Field(default_factory=list, max_length=300)
    first_purchase_only: bool = False
    max_redemptions: int | None = Field(default=None, ge=1, le=10**6)
    per_customer_limit: int | None = Field(default=None, ge=1, le=1000)
    trial_days: int = Field(default=0, ge=0, le=365)
    starts_at: datetime | None = None
    ends_at: datetime | None = None
    enabled: bool = False


class DiscountPatch(BaseModel):
    description: str | None = Field(default=None, max_length=300)
    max_redemptions: int | None = Field(default=None, ge=1, le=10**6)
    per_customer_limit: int | None = Field(default=None, ge=1, le=1000)
    starts_at: datetime | None = None
    ends_at: datetime | None = None
    enabled: bool | None = None


async def _discount_out(db, dc: DiscountCode) -> dict:
    used = await db.scalar(
        select(func.count())
        .select_from(DiscountRedemption)
        .where(DiscountRedemption.code_id == dc.id, DiscountRedemption.status == "redeemed")
    )
    cur = await db.get(Currency, dc.currency_id) if dc.currency_id else None
    return {
        "id": dc.id,
        "code": dc.code,
        "description": dc.description,
        "kind": dc.kind,
        "percent": str(dc.percent) if dc.percent is not None else None,
        "amount_minor": dc.amount_minor,
        "currency": cur.code if cur else None,
        "minor_units": cur.minor_units if cur else None,
        "currency_id": dc.currency_id,
        "duration": dc.duration,
        "duration_months": dc.duration_months,
        "applies_to": dc.applies_to,
        "plan_ids": dc.plan_ids,
        "package_ids": dc.package_ids,
        "country_codes": dc.country_codes,
        "first_purchase_only": dc.first_purchase_only,
        "max_redemptions": dc.max_redemptions,
        "per_customer_limit": dc.per_customer_limit,
        "trial_days": dc.trial_days,
        "starts_at": dc.starts_at,
        "ends_at": dc.ends_at,
        "enabled": dc.enabled,
        "redeemed": used or 0,
        "created_at": dc.created_at,
    }


@router.get("/discounts")
async def list_discounts(db: Db, p: Principal = require("billing.read")):
    rows = (await db.execute(select(DiscountCode).order_by(DiscountCode.created_at.desc()))).scalars().all()
    return {"items": [await _discount_out(db, x) for x in rows]}


@router.post("/discounts", status_code=201)
async def create_discount(body: DiscountIn, request: Request, db: Db, p: Principal = require_fresh("billing.configure")):
    code = billing.norm_code(body.code)
    if not re.fullmatch(r"[A-Z0-9_-]{3,40}", code):
        raise ApiError(422, "invalid_input", "Use letters, digits, - and _.", field="code")
    if await db.scalar(select(DiscountCode.id).where(DiscountCode.code == code)):
        raise ApiError(409, "duplicate_key", "This code exists.", field="code")
    if body.kind == "percent" and body.percent is None:
        raise ApiError(422, "invalid_input", "Enter the percentage.", field="percent")
    if body.kind == "fixed" and (body.amount_minor is None or body.currency_id is None):
        raise ApiError(422, "invalid_input", "Enter the amount and its currency.", field="amount_minor")
    if body.kind == "fixed":
        await _currency(db, body.currency_id)
    if body.duration == "repeating" and not body.duration_months:
        raise ApiError(422, "invalid_input", "Enter for how many months.", field="duration_months")
    if body.starts_at and body.ends_at and body.ends_at <= body.starts_at:
        raise ApiError(422, "invalid_input", "The end must be after the start.", field="ends_at")
    data = body.model_dump()
    data["code"] = code
    data["plan_ids"] = [str(x) for x in body.plan_ids]
    data["package_ids"] = [str(x) for x in body.package_ids]
    if body.kind == "percent":
        data["amount_minor"] = data["currency_id"] = None
    else:
        data["percent"] = None
    dc = DiscountCode(**data, created_by=p.user.id)
    db.add(dc)
    await db.flush()
    audit(
        db,
        "billing.discount_created",
        actor_id=p.user.id,
        target_type="discount",
        target_id=dc.id,
        ip=_ip(request),
        code=code,
        kind=dc.kind,
        enabled=dc.enabled,
    )
    await db.commit()
    return await _discount_out(db, dc)


@router.patch("/discounts/{discount_id}")
async def update_discount(
    discount_id: uuid.UUID, body: DiscountPatch, request: Request, db: Db, p: Principal = require_fresh("billing.configure")
):
    dc = await db.get(DiscountCode, discount_id)
    if dc is None:
        raise not_found("Discount")
    changes = body.model_dump(exclude_unset=True)
    for k, v in changes.items():
        setattr(dc, k, v)
    if dc.starts_at and dc.ends_at and dc.ends_at <= dc.starts_at:
        raise ApiError(422, "invalid_input", "The end must be after the start.", field="ends_at")
    audit(
        db,
        "billing.discount_updated",
        actor_id=p.user.id,
        target_type="discount",
        target_id=dc.id,
        ip=_ip(request),
        changes=sorted(changes),
        enabled=dc.enabled,
    )
    await db.commit()
    return await _discount_out(db, dc)


@router.delete("/discounts/{discount_id}", status_code=204)
async def delete_discount(discount_id: uuid.UUID, request: Request, db: Db, p: Principal = require_fresh("billing.configure")):
    dc = await db.get(DiscountCode, discount_id)
    if dc is None:
        raise not_found("Discount")
    if await db.scalar(select(DiscountRedemption.id).where(DiscountRedemption.code_id == dc.id).limit(1)):
        raise ApiError(409, "in_use", "This code was used; switch it off instead.")
    audit(db, "billing.discount_deleted", actor_id=p.user.id, target_type="discount", target_id=dc.id, ip=_ip(request), code=dc.code)
    await db.delete(dc)
    await db.commit()


# ---------- tax rates ----------


class TaxIn(BaseModel):
    country_id: uuid.UUID
    region_id: uuid.UUID | None = None
    name_en: str = Field(min_length=1, max_length=60)
    name_fa: str = Field(min_length=1, max_length=60)
    percent: Decimal = Field(gt=0, lt=100, max_digits=6, decimal_places=3)
    inclusive: bool = False
    enabled: bool = False


class TaxPatch(BaseModel):
    name_en: str | None = Field(default=None, min_length=1, max_length=60)
    name_fa: str | None = Field(default=None, min_length=1, max_length=60)
    percent: Decimal | None = Field(default=None, gt=0, lt=100, max_digits=6, decimal_places=3)
    inclusive: bool | None = None
    enabled: bool | None = None


def _tax_out(r: TaxRate) -> dict:
    return {
        "id": r.id,
        "country_id": r.country_id,
        "region_id": r.region_id,
        "name_en": r.name_en,
        "name_fa": r.name_fa,
        "percent": str(r.percent),
        "inclusive": r.inclusive,
        "enabled": r.enabled,
    }


@router.get("/tax-rates")
async def list_tax(db: Db, p: Principal = require("billing.read")):
    return {"items": [_tax_out(r) for r in (await db.execute(select(TaxRate).order_by(TaxRate.created_at))).scalars()]}


@router.post("/tax-rates", status_code=201)
async def create_tax(body: TaxIn, request: Request, db: Db, p: Principal = require_fresh("billing.configure")):
    await _country(db, body.country_id)
    if body.region_id is not None:
        reg = await db.get(Region, body.region_id)
        if reg is None or reg.country_id != body.country_id:
            raise ApiError(422, "invalid_input", "Choose a region of this country.", field="region_id")
    dup = select(TaxRate.id).where(
        TaxRate.country_id == body.country_id,
        TaxRate.enabled,
        TaxRate.region_id.is_(None) if body.region_id is None else TaxRate.region_id == body.region_id,
    )
    if body.enabled and await db.scalar(dup):
        raise ApiError(409, "duplicate_tax", "An enabled rate already applies here; switch it off first.")
    r = TaxRate(**body.model_dump())
    db.add(r)
    await db.flush()
    audit(
        db,
        "billing.tax_created",
        actor_id=p.user.id,
        target_type="tax",
        target_id=r.id,
        ip=_ip(request),
        percent=str(r.percent),
        inclusive=r.inclusive,
        enabled=r.enabled,
    )
    await db.commit()
    return _tax_out(r)


@router.patch("/tax-rates/{rate_id}")
async def update_tax(rate_id: uuid.UUID, body: TaxPatch, request: Request, db: Db, p: Principal = require_fresh("billing.configure")):
    r = await db.get(TaxRate, rate_id)
    if r is None:
        raise not_found("Tax rate")
    changes = body.model_dump(exclude_unset=True)
    if changes.get("enabled") and not r.enabled:
        dup = select(TaxRate.id).where(
            TaxRate.id != r.id,
            TaxRate.country_id == r.country_id,
            TaxRate.enabled,
            TaxRate.region_id.is_(None) if r.region_id is None else TaxRate.region_id == r.region_id,
        )
        if await db.scalar(dup):
            raise ApiError(409, "duplicate_tax", "An enabled rate already applies here; switch it off first.")
    for k, v in changes.items():
        if v is not None:
            setattr(r, k, v)
    if {"percent", "inclusive", "name_en"} & changes.keys():
        r.provider_tax_rate_id = None  # the provider's rates can't change: a new one is created next time
    audit(
        db,
        "billing.tax_updated",
        actor_id=p.user.id,
        target_type="tax",
        target_id=r.id,
        ip=_ip(request),
        changes=sorted(changes),
        percent=str(r.percent),
        enabled=r.enabled,
    )
    await db.commit()
    return _tax_out(r)


@router.delete("/tax-rates/{rate_id}", status_code=204)
async def delete_tax(rate_id: uuid.UUID, request: Request, db: Db, p: Principal = require_fresh("billing.configure")):
    r = await db.get(TaxRate, rate_id)
    if r is None:
        raise not_found("Tax rate")
    if await db.scalar(select(Payment.id).where(Payment.tax_rate_id == r.id).limit(1)):
        raise ApiError(409, "in_use", "Payments used this rate; switch it off instead.")
    audit(db, "billing.tax_deleted", actor_id=p.user.id, target_type="tax", target_id=r.id, ip=_ip(request))
    await db.delete(r)
    await db.commit()


# ---------- subscriptions ----------


async def _sub_out(db, s: Subscription) -> dict:
    b = await db.get(Business, s.business_id)
    plan = await db.get(Plan, s.plan_id)
    payer = await db.get(User, s.payer_id) if s.payer_id else None
    return {
        "id": s.id,
        "business": {"id": b.id, "name": b.name, "slug": b.slug} if b else None,
        "plan": {"id": plan.id, "key": plan.key, "name_en": plan.name_en, "name_fa": plan.name_fa},
        "status": s.status,
        "interval": s.interval,
        "source": s.source,
        "current_period_start": s.current_period_start,
        "current_period_end": s.current_period_end,
        "trial_end": s.trial_end,
        "cancel_at_period_end": s.cancel_at_period_end,
        "grace_until": s.grace_until,
        "pending_kind": s.pending_kind,
        "payer": {"id": payer.id, "name": payer.display_name, "email": mask_email(payer.email)} if payer else None,
        "note": s.note,
        "ended_at": s.ended_at,
        "ended_reason": s.ended_reason,
        "started_at": s.started_at,
    }


@router.get("/subscriptions")
async def list_subscriptions(
    db: Db,
    p: Principal = require("billing.read"),
    status: Annotated[str | None, Query(max_length=16)] = None,
    q: Annotated[str | None, Query(max_length=200)] = None,
    page: Annotated[int, Query(ge=1)] = 1,
    size: Annotated[int, Query(ge=1, le=100)] = 25,
):
    stmt = select(Subscription).join(Business, Business.id == Subscription.business_id)
    if status == "live":
        stmt = stmt.where(Subscription.status.in_(billing.LIVE))
    elif status:
        stmt = stmt.where(Subscription.status == status)
    if q:
        stmt = stmt.where(Business.name.ilike(like(q)))
    total = await db.scalar(select(func.count()).select_from(stmt.subquery()))
    off, lim = page_bounds(page, size)
    rows = (await db.execute(stmt.order_by(Subscription.created_at.desc()).offset(off).limit(lim))).scalars().all()
    return paged([await _sub_out(db, s) for s in rows], total or 0, page, size)


@router.get("/subscriptions/{sub_id}")
async def get_subscription(sub_id: uuid.UUID, db: Db, p: Principal = require("billing.read")):
    s = await db.get(Subscription, sub_id)
    if s is None:
        raise not_found("Subscription")
    pays = (await db.execute(select(Payment).where(Payment.subscription_id == s.id).order_by(Payment.created_at.desc()))).scalars().all()
    return await _sub_out(db, s) | {"payments": [await _pay_row(db, x) for x in pays]}


class GrantIn(BaseModel):
    business_id: uuid.UUID
    plan_id: uuid.UUID
    days: int = Field(ge=1, le=3660)
    note: str = Field(min_length=3, max_length=500)


@router.post("/subscriptions", status_code=201)
async def grant_subscription(body: GrantIn, request: Request, db: Db, p: Principal = require_fresh("billing.grant")):
    """An explicit, audited activation without payment (e.g. a partnership agreed outside the platform)."""
    b = await db.get(Business, body.business_id)
    plan = await db.get(Plan, body.plan_id)
    if b is None:
        raise not_found("Business")
    if plan is None:
        raise not_found("Plan")
    s = await billing.grant(db, b, plan, body.days, body.note, p.user.id)
    audit(
        db,
        "billing.subscription_granted",
        actor_id=p.user.id,
        target_type="business",
        target_id=b.id,
        ip=_ip(request),
        subscription=s.id,
        plan=plan.key,
        days=body.days,
        note=body.note,
    )
    await db.commit()
    return await _sub_out(db, s)


class ExtendIn(BaseModel):
    days: int = Field(ge=1, le=3660)
    note: str = Field(min_length=3, max_length=500)


@router.post("/subscriptions/{sub_id}/extend")
async def extend_subscription(sub_id: uuid.UUID, body: ExtendIn, request: Request, db: Db, p: Principal = require_fresh("billing.grant")):
    s = await db.get(Subscription, sub_id)
    if s is None:
        raise not_found("Subscription")
    if s.source != "admin" or s.status not in billing.LIVE:
        raise ApiError(
            409, "subscription_not_changeable", "Only an administrator's live grant can be extended; paid plans renew with the provider."
        )
    s.current_period_end = (s.current_period_end or utcnow()) + timedelta(days=body.days)
    audit(
        db,
        "billing.subscription_extended",
        actor_id=p.user.id,
        target_type="business",
        target_id=s.business_id,
        ip=_ip(request),
        subscription=s.id,
        days=body.days,
        note=body.note,
    )
    await db.commit()
    return await _sub_out(db, s)


class EndIn(BaseModel):
    note: str = Field(min_length=3, max_length=500)


@router.post("/subscriptions/{sub_id}/end")
async def end_subscription(sub_id: uuid.UUID, body: EndIn, request: Request, db: Db, p: Principal = require_fresh("billing.grant")):
    """Ends a plan now (the business returns to the free plan). Refunds are a separate action."""
    s = await db.get(Subscription, sub_id)
    if s is None or s.status not in billing.LIVE:
        raise not_found("Subscription")
    if s.provider_subscription_id:
        await provider().cancel_now(s.provider_subscription_id)
    out = await billing.expire(db, s, "admin")
    audit(
        db,
        "billing.subscription_ended",
        actor_id=p.user.id,
        target_type="business",
        target_id=s.business_id,
        ip=_ip(request),
        subscription=s.id,
        note=body.note,
    )
    await db.commit()
    await send_outgoing(out)
    return await _sub_out(db, s)


# ---------- payments, refunds, disputes, invoices ----------


async def _pay_row(db, pay: Payment) -> dict:
    cur = await db.get(Currency, pay.currency_id)
    payer = await db.get(User, pay.payer_id) if pay.payer_id else None
    b = await db.get(Business, pay.business_id) if pay.business_id else None
    inv = await db.scalar(select(Invoice).where(Invoice.payment_id == pay.id, Invoice.kind == "invoice"))
    return billing.payment_out(pay, cur, invoice=inv) | {
        "payer": {"id": payer.id, "name": payer.display_name, "email": mask_email(payer.email)} if payer else None,
        "business": {"id": b.id, "name": b.name} if b else None,
        "provider_ref": pay.payment_intent_id or pay.provider_invoice_id or pay.checkout_session_id,
    }


@router.get("/payments")
async def list_payments(
    db: Db,
    p: Principal = require("billing.read"),
    status: Annotated[str | None, Query(max_length=20)] = None,
    kind: Annotated[str | None, Query(max_length=16)] = None,
    q: Annotated[str | None, Query(max_length=200)] = None,
    page: Annotated[int, Query(ge=1)] = 1,
    size: Annotated[int, Query(ge=1, le=100)] = 25,
):
    stmt = select(Payment).outerjoin(Business, Business.id == Payment.business_id)
    if status:
        stmt = stmt.where(Payment.status == status)
    if kind:
        stmt = stmt.where(Payment.kind == kind)
    if q:
        stmt = stmt.where(
            or_(Business.name.ilike(like(q)), Payment.payment_intent_id == q.strip(), Payment.provider_invoice_id == q.strip())
        )
    total = await db.scalar(select(func.count()).select_from(stmt.subquery()))
    off, lim = page_bounds(page, size)
    rows = (await db.execute(stmt.order_by(Payment.created_at.desc()).offset(off).limit(lim))).scalars().all()
    return paged([await _pay_row(db, x) for x in rows], total or 0, page, size)


@router.get("/payments/{payment_id}")
async def get_payment(payment_id: uuid.UUID, db: Db, p: Principal = require("billing.read")):
    pay = await db.get(Payment, payment_id)
    if pay is None:
        raise not_found("Payment")
    refunds = (await db.execute(select(Refund).where(Refund.payment_id == pay.id).order_by(Refund.created_at))).scalars().all()
    disputes = (await db.execute(select(Dispute).where(Dispute.payment_id == pay.id))).scalars().all()
    invoices = (await db.execute(select(Invoice).where(Invoice.payment_id == pay.id).order_by(Invoice.issued_at))).scalars().all()
    return await _pay_row(db, pay) | {
        "item": await billing.describe(db, pay),
        "refunds": [
            {"id": r.id, "amount_minor": r.amount_minor, "reason": r.reason, "note": r.note, "status": r.status, "created_at": r.created_at}
            for r in refunds
        ],
        "disputes": [_dispute_out(x) for x in disputes],
        "invoices": [{"id": i.id, "number": i.number, "kind": i.kind, "total_minor": i.total_minor} for i in invoices],
    }


class RefundIn(BaseModel):
    amount_minor: int = Field(gt=0, le=10**12)
    reason: Literal["requested_by_customer", "duplicate", "fraudulent", "service_problem", "other"]
    note: str = Field(default="", max_length=500)
    end_benefit: bool = False  # also end the plan or campaign this payment bought


@router.post("/payments/{payment_id}/refund")
async def refund_payment(payment_id: uuid.UUID, body: RefundIn, request: Request, db: Db, p: Principal = require_fresh("billing.refund")):
    pay = await db.scalar(select(Payment).where(Payment.id == payment_id).with_for_update())
    if pay is None:
        raise not_found("Payment")
    if body.reason == "other" and not body.note.strip():
        raise ApiError(422, "note_required", "Explain the reason.", field="note")
    out = await billing.refund(db, pay, body.amount_minor, reason=body.reason, note=body.note.strip(), actor_id=p.user.id)
    if body.end_benefit:
        if pay.subscription_id:
            s = await db.get(Subscription, pay.subscription_id)
            if s is not None and s.status in billing.LIVE:
                if s.provider_subscription_id:
                    await provider().cancel_now(s.provider_subscription_id)
                out += await billing.expire(db, s, "refunded")
        for c in (await db.execute(select(Campaign).where(Campaign.payment_id == pay.id))).scalars():
            c.ends_at = min(c.ends_at, utcnow())
            if c.status == "pending":
                c.status = "archived"
    await db.commit()
    await send_outgoing(out)
    return await get_payment(payment_id, db, p)


def _dispute_out(x: Dispute) -> dict:
    return {
        "id": x.id,
        "payment_id": x.payment_id,
        "provider_ref": x.provider_dispute_id,
        "amount_minor": x.amount_minor,
        "reason": x.reason,
        "status": x.status,
        "opened_at": x.opened_at,
        "closed_at": x.closed_at,
    }


@router.get("/disputes")
async def list_disputes(db: Db, p: Principal = require("billing.read"), open_only: bool = False):
    stmt = select(Dispute).order_by(Dispute.opened_at.desc()).limit(200)
    if open_only:
        stmt = stmt.where(Dispute.closed_at.is_(None))
    out = []
    for x in (await db.execute(stmt)).scalars():
        pay = await db.get(Payment, x.payment_id) if x.payment_id else None
        cur = await db.get(Currency, pay.currency_id) if pay else None
        out.append(_dispute_out(x) | {"currency": cur.code if cur else None, "minor_units": cur.minor_units if cur else 2})
    return {"items": out}


@router.get("/invoices/{invoice_id}")
async def admin_invoice(invoice_id: uuid.UUID, db: Db, p: Principal = require("billing.read")):
    inv = await db.get(Invoice, invoice_id)
    if inv is None:
        raise not_found("Invoice")
    out = billing.invoice_out(inv)
    out["buyer"] = {**(inv.buyer or {}), "email": mask_email((inv.buyer or {}).get("email"))}
    return out


# ---------- campaigns ----------


@router.get("/campaigns")
async def list_campaigns(
    db: Db,
    p: Principal = require("billing.read"),
    state: Annotated[str | None, Query(max_length=20)] = None,
    page: Annotated[int, Query(ge=1)] = 1,
    size: Annotated[int, Query(ge=1, le=100)] = 25,
):
    stmt = select(Campaign).where(Campaign.status != "draft")
    now = utcnow()
    if state == "in_review":
        stmt = stmt.where(Campaign.status == "pending")
    elif state == "live":
        stmt = stmt.where(promotions.live_clause(now))
    elif state == "scheduled":
        stmt = stmt.where(Campaign.status == "published", Campaign.starts_at > now)
    elif state == "ended":
        stmt = stmt.where(Campaign.ends_at <= now)
    total = await db.scalar(select(func.count()).select_from(stmt.subquery()))
    off, lim = page_bounds(page, size)
    rows = (await db.execute(stmt.order_by(Campaign.starts_at.desc()).offset(off).limit(lim))).scalars().all()
    return paged([await promotions.campaign_out(db, c) for c in rows], total or 0, page, size)


class CampaignIn(BaseModel):
    placement: str = Field(max_length=32)
    business_id: uuid.UUID | None = None
    event_id: uuid.UUID | None = None
    country_id: uuid.UUID | None = None
    city_id: uuid.UUID | None = None
    category: str | None = Field(default=None, max_length=64)
    starts_on: date
    days: int = Field(ge=1, le=366)
    note: str = Field(min_length=3, max_length=500)


@router.post("/campaigns", status_code=201)
async def grant_campaign(body: CampaignIn, request: Request, db: Db, p: Principal = require_fresh("billing.grant")):
    """An administrator's campaign without payment (e.g. a partnership); published at once, still labelled."""
    if (body.business_id is None) == (body.event_id is None):
        raise ApiError(422, "invalid_input", "Choose a business or an event.", field="business_id")
    b = await db.get(Business, body.business_id) if body.business_id else None
    e = await db.get(Event, body.event_id) if body.event_id else None
    if body.business_id and b is None:
        raise not_found("Business")
    if body.event_id and e is None:
        raise not_found("Event")
    from app.models import Organizer  # noqa: PLC0415

    o = await db.get(Organizer, e.organizer_id) if e else None
    pl = promotions.placement(body.placement)
    owner = await db.get(User, b.owner_id) if b and b.owner_id else (await db.get(User, e.owner_id) if e and e.owner_id else p.user)
    c = await promotions.book(
        db,
        user=owner,
        p=pl,
        subject="business" if b else "event",
        business=b,
        event=e,
        organizer=o,
        t=promotions.Target(body.country_id, body.city_id, body.category),
        start_day=body.starts_on,
        days=body.days,
        source="admin",
    )
    c.created_by, c.note = p.user.id, body.note
    from app.services import moderation as mod  # noqa: PLC0415

    db.add(
        mod.ModerationEvent(
            target_type="campaign", target_id=str(c.id), from_status="draft", to_status="published", actor_id=p.user.id, note=body.note
        )
    )
    audit(
        db,
        "billing.campaign_granted",
        actor_id=p.user.id,
        target_type="campaign",
        target_id=c.id,
        ip=_ip(request),
        placement=c.placement,
        days=body.days,
        note=body.note,
    )
    if e is not None:
        await promotions.sync_event(db, e.id)
    await db.commit()
    return await promotions.campaign_out(db, c)


@router.post("/campaigns/{campaign_id}/end")
async def end_campaign(campaign_id: uuid.UUID, body: EndIn, request: Request, db: Db, p: Principal = require_fresh("billing.grant")):
    c = await db.get(Campaign, campaign_id)
    if c is None:
        raise not_found("Campaign")
    c.ends_at = min(c.ends_at, utcnow())
    audit(db, "billing.campaign_ended", actor_id=p.user.id, target_type="campaign", target_id=c.id, ip=_ip(request), note=body.note)
    if c.event_id:
        await promotions.sync_event(db, c.event_id)
    await db.commit()
    return await promotions.campaign_out(db, c)


# ---------- reconciliation ----------


@router.get("/reconciliation")
async def list_issues(db: Db, p: Principal = require("billing.read"), open_only: bool = True):
    stmt = select(ReconciliationIssue).order_by(ReconciliationIssue.found_at.desc()).limit(200)
    if open_only:
        stmt = stmt.where(ReconciliationIssue.resolved_at.is_(None))
    return {
        "items": [
            {
                "id": x.id,
                "kind": x.kind,
                "provider_ref": x.provider_ref,
                "payment_id": x.payment_id,
                "details": x.details,
                "found_at": x.found_at,
                "resolved_at": x.resolved_at,
                "note": x.note,
            }
            for x in (await db.execute(stmt)).scalars()
        ]
    }


@router.post("/reconciliation/run")
async def run_reconciliation(request: Request, db: Db, p: Principal = require("billing.configure")):
    n = await billing.reconcile(db)
    audit(db, "billing.reconciliation_run", actor_id=p.user.id, target_type="billing", ip=_ip(request), found=n)
    await db.commit()
    return {"found": n}


class ResolveIn(BaseModel):
    note: str = Field(min_length=3, max_length=500)


@router.post("/reconciliation/{issue_id}/resolve")
async def resolve_issue(issue_id: uuid.UUID, body: ResolveIn, request: Request, db: Db, p: Principal = require("billing.configure")):
    x = await db.get(ReconciliationIssue, issue_id)
    if x is None:
        raise not_found("Issue")
    x.resolved_at, x.resolved_by, x.note = utcnow(), p.user.id, body.note
    audit(db, "billing.reconciliation_resolved", actor_id=p.user.id, target_type="billing", target_id=x.id, ip=_ip(request), note=body.note)
    await db.commit()
    return {"id": x.id, "resolved_at": x.resolved_at}


__all__ = ["router", "ev"]
