from types import SimpleNamespace

from sqlalchemy import select

from core.records import get, insert, need, update
from domain.road_observations_model import road_observations
from domain.road_observations_schemas import VerifyRun


def record_run(conn, user, data):
    from domain.haul_rules import rack_family, route_name
    need(0 < data.load_kg <= 400 and 0 <= data.rms <= 3, '数值超出台架录入范围')
    need(data.sensor_ref.startswith('SENS-'), '缺试车仪器记录号')
    payload = data.model_dump() | {'rack_type': rack_family(data.rack_type),
         'route': route_name(data.route)}
    return insert(conn, road_observations, **payload, verified=False)


def _find_run(conn, *, code=None, sensor_ref=None, lock=False):
    need(code or sensor_ref, '请提供观察编号或仪器记录号')
    query = select(road_observations)
    if sensor_ref:
        query = query.where(road_observations.c.sensor_ref == sensor_ref)
    else:
        query = query.where(road_observations.c.code == code)
    if lock:
        query = query.with_for_update()
    row = conn.execute(query).mappings().first()
    if row is None and sensor_ref and code:
        query = select(road_observations).where(road_observations.c.code == code)
        if lock:
            query = query.with_for_update()
        row = conn.execute(query).mappings().first()
    need(row is not None, f'找不到仪器记录 {sensor_ref or code}')
    return dict(row)


def get_run(conn, code=None, sensor_ref=None):
    return _find_run(conn, code=code, sensor_ref=sensor_ref)


def verify_run(conn, user, data):
    row = _find_run(conn, code=data.observation, sensor_ref=data.sensor_ref, lock=True)
    has_correction = data.load_kg is not None or data.rms is not None
    need(not row['verified'] or has_correction, '该试车记录已复核')
    values = {}
    load_kg = data.load_kg if data.load_kg is not None else row['load_kg']
    rms = data.rms if data.rms is not None else row['rms']
    need(0 < load_kg <= 400 and 0 <= rms <= 3, '数值超出台架录入范围')
    if data.load_kg is not None:
        values['load_kg'] = data.load_kg
    if data.rms is not None:
        values['rms'] = data.rms
    values['verified'] = True
    return update(conn, road_observations, row['code'], **values)


def correct_run(conn, user, data):
    row = _find_run(conn, code=data.observation, sensor_ref=data.sensor_ref, lock=True)

    load_kg = data.load_kg if data.load_kg is not None else row['load_kg']
    rms = data.rms if data.rms is not None else row['rms']
    need(0 < load_kg <= 400 and 0 <= rms <= 3, '数值超出台架录入范围')
    need(data.load_kg is not None or data.rms is not None or data.verified is not None
         or data.verify is not None, '请至少填写一项更正数值或复核状态')

    values = {}
    changed = False
    if data.load_kg is not None and data.load_kg != row['load_kg']:
        values['load_kg'] = data.load_kg
        changed = True
    if data.rms is not None and data.rms != row['rms']:
        values['rms'] = data.rms
        changed = True

    verified = data.verified
    if verified is None:
        verified = data.verify
    if verified is not None:
        values['verified'] = verified
    # Without an explicit flag, preserve the existing review state.  Newly
    # recorded rows remain unverified until the existing review action completes.

    if values:
        row = update(conn, road_observations, row['code'], **values)
    return row


def correct_batch(conn, user, data):
    items = data.items or data.corrections or data.runs
    if not items:
        identifiers = [('observation', value) for value in (data.observations or []) + (data.codes or [])]
        identifiers += [('sensor_ref', value) for value in (data.sensor_refs or [])]
        items = [SimpleNamespace(**{field: value, 'observation': None if field == 'sensor_ref' else value,
                                    'sensor_ref': value if field == 'sensor_ref' else None,
                                    'load_kg': None, 'rms': None,
                                    'verified': None, 'verify': None})
                 for field, value in identifiers]
    need(bool(items), '请提供整批更正记录')
    global_verified = data.verified if data.verified is not None else data.verify
    rows = []
    for item in items:
        if global_verified is not None and item.verified is None and item.verify is None:
            item = item.model_copy(update={'verified': global_verified}) if hasattr(item, 'model_copy') \
                else SimpleNamespace(**{**item.__dict__, 'verified': global_verified})
        rows.append(correct_run(conn, user, item))
    return rows


def verify_batch(conn, user, data):
    items = data.items or data.runs
    if not items:
        identifiers = []
        sensor_refs = list(data.sensor_refs or [])
        observations = list(data.observations or []) + list(data.codes or [])
        rows = []
        for value in observations:
            rows.append(verify_run(conn, user, VerifyRun(observation=value)))
        for value in sensor_refs:
            rows.append(verify_run(conn, user, VerifyRun(sensor_ref=value)))
        need(bool(observations or sensor_refs), '请提供整批复核记录')
        return rows
    return [verify_run(conn, user, item) for item in items]


correct_reading = correct_run
update_run = correct_run
revise_run = correct_run
