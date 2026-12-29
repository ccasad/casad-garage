"""add the first tip: disconnecting and connecting a car battery

Revision ID: b7e41c9a2d53
Revises: 66a780d3b1d7
Create Date: 2026-12-29 18:00:00
"""

import uuid
from collections.abc import Sequence
from datetime import UTC, datetime

import sqlalchemy as sa
from alembic import op

import app.models

revision: str = "b7e41c9a2d53"
down_revision: str | None = "66a780d3b1d7"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# Fixed, so this exact tip can be recognised (and removed by a downgrade).
TIP_ID = uuid.UUID("5b0f6c2e-8d0a-4f4e-9a51-2c7d3e1b9a10")
TITLE = "Disconnecting and connecting a car battery"
BODY = """Off: negative first. On: positive first.

Removing the battery:
1. Turn the car off and take the key out.
2. Disconnect the negative (−, usually black) cable first.
3. Then disconnect the positive (+, usually red) cable.

Putting a battery in:
1. Connect the positive (+, red) cable first.
2. Connect the negative (−, black) cable last.
3. Tighten both clamps so they can't twist by hand, and check the battery is held down.

Why: the negative side is connected to the car's metal body. With the negative cable off, \
a wrench that touches the body while you work on the positive terminal can't short or spark.

- Wear eye protection, and don't let a tool touch both terminals at once.
- Some cars lose radio presets or need the windows reset after the battery is off."""

# Only the columns written here; no car and no author means "All cars", added by the app.
tips = sa.table(
    "tips",
    sa.column("id", sa.Uuid()),
    sa.column("title", sa.String()),
    sa.column("body", sa.Text()),
    sa.column("created_at", app.models.UTCDateTime(timezone=True)),
)


def upgrade() -> None:
    op.bulk_insert(
        tips, [{"id": TIP_ID, "title": TITLE, "body": BODY, "created_at": datetime.now(UTC)}]
    )


def downgrade() -> None:
    op.execute(tips.delete().where(tips.c.id == TIP_ID))
