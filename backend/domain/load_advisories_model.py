from sqlalchemy import Boolean, CheckConstraint, Column, DateTime, Float, ForeignKey, Integer, JSON, String, Table

from core.db import metadata


load_advisories = Table('load_advisories', metadata,
    Column('code', String(64), primary_key=True),
    Column('truck', String(160), ForeignKey('truck_racks.code'), nullable=False),
    Column('route', String(160), nullable=False),
    Column('cycle', String(160), nullable=False),
    Column('rms_goal', Float, nullable=False),
    Column('ceiling_kg', Float, nullable=False),
    Column('slope', Float, nullable=False),
    Column('validation_mae', Float, nullable=False),
    Column('exclusion_count', Integer, nullable=False),
    Column('evidence_span', String(160), nullable=False),
    Column('token', String(64), nullable=False, unique=True),
    CheckConstraint('ceiling_kg >= 0'),
    CheckConstraint('slope > 0'),
    CheckConstraint('validation_mae >= 0'),
)


# A durable calculation order.  Redis is a transport/cache; this row keeps the
# application-time reading snapshot and split available after its key expires.
fit_orders = Table('load_fit_orders', metadata,
    Column('token', String(64), primary_key=True),
    Column('order_code', String(64), nullable=True, unique=True),
    Column('advisory_code', String(64), nullable=True),
    Column('owner', String(160), nullable=False),
    Column('status', String(32), nullable=False),
    Column('input', JSON, nullable=False),
    Column('result', JSON, nullable=True),
    Column('detail', String(500), nullable=True),
    Column('attempt', Integer, nullable=False, server_default='1'),
    Column('created_at', DateTime, nullable=False),
    Column('updated_at', DateTime, nullable=False),
)
