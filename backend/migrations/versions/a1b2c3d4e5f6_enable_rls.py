"""enable row level security (Supabase)

Supabase exposes the public schema through its REST API with the anon key. Turning on
RLS with no policies blocks that path entirely; the FastAPI backend connects as the
database owner, which bypasses RLS.

Revision ID: a1b2c3d4e5f6
Revises: 31c4e62fbe26
"""
from collections.abc import Sequence

from alembic import op

revision: str = "a1b2c3d4e5f6"
down_revision: str | None = "31c4e62fbe26"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TABLES = [
    "dj_profiles", "connected_accounts", "contacts", "threads", "messages", "leads", "drafts",
    "bookings", "activity_events", "alembic_version",
]


def upgrade() -> None:
    if op.get_bind().dialect.name != "postgresql":
        return
    for t in TABLES:
        op.execute(f'ALTER TABLE "{t}" ENABLE ROW LEVEL SECURITY')


def downgrade() -> None:
    if op.get_bind().dialect.name != "postgresql":
        return
    for t in TABLES:
        op.execute(f'ALTER TABLE "{t}" DISABLE ROW LEVEL SECURITY')
