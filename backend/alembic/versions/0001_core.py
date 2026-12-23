from alembic import op
import sqlalchemy as sa
revision='0001_core'
down_revision=None

def upgrade():
    op.create_table('employees',sa.Column('id',sa.Integer,primary_key=True),sa.Column('name',sa.String,nullable=False),sa.Column('email',sa.String,nullable=False,unique=True),sa.Column('password',sa.String,nullable=False),sa.Column('role',sa.String,nullable=False),sa.Column('department',sa.String,nullable=False),sa.Column('manager_id',sa.Integer,sa.ForeignKey('employees.id')),sa.Column('active',sa.Boolean,nullable=False))
    op.create_table('work_sessions',sa.Column('id',sa.Integer,primary_key=True),sa.Column('employee_id',sa.Integer,sa.ForeignKey('employees.id'),nullable=False),sa.Column('started',sa.String,nullable=False),sa.Column('ended',sa.String))
    op.create_index('ix_work_sessions_employee_id','work_sessions',['employee_id'])
    op.create_table('breaks',sa.Column('id',sa.Integer,primary_key=True),sa.Column('session_id',sa.Integer,sa.ForeignKey('work_sessions.id'),nullable=False),sa.Column('started',sa.String,nullable=False),sa.Column('ended',sa.String))
    op.create_index('ix_breaks_session_id','breaks',['session_id'])
    op.create_table('business_events',sa.Column('id',sa.Integer,primary_key=True),sa.Column('employee_id',sa.Integer,sa.ForeignKey('employees.id'),nullable=False),sa.Column('source',sa.String,nullable=False),sa.Column('external_id',sa.String,nullable=False),sa.Column('description',sa.String,nullable=False),sa.Column('occurred',sa.String,nullable=False),sa.UniqueConstraint('source','external_id'))
def downgrade():
    for t in ['business_events','breaks','work_sessions','employees']: op.drop_table(t)
