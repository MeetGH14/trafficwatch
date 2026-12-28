"""Create core TrafficWatch schema"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = '2bbd7ce733cf'
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _seed_categories() -> None:
    category_table = sa.table('report_categories', sa.column('id', sa.String), sa.column('label', sa.String), sa.column('expiry_hours', sa.Integer), sa.column('moderation_required', sa.Boolean))
    op.bulk_insert(category_table, [
        {"id": "accident", "label": "Accident", "expiry_hours": 8, "moderation_required": False},
        {"id": "congestion", "label": "Traffic congestion", "expiry_hours": 4, "moderation_required": False},
        {"id": "closure", "label": "Road closure", "expiry_hours": 24, "moderation_required": False},
        {"id": "signal", "label": "Signal malfunction", "expiry_hours": 12, "moderation_required": False},
        {"id": "hazard", "label": "Pothole or road hazard", "expiry_hours": 72, "moderation_required": False},
        {"id": "wrong_way", "label": "Wrong-side driving", "expiry_hours": 4, "moderation_required": False},
        {"id": "dangerous_driving", "label": "Dangerous driving", "expiry_hours": 4, "moderation_required": False},
        {"id": "safety", "label": "Road safety", "expiry_hours": 168, "moderation_required": False},
        {"id": "enforcement_awareness", "label": "General enforcement awareness", "expiry_hours": 12, "moderation_required": True},
    ])


def _adopt_legacy_postgres_schema() -> None:
    """Upgrade the empty pre-Alembic Neon schema without dropping user data."""
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    names = set(inspector.get_table_names())
    if bind.dialect.name != "postgresql":
        raise RuntimeError("Legacy schema adoption is supported on PostgreSQL; back up and migrate local SQLite separately")
    # The existing Neon tables use VARCHAR UUIDs. Remove their FKs before
    # converting the empty columns to native PostgreSQL UUID types.
    for table_name in ("reports", "report_verifications", "moderation_logs"):
        for foreign_key in inspector.get_foreign_keys(table_name):
            if foreign_key.get("name"):
                op.drop_constraint(foreign_key["name"], table_name, type_="foreignkey")

    op.create_table("report_categories",
        sa.Column("id", sa.String(length=40), primary_key=True),
        sa.Column("label", sa.String(length=80), nullable=False),
        sa.Column("expiry_hours", sa.Integer(), nullable=False),
        sa.Column("moderation_required", sa.Boolean(), nullable=False),
    )
    _seed_categories()

    uuid_columns = {
        "anonymous_users": ("id",),
        "reports": ("id", "user_id"),
        "report_verifications": ("id", "report_id", "user_id"),
        "official_advisories": ("id",),
        "moderation_logs": ("id", "report_id"),
    }
    for table_name, columns in uuid_columns.items():
        known = {column["name"]: column["type"] for column in inspector.get_columns(table_name)}
        for column_name in columns:
            if isinstance(known[column_name], sa.String):
                op.alter_column(table_name, column_name, existing_type=known[column_name], type_=sa.Uuid(), postgresql_using=f"{column_name}::uuid")

    # These tables are empty in the original Neon project, so backfills preserve
    # existing schema while supplying safe defaults for the new columns.
    op.add_column("anonymous_users", sa.Column("token_rotated_at", sa.DateTime(timezone=True), nullable=True))
    op.execute("UPDATE anonymous_users SET token_rotated_at = created_at WHERE token_rotated_at IS NULL")
    op.alter_column("anonymous_users", "token_rotated_at", nullable=False)
    op.add_column("reports", sa.Column("flags_count", sa.Integer(), server_default="0", nullable=False))
    op.add_column("reports", sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False))
    op.add_column("official_advisories", sa.Column("published_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("official_advisories", sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True))
    op.execute("UPDATE official_advisories SET published_at = created_at WHERE published_at IS NULL")
    op.alter_column("official_advisories", "published_at", nullable=False)
    op.add_column("moderation_logs", sa.Column("target_user_id", sa.Uuid(), nullable=True))
    op.add_column("moderation_logs", sa.Column("admin_actor", sa.String(length=80), server_default="legacy-admin", nullable=True))
    op.alter_column("moderation_logs", "report_id", existing_type=sa.Uuid(), nullable=True)
    op.alter_column("moderation_logs", "admin_actor", nullable=False)

    for table_name, column_names in {
        "reports": {"expires_at": ("ix_reports_expires_at",),},
        "anonymous_users": {"expires_at": ("ix_anonymous_users_expires_at",),},
        "official_advisories": {"expires_at": ("ix_official_advisories_expires_at",),},
        "moderation_logs": {"created_at": ("ix_moderation_logs_created_at",),},
    }.items():
        existing_indexes = {index["name"] for index in inspector.get_indexes(table_name)}
        for columns, names_for_index in column_names.items():
            for index_name in names_for_index:
                if index_name not in existing_indexes:
                    op.create_index(index_name, table_name, [columns])
    if "ix_reports_geo" not in {index["name"] for index in inspector.get_indexes("reports")}:
        op.create_index("ix_reports_geo", "reports", ["latitude", "longitude"])
    verification_constraints = {item["name"] for item in inspector.get_unique_constraints("report_verifications") if item.get("name")}
    verification_indexes = {item["name"]: item for item in inspector.get_indexes("report_verifications")}
    if "uq_report_verification_user" not in verification_constraints:
        legacy_unique_index = verification_indexes.get("uq_report_verification_user")
        if legacy_unique_index and legacy_unique_index.get("unique"):
            op.drop_index("uq_report_verification_user", table_name="report_verifications")
        op.create_unique_constraint("uq_report_verification_user", "report_verifications", ["report_id", "user_id"])

    # Enforce the upgraded model's foreign keys after type conversion.
    op.create_foreign_key("fk_reports_category", "reports", "report_categories", ["category"], ["id"])
    op.create_foreign_key("fk_reports_user", "reports", "anonymous_users", ["user_id"], ["id"])
    op.create_foreign_key("fk_verifications_report", "report_verifications", "reports", ["report_id"], ["id"], ondelete="CASCADE")
    op.create_foreign_key("fk_verifications_user", "report_verifications", "anonymous_users", ["user_id"], ["id"])
    op.create_foreign_key("fk_moderation_report", "moderation_logs", "reports", ["report_id"], ["id"])
    op.create_foreign_key("fk_moderation_target_user", "moderation_logs", "anonymous_users", ["target_user_id"], ["id"])

    op.create_table("report_flags",
        sa.Column("id", sa.Uuid(), nullable=False), sa.Column("report_id", sa.Uuid(), nullable=False), sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("reason", sa.String(length=24), nullable=False), sa.Column("details", sa.String(length=500), nullable=True), sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["report_id"], ["reports.id"], ondelete="CASCADE"), sa.ForeignKeyConstraint(["user_id"], ["anonymous_users.id"]), sa.PrimaryKeyConstraint("id"), sa.UniqueConstraint("report_id", "user_id", name="uq_report_flag_user"))
    op.create_index("ix_report_flags_report_id", "report_flags", ["report_id"])
    op.create_index("ix_report_flags_user_id", "report_flags", ["user_id"])
    op.create_table("report_media",
        sa.Column("id", sa.Uuid(), nullable=False), sa.Column("report_id", sa.Uuid(), nullable=False), sa.Column("storage_key", sa.String(length=300), nullable=False),
        sa.Column("content_type", sa.String(length=40), nullable=False), sa.Column("size_bytes", sa.Integer(), nullable=False), sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["report_id"], ["reports.id"], ondelete="CASCADE"), sa.PrimaryKeyConstraint("id"), sa.UniqueConstraint("storage_key"))
    op.create_index("ix_report_media_report_id", "report_media", ["report_id"])


def upgrade() -> None:
    existing = set(sa.inspect(op.get_bind()).get_table_names())
    legacy_tables = {"anonymous_users", "reports", "report_verifications", "official_advisories", "moderation_logs"}
    if legacy_tables.issubset(existing) and "report_categories" not in existing:
        _adopt_legacy_postgres_schema()
        return
    # ### commands auto generated by Alembic - please adjust! ###
    op.create_table('anonymous_users',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('token_hash', sa.String(length=64), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('token_rotated_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('expires_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('suspended_at', sa.DateTime(timezone=True), nullable=True),
    sa.PrimaryKeyConstraint('id')
    )
    with op.batch_alter_table('anonymous_users', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_anonymous_users_expires_at'), ['expires_at'], unique=False)
        batch_op.create_index(batch_op.f('ix_anonymous_users_token_hash'), ['token_hash'], unique=True)

    op.create_table('official_advisories',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('title', sa.String(length=160), nullable=False),
    sa.Column('description', sa.String(length=1000), nullable=False),
    sa.Column('area', sa.String(length=120), nullable=False),
    sa.Column('source_url', sa.String(length=500), nullable=True),
    sa.Column('published_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('expires_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.PrimaryKeyConstraint('id')
    )
    with op.batch_alter_table('official_advisories', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_official_advisories_expires_at'), ['expires_at'], unique=False)

    op.create_table('report_categories',
    sa.Column('id', sa.String(length=40), nullable=False),
    sa.Column('label', sa.String(length=80), nullable=False),
    sa.Column('expiry_hours', sa.Integer(), nullable=False),
    sa.Column('moderation_required', sa.Boolean(), nullable=False),
    sa.PrimaryKeyConstraint('id')
    )
    _seed_categories()
    op.create_table('reports',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('user_id', sa.Uuid(), nullable=False),
    sa.Column('category', sa.String(length=40), nullable=False),
    sa.Column('description', sa.String(length=1000), nullable=False),
    sa.Column('latitude', sa.Float(), nullable=False),
    sa.Column('longitude', sa.Float(), nullable=False),
    sa.Column('status', sa.String(length=20), nullable=False),
    sa.Column('source', sa.String(length=20), nullable=False),
    sa.Column('confirms', sa.Integer(), nullable=False),
    sa.Column('disputes', sa.Integer(), nullable=False),
    sa.Column('flags_count', sa.Integer(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('expires_at', sa.DateTime(timezone=True), nullable=False),
    sa.ForeignKeyConstraint(['category'], ['report_categories.id'], ),
    sa.ForeignKeyConstraint(['user_id'], ['anonymous_users.id'], ),
    sa.PrimaryKeyConstraint('id')
    )
    with op.batch_alter_table('reports', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_reports_category'), ['category'], unique=False)
        batch_op.create_index(batch_op.f('ix_reports_created_at'), ['created_at'], unique=False)
        batch_op.create_index(batch_op.f('ix_reports_expires_at'), ['expires_at'], unique=False)
        batch_op.create_index('ix_reports_geo', ['latitude', 'longitude'], unique=False)
        batch_op.create_index(batch_op.f('ix_reports_status'), ['status'], unique=False)
        batch_op.create_index(batch_op.f('ix_reports_user_id'), ['user_id'], unique=False)

    op.create_table('moderation_logs',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('report_id', sa.Uuid(), nullable=True),
    sa.Column('target_user_id', sa.Uuid(), nullable=True),
    sa.Column('action', sa.String(length=30), nullable=False),
    sa.Column('admin_actor', sa.String(length=80), nullable=False),
    sa.Column('note', sa.Text(), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.ForeignKeyConstraint(['report_id'], ['reports.id'], ),
    sa.ForeignKeyConstraint(['target_user_id'], ['anonymous_users.id'], ),
    sa.PrimaryKeyConstraint('id')
    )
    with op.batch_alter_table('moderation_logs', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_moderation_logs_created_at'), ['created_at'], unique=False)
        batch_op.create_index(batch_op.f('ix_moderation_logs_report_id'), ['report_id'], unique=False)

    op.create_table('report_flags',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('report_id', sa.Uuid(), nullable=False),
    sa.Column('user_id', sa.Uuid(), nullable=False),
    sa.Column('reason', sa.String(length=24), nullable=False),
    sa.Column('details', sa.String(length=500), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.ForeignKeyConstraint(['report_id'], ['reports.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['user_id'], ['anonymous_users.id'], ),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('report_id', 'user_id', name='uq_report_flag_user')
    )
    with op.batch_alter_table('report_flags', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_report_flags_report_id'), ['report_id'], unique=False)
        batch_op.create_index(batch_op.f('ix_report_flags_user_id'), ['user_id'], unique=False)

    op.create_table('report_media',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('report_id', sa.Uuid(), nullable=False),
    sa.Column('storage_key', sa.String(length=300), nullable=False),
    sa.Column('content_type', sa.String(length=40), nullable=False),
    sa.Column('size_bytes', sa.Integer(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.ForeignKeyConstraint(['report_id'], ['reports.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('storage_key')
    )
    with op.batch_alter_table('report_media', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_report_media_report_id'), ['report_id'], unique=False)

    op.create_table('report_verifications',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('report_id', sa.Uuid(), nullable=False),
    sa.Column('user_id', sa.Uuid(), nullable=False),
    sa.Column('vote', sa.String(length=12), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.ForeignKeyConstraint(['report_id'], ['reports.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['user_id'], ['anonymous_users.id'], ),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('report_id', 'user_id', name='uq_report_verification_user')
    )
    with op.batch_alter_table('report_verifications', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_report_verifications_report_id'), ['report_id'], unique=False)
        batch_op.create_index(batch_op.f('ix_report_verifications_user_id'), ['user_id'], unique=False)

    # ### end Alembic commands ###


def downgrade() -> None:
    # ### commands auto generated by Alembic - please adjust! ###
    with op.batch_alter_table('report_verifications', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_report_verifications_user_id'))
        batch_op.drop_index(batch_op.f('ix_report_verifications_report_id'))

    op.drop_table('report_verifications')
    with op.batch_alter_table('report_media', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_report_media_report_id'))

    op.drop_table('report_media')
    with op.batch_alter_table('report_flags', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_report_flags_user_id'))
        batch_op.drop_index(batch_op.f('ix_report_flags_report_id'))

    op.drop_table('report_flags')
    with op.batch_alter_table('moderation_logs', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_moderation_logs_report_id'))
        batch_op.drop_index(batch_op.f('ix_moderation_logs_created_at'))

    op.drop_table('moderation_logs')
    with op.batch_alter_table('reports', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_reports_user_id'))
        batch_op.drop_index(batch_op.f('ix_reports_status'))
        batch_op.drop_index('ix_reports_geo')
        batch_op.drop_index(batch_op.f('ix_reports_expires_at'))
        batch_op.drop_index(batch_op.f('ix_reports_created_at'))
        batch_op.drop_index(batch_op.f('ix_reports_category'))

    op.drop_table('reports')
    op.drop_table('report_categories')
    with op.batch_alter_table('official_advisories', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_official_advisories_expires_at'))

    op.drop_table('official_advisories')
    with op.batch_alter_table('anonymous_users', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_anonymous_users_token_hash'))
        batch_op.drop_index(batch_op.f('ix_anonymous_users_expires_at'))

    op.drop_table('anonymous_users')
    # ### end Alembic commands ###
