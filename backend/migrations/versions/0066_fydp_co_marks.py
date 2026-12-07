"""FYDP courses carry each CO's full marks; the FYDP Committee uploads FYDP marks

Revision ID: 0066_fydp_co_marks
Revises: 0065_fydp
Create Date: 2026-12-08 00:00:00.000000
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0066_fydp_co_marks"
down_revision: Union[str, None] = "0065_fydp"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_PERMISSION = "fydp.marks.upload"
_DESCRIPTION = "Upload the FYDP marks file (marks per CO) for every section of an FYDP course"
_ROLES = ["Super Admin", "Program Coordinator", "FYDP Committee"]
_COMMITTEE_DESCRIPTION = "Uploads the final FYDP marks (per CO) for FYDP courses"
_COMMITTEE_DESCRIPTION_0065 = "Runs the Final Year Design Project: groups, boards, decisions, results"


def upgrade() -> None:
    op.add_column(
        "courses",
        sa.Column("fydp_co_marks", sa.dialects.postgresql.JSONB(), nullable=True),
        schema="curriculum",
    )
    op.execute(
        sa.text(
            """
            INSERT INTO iam.permissions (code, description, tier, module)
            VALUES (:code, :description, 'SYSTEM', 'fydp')
            ON CONFLICT (code) DO NOTHING
            """
        ).bindparams(code=_PERMISSION, description=_DESCRIPTION)
    )
    op.execute(
        sa.text(
            """
            INSERT INTO iam.role_permissions (role_id, permission_id)
            SELECT r.id, p.id
            FROM iam.roles r JOIN iam.permissions p ON p.code = :code
            WHERE r.name = ANY(:roles)
            ON CONFLICT DO NOTHING
            """
        ).bindparams(code=_PERMISSION, roles=_ROLES)
    )
    op.execute(
        sa.text(
            "UPDATE iam.roles SET description = :new WHERE name = 'FYDP Committee' AND description = :old"
        ).bindparams(new=_COMMITTEE_DESCRIPTION, old=_COMMITTEE_DESCRIPTION_0065)
    )


def downgrade() -> None:
    op.execute(
        sa.text(
            "UPDATE iam.roles SET description = :old WHERE name = 'FYDP Committee' AND description = :new"
        ).bindparams(new=_COMMITTEE_DESCRIPTION, old=_COMMITTEE_DESCRIPTION_0065)
    )
    op.execute(
        sa.text(
            """
            DELETE FROM iam.role_permissions rp
            USING iam.permissions p
            WHERE rp.permission_id = p.id AND p.code = :code
            """
        ).bindparams(code=_PERMISSION)
    )
    op.execute(sa.text("DELETE FROM iam.permissions WHERE code = :code").bindparams(code=_PERMISSION))
    op.drop_column("courses", "fydp_co_marks", schema="curriculum")
