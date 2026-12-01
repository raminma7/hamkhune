"""phase 2 schema: search index, home page sections and popular cities, saved place on accounts

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-01 14:51:13.248728
"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0003"
down_revision: str | None = "0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # Trigram matching for search. pg_trgm is a trusted extension: the database owner can create it.
    op.execute("CREATE EXTENSION IF NOT EXISTS pg_trgm")
    op.create_table(
        "homepage_cities",
        sa.Column("city_id", sa.UUID(), nullable=False),
        sa.Column("sort_order", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(["city_id"], ["cities.id"], name=op.f("fk_homepage_cities_city_id_cities"), ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("city_id", name=op.f("pk_homepage_cities")),
    )
    op.create_table(
        "search_documents",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("kind", sa.String(length=32), nullable=False),
        sa.Column("item_id", sa.String(length=64), nullable=False),
        sa.Column("title_en", sa.String(length=300), nullable=False),
        sa.Column("title_fa", sa.String(length=300), nullable=False),
        sa.Column("subtitle_en", sa.String(length=300), nullable=False),
        sa.Column("subtitle_fa", sa.String(length=300), nullable=False),
        sa.Column("path", sa.String(length=300), nullable=False),
        sa.Column("norm_title", sa.String(length=1200), nullable=False),
        sa.Column("norm_text", sa.String(length=8000), nullable=False),
        sa.Column(
            "tsv", postgresql.TSVECTOR(), sa.Computed("to_tsvector('simple'::regconfig, (norm_text)::text)", persisted=True), nullable=False
        ),
        sa.Column("country_id", sa.UUID(), nullable=True),
        sa.Column("region_id", sa.UUID(), nullable=True),
        sa.Column("city_id", sa.UUID(), nullable=True),
        sa.Column("latitude", sa.Numeric(precision=9, scale=6), nullable=True),
        sa.Column("longitude", sa.Numeric(precision=9, scale=6), nullable=True),
        sa.Column("starts_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("ends_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("languages", postgresql.ARRAY(sa.String(length=8)), nullable=False),
        sa.Column("category_keys", postgresql.ARRAY(sa.String(length=64)), nullable=False),
        sa.Column("verified", sa.Boolean(), nullable=False),
        sa.Column("rank_boost", sa.Double(), nullable=False),
        sa.Column("data", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["city_id"], ["cities.id"], name=op.f("fk_search_documents_city_id_cities"), ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["country_id"], ["countries.id"], name=op.f("fk_search_documents_country_id_countries"), ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(["region_id"], ["regions.id"], name=op.f("fk_search_documents_region_id_regions"), ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_search_documents")),
        sa.UniqueConstraint("kind", "item_id", name="uq_search_documents_kind_item"),
    )
    op.create_index("ix_search_documents_kind_city", "search_documents", ["kind", "city_id"], unique=False)
    op.create_index("ix_search_documents_kind_country", "search_documents", ["kind", "country_id"], unique=False)
    op.create_index(
        "ix_search_documents_text_trgm",
        "search_documents",
        ["norm_text"],
        unique=False,
        postgresql_using="gin",
        postgresql_ops={"norm_text": "gin_trgm_ops"},
    )
    op.create_index(
        "ix_search_documents_title_trgm",
        "search_documents",
        ["norm_title"],
        unique=False,
        postgresql_using="gin",
        postgresql_ops={"norm_title": "gin_trgm_ops"},
    )
    op.create_index("ix_search_documents_tsv", "search_documents", ["tsv"], unique=False, postgresql_using="gin")
    op.create_table(
        "homepage_sections",
        sa.Column("key", sa.String(length=64), nullable=False),
        sa.Column("enabled", sa.Boolean(), nullable=False),
        sa.Column("sort_order", sa.Integer(), nullable=False),
        sa.Column("updated_by", sa.UUID(), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["updated_by"], ["users.id"], name=op.f("fk_homepage_sections_updated_by_users"), ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("key", name=op.f("pk_homepage_sections")),
    )
    op.add_column("users", sa.Column("home_country_id", sa.UUID(), nullable=True))
    op.add_column("users", sa.Column("home_city_id", sa.UUID(), nullable=True))
    op.create_foreign_key(op.f("fk_users_home_city_id_cities"), "users", "cities", ["home_city_id"], ["id"], ondelete="SET NULL")
    op.create_foreign_key(
        op.f("fk_users_home_country_id_countries"), "users", "countries", ["home_country_id"], ["id"], ondelete="SET NULL"
    )


def downgrade() -> None:
    op.drop_constraint(op.f("fk_users_home_country_id_countries"), "users", type_="foreignkey")
    op.drop_constraint(op.f("fk_users_home_city_id_cities"), "users", type_="foreignkey")
    op.drop_column("users", "home_city_id")
    op.drop_column("users", "home_country_id")
    op.drop_table("homepage_sections")
    op.drop_index("ix_search_documents_tsv", table_name="search_documents", postgresql_using="gin")
    op.drop_index(
        "ix_search_documents_title_trgm",
        table_name="search_documents",
        postgresql_using="gin",
        postgresql_ops={"norm_title": "gin_trgm_ops"},
    )
    op.drop_index(
        "ix_search_documents_text_trgm", table_name="search_documents", postgresql_using="gin", postgresql_ops={"norm_text": "gin_trgm_ops"}
    )
    op.drop_index("ix_search_documents_kind_country", table_name="search_documents")
    op.drop_index("ix_search_documents_kind_city", table_name="search_documents")
    op.drop_table("search_documents")
    op.drop_table("homepage_cities")
    # pg_trgm is left installed: other objects may use it.
