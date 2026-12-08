"""The paper check and improvement plans belong to module leaders, not section teachers

Revision ID: 0074_integrity_leaders_only
Revises: 0073_elective_pool
Create Date: 2026-12-08 00:00:00.000000

Section teachers enter marks and write the end report. Checking the question paper
against the COs and drafting improvement plans is the module leader's review work, so
the Section Teacher role loses integrity.read and integrity.manage. Module leaders,
program coordinators and super admins keep them.
"""

from typing import Sequence, Union

from alembic import op

revision: str = "0074_integrity_leaders_only"
down_revision: Union[str, None] = "0073_elective_pool"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute(
        """
        DELETE FROM iam.role_permissions rp
        USING iam.roles r, iam.permissions p
        WHERE rp.role_id = r.id
          AND rp.permission_id = p.id
          AND r.name = 'Section Teacher'
          AND p.code IN ('integrity.read', 'integrity.manage')
        """
    )


def downgrade() -> None:
    op.execute(
        """
        INSERT INTO iam.role_permissions (role_id, permission_id)
        SELECT r.id, p.id
        FROM iam.roles r
        JOIN iam.permissions p ON p.code IN ('integrity.read', 'integrity.manage')
        WHERE r.name = 'Section Teacher'
        ON CONFLICT DO NOTHING
        """
    )
