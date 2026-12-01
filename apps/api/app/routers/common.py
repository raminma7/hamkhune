"""Helpers shared by the routers: search patterns, paging and bilingual names."""

from pydantic import BaseModel, Field, field_validator

from app.schemas import _clean_name


def like(q: str) -> str:
    return "%" + q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"


def page_bounds(page: int, size: int) -> tuple[int, int]:
    return (max(page, 1) - 1) * size, size


def paged(items: list, total: int | None, page: int, size: int) -> dict:
    return {"items": items, "total": total or 0, "page": page, "size": size}


def _opt_name(v: str | None) -> str | None:
    return None if v is None else _clean_name(v)


class NamesIn(BaseModel):
    name_en: str = Field(min_length=1, max_length=120)
    name_fa: str = Field(min_length=1, max_length=120)

    _names = field_validator("name_en", "name_fa")(_clean_name)


class NamesPatch(BaseModel):
    name_en: str | None = Field(default=None, min_length=1, max_length=120)
    name_fa: str | None = Field(default=None, min_length=1, max_length=120)

    _names = field_validator("name_en", "name_fa")(_opt_name)
