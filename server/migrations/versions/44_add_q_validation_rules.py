"""
Add validation_rules column to form_question_template_v2

Revision ID: 44_add_q_validation_rules
Revises: 43_add_preg_ga_vars
"""

import sqlalchemy as sa
from alembic import op

revision = "44_add_q_validation_rules"
down_revision = "43_add_preg_ga_vars"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column(
        "form_question_template_v2",
        sa.Column("validation_rules", sa.Text(), nullable=True),
    )


def downgrade():
    op.drop_column("form_question_template_v2", "validation_rules")
