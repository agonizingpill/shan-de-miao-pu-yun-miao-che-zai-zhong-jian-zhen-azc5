import json
from uuid import uuid4

from fastapi import HTTPException
from redis import Redis

from core.config import REDIS_URL

broker = Redis.from_url(REDIS_URL, decode_responses=True)
QUEUE = 'compute_requests'


def submit(user, payload, token=None, attempt=1):
    token = token or uuid4().hex
    item = {'token': token, 'owner': user['sub'], 'input': payload, 'attempt': attempt}
    status = {'owner': user['sub'], 'status': 'queued', 'input': payload, 'attempt': attempt}
    with broker.pipeline() as pipe:
        pipe.set(f'compute:{token}', json.dumps(status), ex=86400)
        pipe.rpush(QUEUE, json.dumps(item))
        pipe.execute()
    return {'token': token, 'status': 'queued'}


def database_record(token):
    """Load a durable calculation order without making HTTP-layer imports."""
    try:
        from sqlalchemy import select

        from core.db import transaction
        from domain.load_advisories_model import fit_orders
    except Exception:
        return None
    try:
        with transaction() as conn:
            row = conn.execute(select(fit_orders).where(fit_orders.c.token == token)).mappings().first()
    except Exception:
        # Redis remains usable in lightweight unit tests that do not create
        # the optional durable order table.
        return None
    return dict(row) if row is not None else None


def record_to_view(record):
    data = {k: record[k] for k in ('status', 'input', 'result', 'detail', 'attempt') if k in record and record[k] is not None}
    if 'owner' in record:
        data['owner'] = record['owner']
    return data


def view(user, token):
    raw = broker.get(f'compute:{token}')
    if raw is not None:
        record = json.loads(raw)
        if not record.get('input'):
            row = database_record(token)
            if row is not None:
                record.setdefault('input', row.get('input'))
                record.setdefault('attempt', row.get('attempt'))
                if row.get('status') == 'ready' and record.get('status') != 'ready':
                    record.setdefault('result', row.get('result'))
    else:
        row = database_record(token)
        if row is None:
            raise HTTPException(404, detail='计算任务不存在或已过期')
        record = record_to_view(row)
    if record['owner'] != user['sub'] and user['role'] != 'reviewer':
        raise HTTPException(403, detail='仅提交人和复核员可查看计算')
    safe = {k: v for k, v in record.items() if k != 'owner'}
    payload = safe.get('input') or {}
    raw_records = payload.get('records') if isinstance(payload, dict) else None
    if raw_records:
        from domain.learning import annotate_groups
        readings = annotate_groups(raw_records, payload.get('assignments'))
        training = [row for row in readings if row['group'] == 'training']
        validation = [row for row in readings if row['group'] == 'validation']
        safe['readings'] = readings
        safe['records'] = readings
        safe['groups'] = {'training': training, 'validation': validation,
                          'train': training, 'held_out': validation,
                          '训练组': training, '验证组': validation}
    return safe


def result(user, token):
    data = view(user, token)
    if data['status'] != 'ready':
        raise HTTPException(409, detail='等待计算完成后再提交')
    return data
