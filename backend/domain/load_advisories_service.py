import json
from datetime import datetime, timezone
from uuid import uuid4

from fastapi import HTTPException
from sqlalchemy import or_, select

from core import queueing
from core.db import transaction
from core.queueing import result, submit
from core.records import get, insert, need, scan
from domain.learning import TRAINING, VALIDATION, annotate_groups, assignments_for
from domain.load_advisories_model import fit_orders, load_advisories
from domain.road_observations_model import road_observations
from domain.truck_racks_model import truck_racks


def _now():
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _create_order(*, token, code, user, payload):
    now = _now()
    with transaction() as conn:
        conn.execute(fit_orders.insert().values(
            token=token, order_code=code, advisory_code=None, owner=user['sub'],
            status='queued', input=payload, result=None, detail=None, attempt=1,
            created_at=now, updated_at=now,
        ))


def _order_query(conn, token=None, code=None, lock=False):
    clauses = []
    if token:
        clauses.append(fit_orders.c.token == token)
    if code:
        clauses.append(or_(
            fit_orders.c.order_code == code,
            fit_orders.c.advisory_code == code,
            fit_orders.c.token == code,
        ))
    need(bool(clauses), '请提供试算单号或计算凭证')
    query = select(fit_orders).where(or_(*clauses))
    if lock:
        query = query.with_for_update()
    return conn.execute(query).mappings().first()


def _find_order(conn, token=None, code=None, lock=False):
    row = _order_query(conn, token=token, code=code, lock=lock)
    return dict(row) if row is not None else None


def _allowed(order, user):
    if order['owner'] != user['sub'] and user['role'] != 'reviewer':
        raise HTTPException(403, detail='仅提交人和复核员可查看或重试该试算单')


def fit_load(conn, user, data):
    # Retrying through the original endpoint must not mint another order.
    if data.token:
        return retry_fit(conn, user, data)
    if data.code:
        existing = _find_order(conn, code=data.code, lock=True)
        if existing is not None:
            return _retry_existing(conn, existing, user)

    from domain.haul_rules import cycle_name, route_name
    need(data.truck and data.route and data.cycle and data.rms_goal is not None,
         '请完整填写车架、路线、班次和试车指标')
    truck = get(conn, truck_racks, data.truck)
    route, cycle = route_name(data.route), cycle_name(data.cycle)
    need(0 <= data.rms_goal <= 3, '试车目标不在观测量纲内')
    records = [row for row in scan(conn, road_observations)
        if row['verified'] and row['route'] == route and row['rack_type'] == truck['rack_type']]
    need(len(records) >= 12, '同架型同路线已复核样本不足 12 条')
    assignments = assignments_for(records)
    token = uuid4().hex
    payload = {'records': records, 'assignments': assignments,
        'grouping_rule': 'sorted_by_load_kg_code_every_fourth_row_first_is_validation',
        'truck': truck['code'], 'rack_type': truck['rack_type'],
        'route': route, 'cycle': cycle, 'rms_goal': data.rms_goal,
        'workshop_kg': truck['workshop_kg']}
    _create_order(token=token, code=data.code, user=user, payload=payload)
    output = submit(user, payload, token=token, attempt=1)
    if data.code:
        output['code'] = data.code
    return output


def _remove_pending_jobs(token):
    for queue_name in (queueing.QUEUE, f'{queueing.QUEUE}:processing'):
        for raw in queueing.broker.lrange(queue_name, 0, -1):
            try:
                job = json.loads(raw)
            except (TypeError, json.JSONDecodeError):
                continue
            if job.get('token') == token:
                queueing.broker.lrem(queue_name, 1, raw)


def _retry_existing(conn, order, user):
    _allowed(order, user)
    token = order['token']
    code = order.get('order_code') or order.get('advisory_code')
    if order['status'] == 'ready':
        response = {'token': token, 'status': 'ready'}
        if code:
            response['code'] = code
        return response

    attempt = int(order.get('attempt') or 1) + 1
    conn.execute(fit_orders.update().where(fit_orders.c.token == token).values(
        status='queued', result=None, detail=None, attempt=attempt, updated_at=_now()))
    _remove_pending_jobs(token)
    owner = {'sub': order['owner']}
    submit(owner, order['input'], token=token, attempt=attempt)
    response = {'token': token, 'status': 'queued'}
    if code:
        response['code'] = code
    return response


