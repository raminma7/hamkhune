"""Translation management (Phase 5; owner's choice: content translations plus interface-text overrides).

Interface texts live in the web app's en.json and fa.json. Administrators may replace one message in one language;
the replacement is a row in `translation_overrides`, served by `GET /api/i18n/{locale}/overrides` and merged over the
bundled message by the web app. `app/data/messages.json` (written by the web app's `npm run i18n`) lists every key
with its placeholders, so an override can't name a key that doesn't exist or drop or invent a placeholder.

Content translations are the both-language columns of rows administrators create (categories, places, collections,
custom roles, moderation reasons). TRANSLATABLE says, for each type, which columns hold a text in English and Persian,
so one screen can find the rows missing a language and fill them in.
"""

import json
import re
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import ApiError
from app.models import (
    BusinessCategory,
    City,
    Country,
    Currency,
    EventCategory,
    EventCollection,
    ModerationReason,
    Region,
    Role,
    Timezone,
)

MESSAGES = Path(__file__).resolve().parent.parent / "data" / "messages.json"
HOLE = re.compile(r"\{(\w+)\}")
PLURAL_FORMS = {"en": ("one", "other"), "fa": ("one", "other")}
MAX_LENGTH = 2000


@lru_cache(maxsize=1)
def catalogue() -> dict[str, dict]:
    """{key: {"holes": [...], "plural": bool}} for every interface message."""
    try:
        return json.loads(MESSAGES.read_text("utf8"))
    except FileNotFoundError:
        return {}


def _holes(texts: list[str]) -> list[str]:
    return sorted({h for t in texts for h in HOLE.findall(t)} - {"count"})


def clean_override(key: str, locale: str, value: object) -> object:
    """Validates an override against the bundled message: same key, same kind (plural or not), same placeholders."""
    meta = catalogue().get(key)
    if meta is None:
        raise ApiError(404, "message_not_found", "There is no interface text with this key.", field="key")
    if meta["plural"]:
        if not isinstance(value, dict) or set(value) - set(PLURAL_FORMS[locale]) or "other" not in value:
            raise ApiError(422, "invalid_input", "Give the plural forms.", field="value")
        texts = [str(v).strip() for v in value.values()]
        value = {k: str(v).strip() for k, v in value.items()}
    else:
        if not isinstance(value, str):
            raise ApiError(422, "invalid_input", "Give the text.", field="value")
        value = value.strip()
        texts = [value]
    if any(not t for t in texts) or any(len(t) > MAX_LENGTH for t in texts):
        raise ApiError(422, "invalid_input", "The text can't be empty or very long.", field="value")
    if _holes(texts) != sorted(set(meta["holes"]) - {"count"}):
        raise ApiError(422, "placeholders_differ", "Keep the same placeholders as the original.", field="value", holes=meta["holes"])
    return value


# ---------- content ----------


@dataclass(frozen=True)
class Translatable:
    model: type
    fields: tuple[str, ...]  # each has <field>_en and <field>_fa columns
    label: Callable[[object], str]
    # Required fields can't be emptied.
    required: tuple[str, ...] = ()
    where: Callable[[object], bool] | None = None
    # Re-index search or other derived data after a change, in the same transaction.
    after: Callable[[AsyncSession, object], Awaitable[None]] | None = None


async def _reindex_business_category(db: AsyncSession, row) -> None:
    from app.services import directory  # noqa: PLC0415 - directory imports the search registry at start

    await directory.reindex_category(db, row.id)


async def _reindex_event_category(db: AsyncSession, row) -> None:
    from app.services import events  # noqa: PLC0415

    await events.reindex_category(db, row.id)


async def _reindex_collection(db: AsyncSession, row) -> None:
    from app.services import events  # noqa: PLC0415

    await events.reindex_collection(db, row)


def _places(kind: str):
    async def run(db: AsyncSession, row) -> None:
        from app.services import search  # noqa: PLC0415

        await search.index_places(db, **{f"{kind}_id": row.id})

    return run


TRANSLATABLE: dict[str, Translatable] = {
    "business_category": Translatable(
        BusinessCategory, ("name", "description"), lambda r: r.key, ("name",), after=_reindex_business_category
    ),
    "event_category": Translatable(EventCategory, ("name", "description"), lambda r: r.key, ("name",), after=_reindex_event_category),
    "collection": Translatable(EventCollection, ("name", "description"), lambda r: r.slug, ("name",), after=_reindex_collection),
    "country": Translatable(Country, ("name",), lambda r: r.code, ("name",), after=_places("country")),
    "region": Translatable(Region, ("name",), lambda r: r.name_en or r.name_fa, ("name",), after=_places("region")),
    "city": Translatable(City, ("name",), lambda r: r.slug, ("name",), after=_places("city")),
    "currency": Translatable(Currency, ("name",), lambda r: r.code, ("name",)),
    "timezone": Translatable(Timezone, ("label",), lambda r: r.name),
    "role": Translatable(Role, ("name", "description"), lambda r: r.key, ("name",), where=lambda r: not r.is_system),
    "moderation_reason": Translatable(ModerationReason, ("label", "help"), lambda r: r.key, ("label",)),
}


def row_out(kind: str, t: Translatable, row) -> dict:
    fields = {f: {"en": getattr(row, f"{f}_en") or "", "fa": getattr(row, f"{f}_fa") or ""} for f in t.fields}
    missing = sorted({lang for f in fields.values() for lang in ("en", "fa") if not f[lang].strip()})
    return {
        "type": kind,
        "id": str(pk_value(row)),
        "label": t.label(row),
        "fields": fields,
        "missing": missing,
        "required": list(t.required),
    }


def pk_value(row):
    return getattr(row, type(row).__mapper__.primary_key[0].name)


def max_length(model: type, column: str) -> int | None:
    col = model.__table__.columns[column]
    return getattr(col.type, "length", None)
