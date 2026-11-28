"""phase9_link_transactions_to_goals

Revision ID: 6c6746843b4a
Revises: 7d42a86d9b34
Create Date: 2026-11-28 21:37:40.190312
"""

from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa


revision: str = '6c6746843b4a'
down_revision: str | Sequence[str] | None = '7d42a86d9b34'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column('portfolio_transactions', sa.Column('goal_id', sa.UUID(), nullable=True))
    op.create_index('ix_portfolio_txns_user_goal', 'portfolio_transactions', ['user_id', 'goal_id'], unique=False)
    op.create_foreign_key(
        'fk_portfolio_transactions_goal_id',
        'portfolio_transactions',
        'financial_goals',
        ['goal_id'],
        ['id'],
        ondelete='SET NULL',
    )


def downgrade() -> None:
    op.drop_constraint('fk_portfolio_transactions_goal_id', 'portfolio_transactions', type_='foreignkey')
    op.drop_index('ix_portfolio_txns_user_goal', table_name='portfolio_transactions')
    op.drop_column('portfolio_transactions', 'goal_id')