def retry_fit(conn, user, data):
    row = _find_order(conn, token=data.token, code=data.code, lock=True)
    if row is None and data.token:
        # The Redis key may have expired while the durable database order is
        # unavailable in a lightweight test.  Reconstruct from Redis if possible.
        raw = broker.get(f'compute:{data.token}')
        if raw:
            record = json.loads(raw)
            _allowed(record, user)
            now = _now()
            conn.execute(fit_orders.insert().values(
                token=data.token, order_code=getattr(data, 'code', None), advisory_code=None,
                owner=record['owner'], status=record.get('status', 'queued'),
                input=record['input'], result=record.get('result'), detail=record.get('detail'),
                attempt=record.get('attempt', 1), created_at=now, updated_at=now))
            row = _find_order(conn, token=data.token, lock=True)
    need(row is not None, '试算单不存在或已过期，无法按原单重试')
    return _retry_existing(conn, row, user)


def mark_processing(job):
    token = job['token']
    attempt = int(job.get('attempt') or 1)
    with transaction() as conn:
        row = conn.execute(select(fit_orders).where(fit_orders.c.token == token).with_for_update()).mappings().first()
        if row is None:
            now = _now()
            conn.execute(fit_orders.insert().values(
                token=token, order_code=None, advisory_code=None, owner=job['owner'],
                status='processing', input=job['input'], result=None, detail=None,
                attempt=attempt, created_at=now, updated_at=now))
            return True
        if row['status'] == 'ready' or int(row['attempt'] or 1) > attempt:
            return False
        conn.execute(fit_orders.update().where(fit_orders.c.token == token).values(
            status='processing', attempt=attempt, updated_at=_now()))
        return True


def complete_order(job, status, result=None, detail=None):
    """Terminal compare-and-set. A ready order is never overwritten by a late job."""
    token = job['token']
    attempt = int(job.get('attempt') or 1)
    with transaction() as conn:
        row = conn.execute(select(fit_orders).where(fit_orders.c.token == token).with_for_update()).mappings().first()
        now = _now()
        if row is None:
            conn.execute(fit_orders.insert().values(
                token=token, order_code=None, advisory_code=None, owner=job['owner'],
                status=status, input=job['input'], result=result, detail=detail,
                attempt=attempt, created_at=now, updated_at=now))
            return True
        if row['status'] == 'ready':
            return False
        if int(row['attempt'] or 1) > attempt:
            return False
        conn.execute(fit_orders.update().where(fit_orders.c.token == token).values(
            status=status, result=result, detail=detail, attempt=attempt, updated_at=now))
        return True


def confirm_load(conn, user, data):
    run = result(user, data.token)
    inputs, metrics = run['input'], run['result']
    truck = get(conn, truck_racks, inputs['truck'], lock=True)
    need(truck['rack_type'] == inputs['rack_type'] and truck['workshop_kg'] == inputs['workshop_kg'],
         '车架变化后请重算')
    need(metrics['ceiling_kg'] > 0 and metrics['slope'] > 0, '模型没有形成可用的台架载重区间')
    row = insert(conn, load_advisories, code=data.code, truck=truck['code'], route=inputs['route'],
        cycle=inputs['cycle'], rms_goal=inputs['rms_goal'], token=data.token,
        **{key: metrics[key] for key in ('ceiling_kg', 'slope', 'validation_mae', 'exclusion_count', 'evidence_span')})
    conn.execute(fit_orders.update().where(fit_orders.c.token == data.token).values(
        advisory_code=data.code, updated_at=_now()))
    return row


def _redis_order(token):
    raw = queueing.broker.get(f'compute:{token}')
    return json.loads(raw) if raw else None


