from alembic import op
import sqlalchemy as sa
revision='0002_demo'
down_revision='0001_core'
def upgrade():
    op.create_table('demo_records',sa.Column('id',sa.Integer,primary_key=True),sa.Column('employee_id',sa.Integer,sa.ForeignKey('employees.id'),nullable=False),sa.Column('kind',sa.String,nullable=False),sa.Column('payload',sa.String,nullable=False),sa.Column('created',sa.String,nullable=False))
    op.create_index('ix_demo_records_employee_id','demo_records',['employee_id'])
def downgrade(): op.drop_table('demo_records')
