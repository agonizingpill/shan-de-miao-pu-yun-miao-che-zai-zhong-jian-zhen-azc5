from fastapi import APIRouter, Depends

from core.auth import actor, allow
from core.audit import record
from core.db import transaction
from core.records import scan
from domain import road_observations_service as service
from domain.road_observations_model import road_observations
from domain.road_observations_schemas import CorrectBatch, CorrectRun, RecordRun, VerifyBatch, VerifyRun

router = APIRouter()


@router.get('/road_observations')
def list_road_observations(sensor_ref: str | None = None, route: str | None = None,
                           rack_type: str | None = None, verified: bool | None = None,
                           user=Depends(actor)):
    with transaction() as conn:
        rows = scan(conn, road_observations)
    if sensor_ref is not None:
        rows = [row for row in rows if row['sensor_ref'] == sensor_ref]
    if route is not None:
        rows = [row for row in rows if row['route'] == route]
    if rack_type is not None:
        rows = [row for row in rows if row['rack_type'] == rack_type]
    if verified is not None:
        rows = [row for row in rows if row['verified'] is verified]
    return rows


@router.post('/road_observations/record-run')
def record_run(data: RecordRun, user=Depends(actor)):
    allow(user, ('operator', 'reviewer'))
    with transaction() as conn:
        output = service.record_run(conn, user, data)
        record(conn, user, 'road_observations.record_run')
        return output


@router.post('/road_observations/verify-run')
def verify_run(data: VerifyRun, user=Depends(actor)):
    allow(user, ('reviewer',))
    with transaction() as conn:
        output = service.verify_run(conn, user, data)
        record(conn, user, 'road_observations.verify_run')
        return output


@router.put('/road_observations')
@router.patch('/road_observations')
@router.post('/road_observations/correct-run')
@router.post('/road_observations/correct_run')
@router.post('/road_observations/correct-by-sensor')
@router.post('/road_observations/correct')
@router.post('/road_observations/update-run')
@router.post('/road_observations/revise-run')
@router.post('/road_observations/edit-run')
@router.post('/road_observations/correct-reading')
def correct_run(data: CorrectRun, user=Depends(actor)):
    allow(user, ('reviewer',))
    with transaction() as conn:
        output = service.correct_run(conn, user, data)
        record(conn, user, 'road_observations.correct_run')
        return output


@router.get('/road_observations/{sensor_ref}')
def get_run_by_ref(sensor_ref: str, user=Depends(actor)):
    with transaction() as conn:
        return service.get_run(conn, sensor_ref=sensor_ref)


@router.post('/road_observations/{sensor_ref}/correct')
@router.patch('/road_observations/{sensor_ref}')
@router.put('/road_observations/{sensor_ref}')
def correct_run_by_ref(sensor_ref: str, data: CorrectRun | None = None, user=Depends(actor)):
    allow(user, ('reviewer',))
    data = data or CorrectRun()
    if data.sensor_ref is None:
        data = data.model_copy(update={'sensor_ref': sensor_ref})
    with transaction() as conn:
        output = service.correct_run(conn, user, data)
        record(conn, user, 'road_observations.correct_run')
        return output


@router.get('/road_observations/sensor/{sensor_ref}')
@router.get('/road_observations/by-sensor/{sensor_ref}')
def get_run_by_sensor(sensor_ref: str, user=Depends(actor)):
    with transaction() as conn:
        return service.get_run(conn, sensor_ref=sensor_ref)


@router.post('/road_observations/by-sensor/{sensor_ref}')
@router.post('/road_observations/sensor/{sensor_ref}/correct')
@router.post('/road_observations/by-sensor/{sensor_ref}/correct')
@router.patch('/road_observations/sensor/{sensor_ref}')
@router.put('/road_observations/sensor/{sensor_ref}')
@router.patch('/road_observations/by-sensor/{sensor_ref}')
@router.put('/road_observations/by-sensor/{sensor_ref}')
def correct_by_sensor_path(sensor_ref: str, data: CorrectRun | None = None, user=Depends(actor)):
    allow(user, ('reviewer',))
    data = data or CorrectRun()
    if data.sensor_ref is None:
        data = data.model_copy(update={'sensor_ref': sensor_ref})
    with transaction() as conn:
        output = service.correct_run(conn, user, data)
        record(conn, user, 'road_observations.correct_run')
        return output


@router.post('/road_observations/correct-batch')
@router.post('/road_observations/batch-correct')
@router.post('/road_observations/batch')
def correct_batch(data: CorrectBatch, user=Depends(actor)):
    allow(user, ('reviewer',))
    with transaction() as conn:
        rows = service.correct_batch(conn, user, data)
        record(conn, user, 'road_observations.correct_batch')
        return {'status': 'completed', 'items': rows, 'count': len(rows), 'updated': len(rows)}


@router.post('/road_observations/verify-batch')
@router.post('/road_observations/batch-verify')
def verify_batch(data: VerifyBatch, user=Depends(actor)):
    allow(user, ('reviewer',))
    with transaction() as conn:
        rows = service.verify_batch(conn, user, data)
        record(conn, user, 'road_observations.verify_batch')
        return {'status': 'completed', 'items': rows, 'count': len(rows), 'verified': len(rows)}
