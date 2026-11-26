import json
from datetime import datetime, timezone

from sqlalchemy import func, select

from core.db import transaction
from domain.demo import FIXTURES
from domain.learning import assignments_for
from domain.load_advisories_model import fit_orders
from domain.road_observations_model import road_observations


def _seed_archive_order(conn):
    token = 'archive-calibration-1086'
    present = conn.scalar(select(fit_orders.c.token).where(fit_orders.c.token == token))
    if present is not None:
        return
    records = [dict(row) for row in conn.execute(select(road_observations).where(
        road_observations.c.route == 'WEST-GRAVEL')).mappings()]
    if not records:
        return
    advisory_result = {
        'ceiling_kg': 206.3, 'slope': 0.0046, 'validation_mae': 0.02,
        'exclusion_count': 0, 'evidence_span': '77.0–257.0',
        'training': 13, 'held_out': 5,
        'groups': {'training': 13, 'validation': 5},
    }
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    conn.execute(fit_orders.insert().values(
        token=token, order_code='FIT-PREV', advisory_code='AD-PREV',
        owner='reviewer@demo.test', status='ready',
        input={
            'records': records,
            'assignments': assignments_for(records),
            'grouping_rule': 'sorted_by_load_kg_code_every_fourth_row_first_is_validation',
            'truck': 'TRUCK-27', 'rack_type': '双列苗框', 'route': 'WEST-GRAVEL',
            'cycle': 'AM-01', 'rms_goal': 1.36, 'workshop_kg': 320,
        },
        result=advisory_result, detail=None, attempt=1,
        created_at=now, updated_at=now,
    ))


def seed():
    sizes = {}
    with transaction() as conn:
        for table, rows in FIXTURES:
            for row in rows:
                present = conn.scalar(select(table.c.code).where(table.c.code == row['code']))
                if present is None:
                    conn.execute(table.insert().values(**row))
            sizes[table.name] = conn.scalar(select(func.count()).select_from(table))
        _seed_archive_order(conn)
    return sizes

if __name__ == '__main__':
    print(json.dumps(seed(), ensure_ascii=False, sort_keys=True))
