"""phase8_flexible_amount_and_manual_valuation

Revision ID: 7d42a86d9b34
Revises: 3c8491c1b23e
Create Date: 2026-11-28 17:21:31.579310
"""

from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa


revision: str = '7d42a86d9b34'
down_revision: str | Sequence[str] | None = '3c8491c1b23e'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column('portfolio_holdings', sa.Column('manual_current_value_inr', sa.Numeric(precision=18, scale=4), nullable=True))
    op.add_column('portfolio_holdings', sa.Column('valuation_mode', sa.String(length=16), nullable=False, server_default='nav'))
    op.alter_column('portfolio_holdings', 'total_units',
               existing_type=sa.NUMERIC(precision=18, scale=6),
               nullable=True)
    op.alter_column('portfolio_holdings', 'avg_cost_price',
               existing_type=sa.NUMERIC(precision=18, scale=6),
               nullable=True)
    op.alter_column('portfolio_transactions', 'units',
               existing_type=sa.NUMERIC(precision=18, scale=6),
               nullable=True)
    op.alter_column('portfolio_transactions', 'price_per_unit',
               existing_type=sa.NUMERIC(precision=18, scale=6),
               nullable=True)
    op.drop_constraint('ck_txn_units_positive', 'portfolio_transactions', type_='check')
    op.drop_constraint('ck_txn_price_non_neg', 'portfolio_transactions', type_='check')
    op.drop_constraint('ck_txn_amount_non_neg', 'portfolio_transactions', type_='check')
    op.create_check_constraint('ck_txn_units_positive', 'portfolio_transactions', 'units IS NULL OR units > 0')
    op.create_check_constraint('ck_txn_price_non_neg', 'portfolio_transactions', 'price_per_unit IS NULL OR price_per_unit >= 0')
    op.create_check_constraint('ck_txn_amount_non_neg', 'portfolio_transactions', 'gross_amount_inr > 0')


def downgrade() -> None:
    op.drop_constraint('ck_txn_amount_non_neg', 'portfolio_transactions', type_='check')
    op.drop_constraint('ck_txn_price_non_neg', 'portfolio_transactions', type_='check')
    op.drop_constraint('ck_txn_units_positive', 'portfolio_transactions', type_='check')
    op.create_check_constraint('ck_txn_units_positive', 'portfolio_transactions', 'units > 0')
    op.create_check_constraint('ck_txn_price_non_neg', 'portfolio_transactions', 'price_per_unit >= 0')
    op.create_check_constraint('ck_txn_amount_non_neg', 'portfolio_transactions', 'gross_amount_inr >= 0')
    op.alter_column('portfolio_transactions', 'price_per_unit',
               existing_type=sa.NUMERIC(precision=18, scale=6),
               nullable=False)
    op.alter_column('portfolio_transactions', 'units',
               existing_type=sa.NUMERIC(precision=18, scale=6),
               nullable=False)
    op.alter_column('portfolio_holdings', 'avg_cost_price',
               existing_type=sa.NUMERIC(precision=18, scale=6),
               nullable=False)
    op.alter_column('portfolio_holdings', 'total_units',
               existing_type=sa.NUMERIC(precision=18, scale=6),
               nullable=False)
    op.drop_column('portfolio_holdings', 'valuation_mode')
    op.drop_column('portfolio_holdings', 'manual_current_value_inr')