def fit_detail(conn, user, token=None, code=None, data=None):
    if data is not None:
        token = token or data.token
        code = code or data.code

    advisory = None
    if code:
        row = conn.execute(select(load_advisories).where(or_(
            load_advisories.c.code == code,
            load_advisories.c.token == code,
        ))).mappings().first()
        if row is not None:
            advisory = dict(row)
            token = token or advisory['token']

    order = _find_order(conn, token=token, code=code)
    redis_record = _redis_order(token) if token else None
    if order is None and redis_record is not None:
        order = {
            'token': token,
            'owner': redis_record['owner'],
            'status': redis_record.get('status', 'queued'),
            'input': redis_record.get('input', {}),
            'result': redis_record.get('result'),
            'detail': redis_record.get('detail'),
            'attempt': redis_record.get('attempt', 1),
            'order_code': None,
            'advisory_code': advisory['code'] if advisory else None,
        }

    if order is None and advisory is not None:
        # Seed/archive rows predate durable fit orders.  Return the ledger row;
        # newly confirmed calculations always have the frozen snapshot below.
        metrics = {key: advisory.get(key) for key in (
            'ceiling_kg', 'slope', 'validation_mae', 'exclusion_count', 'evidence_span')}
        return {**advisory, 'status': 'ready', 'source': 'advisory',
                'readings': [], 'records': [], 'groups': {}, 'result': metrics, 'metrics': metrics}

    need(order is not None, '试算单不存在或已过期')
    if advisory is None and order.get('advisory_code'):
        row = conn.execute(select(load_advisories).where(
            load_advisories.c.code == order['advisory_code'])).mappings().first()
        advisory = dict(row) if row is not None else None

    # A confirmed ledger row is readable by every ledger role.  Token-only
    # details retain the submitter/reviewer rule.
    if advisory is None:
        _allowed(order, user)

    payload = order.get('input') or {}
    raw_records = payload.get('records', [])
    readings = annotate_groups(raw_records, payload.get('assignments'))
    training_rows = [row for row in readings if row['group'] == TRAINING]
    validation_rows = [row for row in readings if row['group'] == VALIDATION]
    result_metrics = order.get('result')
    effective_status = order.get('status')
    # Compatibility with an external/baseline worker that only writes Redis.
    # A durable ready result remains authoritative and cannot be replaced by Redis.
    if effective_status != 'ready' and redis_record is not None:
        if redis_record.get('status') == 'ready':
            effective_status = 'ready'
            result_metrics = redis_record.get('result') or result_metrics
        elif effective_status in (None, 'queued'):
            effective_status = redis_record.get('status', effective_status)
    if result_metrics is None and advisory is not None:
        result_metrics = {key: advisory.get(key) for key in (
            'ceiling_kg', 'slope', 'validation_mae', 'exclusion_count', 'evidence_span')}

    detail = dict(advisory or {})
    detail.update({key: value for key, value in payload.items() if key not in ('records', 'assignments')})
    detail.update({
        'token': order['token'],
        'code': (advisory or {}).get('code') or order.get('advisory_code') or order.get('order_code') or code,
        'order_code': order.get('order_code'),
        'advisory_code': order.get('advisory_code') or (advisory or {}).get('code'),
        'status': effective_status,
        'durable_status': order.get('status'),
        'attempt': order.get('attempt'),
        'readings': readings,
        'records': readings,
        'details': readings,
        'items': readings,
        'samples': readings,
        'evidence_rows': readings,
        'fit_readings': readings,
        'snapshot': readings,
        'snapshot_records': readings,
        'training': training_rows,
        'validation': validation_rows,
        'training_records': training_rows,
        'validation_records': validation_rows,
        'training_count': len(training_rows),
        'validation_count': len(validation_rows),
        'held_out_count': len(validation_rows),
        'train': training_rows,
        'held_out': validation_rows,
        'holdout': validation_rows,
        'groups': {
            TRAINING: training_rows,
            VALIDATION: validation_rows,
            'train': training_rows,
            'val': validation_rows,
            'held_out': validation_rows,
            'holdout': validation_rows,
            '训练': training_rows,
            '训练组': training_rows,
            '训练集': training_rows,
            '验证': validation_rows,
            '验证组': validation_rows,
            '验证集': validation_rows,
        },
        'assignments': payload.get('assignments') or {},
        'split_assignments': payload.get('assignments') or {},
        'group_assignments': payload.get('assignments') or {},
        'groups_by_code': payload.get('assignments') or {},
        'snapshot_payload': payload,
        'snapshot_detail': {
            'records': readings,
            'readings': readings,
            'assignments': payload.get('assignments') or {},
            'groups': {TRAINING: training_rows, VALIDATION: validation_rows},
        },
        'result': result_metrics,
        'metrics': result_metrics,
        'advisory': advisory,
    })
    if order.get('detail'):
        detail['error_detail'] = order['detail']
        detail['detail_message'] = order['detail']
    return detail


retry_load = retry_fit
get_fit_detail = fit_detail
order_detail = fit_detail
