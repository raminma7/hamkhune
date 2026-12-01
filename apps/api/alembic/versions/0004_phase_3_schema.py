"""phase 3 schema: business directory (categories, businesses, locations and hours, members, invitations, claims,
transfers, duplicates, statistics, reviews, replies, offers) and search attributes

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-01 15:57:31.394844
"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0004"
down_revision: str | None = "0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "business_categories",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("parent_id", sa.UUID(), nullable=True),
        sa.Column("key", sa.String(length=64), nullable=False),
        sa.Column("name_en", sa.String(length=120), nullable=False),
        sa.Column("name_fa", sa.String(length=120), nullable=False),
        sa.Column("description_en", sa.String(length=500), nullable=False),
        sa.Column("description_fa", sa.String(length=500), nullable=False),
        sa.Column("icon", sa.String(length=32), nullable=False),
        sa.Column("sort_order", sa.Integer(), nullable=False),
        sa.Column("enabled", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["parent_id"],
            ["business_categories.id"],
            name=op.f("fk_business_categories_parent_id_business_categories"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_business_categories")),
        sa.UniqueConstraint("key", name=op.f("uq_business_categories_key")),
    )
    op.create_index(op.f("ix_business_categories_parent_id"), "business_categories", ["parent_id"], unique=False)
    op.create_table(
        "businesses",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("slug", sa.String(length=100), nullable=False),
        sa.Column("name", sa.String(length=150), nullable=False),
        sa.Column("name_alt", sa.String(length=150), nullable=False),
        sa.Column("norm_name", sa.String(length=300), nullable=False),
        sa.Column("description_en", sa.Text(), nullable=False),
        sa.Column("description_fa", sa.Text(), nullable=False),
        sa.Column("owner_id", sa.UUID(), nullable=True),
        sa.Column("created_by", sa.UUID(), nullable=True),
        sa.Column("mode", sa.String(length=16), nullable=False),
        sa.Column("phone", sa.String(length=32), nullable=False),
        sa.Column("phone_by_admin", sa.Boolean(), nullable=False),
        sa.Column("email", sa.String(length=320), nullable=False),
        sa.Column("website", sa.String(length=500), nullable=False),
        sa.Column("social", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("languages", postgresql.ARRAY(sa.String(length=8)), nullable=False),
        sa.Column("logo_id", sa.UUID(), nullable=True),
        sa.Column("cover_id", sa.UUID(), nullable=True),
        sa.Column("operating_status", sa.String(length=24), nullable=False),
        sa.Column("reopens_on", sa.Date(), nullable=True),
        sa.Column("verification", sa.String(length=16), nullable=False),
        sa.Column("verified_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("verified_method", sa.String(length=16), nullable=True),
        sa.Column("plan", sa.String(length=32), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("status_changed_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["cover_id"], ["media.id"], name=op.f("fk_businesses_cover_id_media"), ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["created_by"], ["users.id"], name=op.f("fk_businesses_created_by_users"), ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["logo_id"], ["media.id"], name=op.f("fk_businesses_logo_id_media"), ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["owner_id"], ["users.id"], name=op.f("fk_businesses_owner_id_users"), ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_businesses")),
        sa.UniqueConstraint("slug", name=op.f("uq_businesses_slug")),
    )
    op.create_index(op.f("ix_businesses_owner_id"), "businesses", ["owner_id"], unique=False)
    op.create_index(op.f("ix_businesses_status"), "businesses", ["status"], unique=False)
    op.create_table(
        "business_category_links",
        sa.Column("business_id", sa.UUID(), nullable=False),
        sa.Column("category_id", sa.UUID(), nullable=False),
        sa.Column("sort_order", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(
            ["business_id"], ["businesses.id"], name=op.f("fk_business_category_links_business_id_businesses"), ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["category_id"],
            ["business_categories.id"],
            name=op.f("fk_business_category_links_category_id_business_categories"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("business_id", "category_id", name=op.f("pk_business_category_links")),
    )
    op.create_index(op.f("ix_business_category_links_category_id"), "business_category_links", ["category_id"], unique=False)
    op.create_table(
        "business_claims",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("business_id", sa.UUID(), nullable=False),
        sa.Column("user_id", sa.UUID(), nullable=False),
        sa.Column("kind", sa.String(length=16), nullable=False),
        sa.Column("method", sa.String(length=16), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("document_ids", postgresql.ARRAY(sa.String(length=36)), nullable=False),
        sa.Column("message", sa.String(length=1000), nullable=False),
        sa.Column("code_hash", sa.String(length=64), nullable=True),
        sa.Column("code_expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("attempts", sa.Integer(), nullable=False),
        sa.Column("reviewed_by", sa.UUID(), nullable=True),
        sa.Column("reason", sa.String(length=32), nullable=True),
        sa.Column("note", sa.String(length=1000), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(
            ["business_id"], ["businesses.id"], name=op.f("fk_business_claims_business_id_businesses"), ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(["reviewed_by"], ["users.id"], name=op.f("fk_business_claims_reviewed_by_users"), ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], name=op.f("fk_business_claims_user_id_users"), ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_business_claims")),
    )
    op.create_index(op.f("ix_business_claims_business_id"), "business_claims", ["business_id"], unique=False)
    op.create_index(op.f("ix_business_claims_user_id"), "business_claims", ["user_id"], unique=False)
    op.create_index(
        "uq_business_claims_open",
        "business_claims",
        ["business_id", "user_id"],
        unique=True,
        postgresql_where=sa.text("status IN ('pending', 'code_sent')"),
    )
    op.create_table(
        "business_duplicates",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("business_id", sa.UUID(), nullable=False),
        sa.Column("other_id", sa.UUID(), nullable=False),
        sa.Column("reasons", postgresql.ARRAY(sa.String(length=16)), nullable=False),
        sa.Column("score", sa.Double(), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("decided_by", sa.UUID(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(
            ["business_id"], ["businesses.id"], name=op.f("fk_business_duplicates_business_id_businesses"), ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(["decided_by"], ["users.id"], name=op.f("fk_business_duplicates_decided_by_users"), ondelete="SET NULL"),
        sa.ForeignKeyConstraint(
            ["other_id"], ["businesses.id"], name=op.f("fk_business_duplicates_other_id_businesses"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_business_duplicates")),
        sa.UniqueConstraint("business_id", "other_id", name="uq_business_duplicates_business_other"),
    )
    op.create_index(op.f("ix_business_duplicates_business_id"), "business_duplicates", ["business_id"], unique=False)
    op.create_index(op.f("ix_business_duplicates_other_id"), "business_duplicates", ["other_id"], unique=False)
    op.create_table(
        "business_invites",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("business_id", sa.UUID(), nullable=False),
        sa.Column("email", sa.String(length=320), nullable=False),
        sa.Column("token_hash", sa.String(length=64), nullable=False),
        sa.Column("invited_by", sa.UUID(), nullable=True),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["business_id"], ["businesses.id"], name=op.f("fk_business_invites_business_id_businesses"), ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(["invited_by"], ["users.id"], name=op.f("fk_business_invites_invited_by_users"), ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_business_invites")),
        sa.UniqueConstraint("token_hash", name=op.f("uq_business_invites_token_hash")),
    )
    op.create_index(op.f("ix_business_invites_business_id"), "business_invites", ["business_id"], unique=False)
    op.create_table(
        "business_locations",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("business_id", sa.UUID(), nullable=False),
        sa.Column("city_id", sa.UUID(), nullable=False),
        sa.Column("label_en", sa.String(length=120), nullable=False),
        sa.Column("label_fa", sa.String(length=120), nullable=False),
        sa.Column("address", sa.String(length=300), nullable=False),
        sa.Column("postal_code", sa.String(length=20), nullable=False),
        sa.Column("latitude", sa.Numeric(precision=9, scale=6), nullable=True),
        sa.Column("longitude", sa.Numeric(precision=9, scale=6), nullable=True),
        sa.Column("phone", sa.String(length=32), nullable=False),
        sa.Column("is_primary", sa.Boolean(), nullable=False),
        sa.Column("sort_order", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["business_id"], ["businesses.id"], name=op.f("fk_business_locations_business_id_businesses"), ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(["city_id"], ["cities.id"], name=op.f("fk_business_locations_city_id_cities"), ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_business_locations")),
    )
    op.create_index(op.f("ix_business_locations_business_id"), "business_locations", ["business_id"], unique=False)
    op.create_index(op.f("ix_business_locations_city_id"), "business_locations", ["city_id"], unique=False)
    op.create_table(
        "business_media",
        sa.Column("business_id", sa.UUID(), nullable=False),
        sa.Column("media_id", sa.UUID(), nullable=False),
        sa.Column("sort_order", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(
            ["business_id"], ["businesses.id"], name=op.f("fk_business_media_business_id_businesses"), ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(["media_id"], ["media.id"], name=op.f("fk_business_media_media_id_media"), ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("business_id", "media_id", name=op.f("pk_business_media")),
    )
    op.create_index(op.f("ix_business_media_media_id"), "business_media", ["media_id"], unique=False)
    op.create_table(
        "business_members",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("business_id", sa.UUID(), nullable=False),
        sa.Column("user_id", sa.UUID(), nullable=False),
        sa.Column("role", sa.String(length=16), nullable=False),
        sa.Column("added_by", sa.UUID(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["added_by"], ["users.id"], name=op.f("fk_business_members_added_by_users"), ondelete="SET NULL"),
        sa.ForeignKeyConstraint(
            ["business_id"], ["businesses.id"], name=op.f("fk_business_members_business_id_businesses"), ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], name=op.f("fk_business_members_user_id_users"), ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_business_members")),
        sa.UniqueConstraint("business_id", "user_id", name="uq_business_members_business_user"),
    )
    op.create_index(op.f("ix_business_members_business_id"), "business_members", ["business_id"], unique=False)
    op.create_index(op.f("ix_business_members_user_id"), "business_members", ["user_id"], unique=False)
    op.create_table(
        "business_service_areas",
        sa.Column("business_id", sa.UUID(), nullable=False),
        sa.Column("city_id", sa.UUID(), nullable=False),
        sa.ForeignKeyConstraint(
            ["business_id"], ["businesses.id"], name=op.f("fk_business_service_areas_business_id_businesses"), ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(["city_id"], ["cities.id"], name=op.f("fk_business_service_areas_city_id_cities"), ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("business_id", "city_id", name=op.f("pk_business_service_areas")),
    )
    op.create_index(op.f("ix_business_service_areas_city_id"), "business_service_areas", ["city_id"], unique=False)
    op.create_table(
        "business_services",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("business_id", sa.UUID(), nullable=False),
        sa.Column("name_en", sa.String(length=150), nullable=False),
        sa.Column("name_fa", sa.String(length=150), nullable=False),
        sa.Column("description_en", sa.String(length=1000), nullable=False),
        sa.Column("description_fa", sa.String(length=1000), nullable=False),
        sa.Column("sort_order", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(
            ["business_id"], ["businesses.id"], name=op.f("fk_business_services_business_id_businesses"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_business_services")),
    )
    op.create_index(op.f("ix_business_services_business_id"), "business_services", ["business_id"], unique=False)
    op.create_table(
        "business_stats_daily",
        sa.Column("business_id", sa.UUID(), nullable=False),
        sa.Column("day", sa.Date(), nullable=False),
        sa.Column("views", sa.Integer(), nullable=False),
        sa.Column("calls", sa.Integer(), nullable=False),
        sa.Column("website", sa.Integer(), nullable=False),
        sa.Column("directions", sa.Integer(), nullable=False),
        sa.Column("shares", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(
            ["business_id"], ["businesses.id"], name=op.f("fk_business_stats_daily_business_id_businesses"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("business_id", "day", name=op.f("pk_business_stats_daily")),
    )
    op.create_table(
        "business_transfers",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("business_id", sa.UUID(), nullable=False),
        sa.Column("from_user_id", sa.UUID(), nullable=True),
        sa.Column("to_user_id", sa.UUID(), nullable=False),
        sa.Column("token_hash", sa.String(length=64), nullable=False),
        sa.Column("keep_as_manager", sa.Boolean(), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(
            ["business_id"], ["businesses.id"], name=op.f("fk_business_transfers_business_id_businesses"), ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(["from_user_id"], ["users.id"], name=op.f("fk_business_transfers_from_user_id_users"), ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["to_user_id"], ["users.id"], name=op.f("fk_business_transfers_to_user_id_users"), ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_business_transfers")),
        sa.UniqueConstraint("token_hash", name=op.f("uq_business_transfers_token_hash")),
    )
    op.create_index(op.f("ix_business_transfers_business_id"), "business_transfers", ["business_id"], unique=False)
    op.create_index(op.f("ix_business_transfers_to_user_id"), "business_transfers", ["to_user_id"], unique=False)
    op.create_table(
        "offers",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("business_id", sa.UUID(), nullable=False),
        sa.Column("owner_id", sa.UUID(), nullable=True),
        sa.Column("title_en", sa.String(length=150), nullable=False),
        sa.Column("title_fa", sa.String(length=150), nullable=False),
        sa.Column("description_en", sa.String(length=2000), nullable=False),
        sa.Column("description_fa", sa.String(length=2000), nullable=False),
        sa.Column("terms_en", sa.String(length=2000), nullable=False),
        sa.Column("terms_fa", sa.String(length=2000), nullable=False),
        sa.Column("code", sa.String(length=40), nullable=False),
        sa.Column("starts_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("ends_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("status_changed_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["business_id"], ["businesses.id"], name=op.f("fk_offers_business_id_businesses"), ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["owner_id"], ["users.id"], name=op.f("fk_offers_owner_id_users"), ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_offers")),
    )
    op.create_index(op.f("ix_offers_business_id"), "offers", ["business_id"], unique=False)
    op.create_index(op.f("ix_offers_owner_id"), "offers", ["owner_id"], unique=False)
    op.create_index(op.f("ix_offers_status"), "offers", ["status"], unique=False)
    op.create_table(
        "reviews",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("business_id", sa.UUID(), nullable=False),
        sa.Column("owner_id", sa.UUID(), nullable=False),
        sa.Column("rating", sa.SmallInteger(), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("norm_body", sa.Text(), nullable=False),
        sa.Column("lang", sa.String(length=8), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("edited_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("status_changed_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["business_id"], ["businesses.id"], name=op.f("fk_reviews_business_id_businesses"), ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["owner_id"], ["users.id"], name=op.f("fk_reviews_owner_id_users"), ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_reviews")),
    )
    op.create_index("ix_reviews_business_status", "reviews", ["business_id", "status"], unique=False)
    op.create_index(op.f("ix_reviews_owner_id"), "reviews", ["owner_id"], unique=False)
    op.create_index(op.f("ix_reviews_status"), "reviews", ["status"], unique=False)
    op.create_index(
        "uq_reviews_live", "reviews", ["business_id", "owner_id"], unique=True, postgresql_where=sa.text("status <> 'archived'")
    )
    op.create_table(
        "business_hours",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("location_id", sa.UUID(), nullable=False),
        sa.Column("weekday", sa.SmallInteger(), nullable=False),
        sa.Column("opens", sa.Time(), nullable=False),
        sa.Column("closes", sa.Time(), nullable=False),
        sa.ForeignKeyConstraint(
            ["location_id"], ["business_locations.id"], name=op.f("fk_business_hours_location_id_business_locations"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_business_hours")),
    )
    op.create_index(op.f("ix_business_hours_location_id"), "business_hours", ["location_id"], unique=False)
    op.create_table(
        "business_special_hours",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("location_id", sa.UUID(), nullable=False),
        sa.Column("day", sa.Date(), nullable=False),
        sa.Column("closed", sa.Boolean(), nullable=False),
        sa.Column("opens", sa.Time(), nullable=True),
        sa.Column("closes", sa.Time(), nullable=True),
        sa.Column("note_en", sa.String(length=200), nullable=False),
        sa.Column("note_fa", sa.String(length=200), nullable=False),
        sa.ForeignKeyConstraint(
            ["location_id"],
            ["business_locations.id"],
            name=op.f("fk_business_special_hours_location_id_business_locations"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_business_special_hours")),
    )
    op.create_index(op.f("ix_business_special_hours_location_id"), "business_special_hours", ["location_id"], unique=False)
    op.create_table(
        "review_replies",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("review_id", sa.UUID(), nullable=False),
        sa.Column("business_id", sa.UUID(), nullable=False),
        sa.Column("owner_id", sa.UUID(), nullable=True),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("status_changed_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["business_id"], ["businesses.id"], name=op.f("fk_review_replies_business_id_businesses"), ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(["owner_id"], ["users.id"], name=op.f("fk_review_replies_owner_id_users"), ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["review_id"], ["reviews.id"], name=op.f("fk_review_replies_review_id_reviews"), ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_review_replies")),
        sa.UniqueConstraint("review_id", name=op.f("uq_review_replies_review_id")),
    )
    op.create_index(op.f("ix_review_replies_business_id"), "review_replies", ["business_id"], unique=False)
    op.create_index(op.f("ix_review_replies_owner_id"), "review_replies", ["owner_id"], unique=False)
    op.create_index(op.f("ix_review_replies_status"), "review_replies", ["status"], unique=False)
    op.create_table(
        "review_revisions",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("review_id", sa.UUID(), nullable=False),
        sa.Column("rating", sa.SmallInteger(), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["review_id"], ["reviews.id"], name=op.f("fk_review_revisions_review_id_reviews"), ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_review_revisions")),
    )
    op.create_index(op.f("ix_review_revisions_review_id"), "review_revisions", ["review_id"], unique=False)
    # Existing documents (places) get an empty list.
    op.add_column(
        "search_documents",
        sa.Column("attributes", postgresql.ARRAY(sa.String(length=64)), nullable=False, server_default=sa.text("'{}'")),
    )
    op.alter_column("search_documents", "attributes", server_default=None)
    op.create_index("ix_search_documents_attributes", "search_documents", ["attributes"], unique=False, postgresql_using="gin")


def downgrade() -> None:
    op.drop_index("ix_search_documents_attributes", table_name="search_documents", postgresql_using="gin")
    op.drop_column("search_documents", "attributes")
    op.drop_index(op.f("ix_review_revisions_review_id"), table_name="review_revisions")
    op.drop_table("review_revisions")
    op.drop_index(op.f("ix_review_replies_status"), table_name="review_replies")
    op.drop_index(op.f("ix_review_replies_owner_id"), table_name="review_replies")
    op.drop_index(op.f("ix_review_replies_business_id"), table_name="review_replies")
    op.drop_table("review_replies")
    op.drop_index(op.f("ix_business_special_hours_location_id"), table_name="business_special_hours")
    op.drop_table("business_special_hours")
    op.drop_index(op.f("ix_business_hours_location_id"), table_name="business_hours")
    op.drop_table("business_hours")
    op.drop_index("uq_reviews_live", table_name="reviews", postgresql_where=sa.text("status <> 'archived'"))
    op.drop_index(op.f("ix_reviews_status"), table_name="reviews")
    op.drop_index(op.f("ix_reviews_owner_id"), table_name="reviews")
    op.drop_index("ix_reviews_business_status", table_name="reviews")
    op.drop_table("reviews")
    op.drop_index(op.f("ix_offers_status"), table_name="offers")
    op.drop_index(op.f("ix_offers_owner_id"), table_name="offers")
    op.drop_index(op.f("ix_offers_business_id"), table_name="offers")
    op.drop_table("offers")
    op.drop_index(op.f("ix_business_transfers_to_user_id"), table_name="business_transfers")
    op.drop_index(op.f("ix_business_transfers_business_id"), table_name="business_transfers")
    op.drop_table("business_transfers")
    op.drop_table("business_stats_daily")
    op.drop_index(op.f("ix_business_services_business_id"), table_name="business_services")
    op.drop_table("business_services")
    op.drop_index(op.f("ix_business_service_areas_city_id"), table_name="business_service_areas")
    op.drop_table("business_service_areas")
    op.drop_index(op.f("ix_business_members_user_id"), table_name="business_members")
    op.drop_index(op.f("ix_business_members_business_id"), table_name="business_members")
    op.drop_table("business_members")
    op.drop_index(op.f("ix_business_media_media_id"), table_name="business_media")
    op.drop_table("business_media")
    op.drop_index(op.f("ix_business_locations_city_id"), table_name="business_locations")
    op.drop_index(op.f("ix_business_locations_business_id"), table_name="business_locations")
    op.drop_table("business_locations")
    op.drop_index(op.f("ix_business_invites_business_id"), table_name="business_invites")
    op.drop_table("business_invites")
    op.drop_index(op.f("ix_business_duplicates_other_id"), table_name="business_duplicates")
    op.drop_index(op.f("ix_business_duplicates_business_id"), table_name="business_duplicates")
    op.drop_table("business_duplicates")
    op.drop_index("uq_business_claims_open", table_name="business_claims", postgresql_where=sa.text("status IN ('pending', 'code_sent')"))
    op.drop_index(op.f("ix_business_claims_user_id"), table_name="business_claims")
    op.drop_index(op.f("ix_business_claims_business_id"), table_name="business_claims")
    op.drop_table("business_claims")
    op.drop_index(op.f("ix_business_category_links_category_id"), table_name="business_category_links")
    op.drop_table("business_category_links")
    op.drop_index(op.f("ix_businesses_status"), table_name="businesses")
    op.drop_index(op.f("ix_businesses_owner_id"), table_name="businesses")
    op.drop_table("businesses")
    op.drop_index(op.f("ix_business_categories_parent_id"), table_name="business_categories")
    op.drop_table("business_categories")
