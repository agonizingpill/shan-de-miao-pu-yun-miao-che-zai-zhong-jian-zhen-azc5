import json
import time
from pathlib import Path
from traceback import print_exc

from core.db import engine, metadata
from core.queueing import QUEUE, broker, database_record, record_to_view
from domain.learning import calculate
# Importing the service registers all domain tables on metadata.
from domain.load_advisories_service import complete_order, mark_processing

pulse = Path('/tmp/compute-heartbeat')


def recover_processing():
    """Requeue work acknowledged by BLMOVE but not finished before a restart."""
    for raw in broker.lrange(f'{QUEUE}:processing', 0, -1):
        with broker.pipeline() as pipe:
            pipe.lpush(QUEUE, raw)
            pipe.lrem(f'{QUEUE}:processing', 1, raw)
            pipe.execute()


def process_job(job):
    """Calculate one frozen job and durably compare-and-set its result."""
    token = job['token']
    attempt = int(job.get('attempt') or 1)
    base = {'owner': job['owner'], 'input': job['input'], 'attempt': attempt}
    try:
        mark_processing(job)
        metrics = calculate(job['input'])
        status = dict(base, status='ready', result=metrics)
        saved = complete_order(job, 'ready', result=metrics)
    except ValueError as exc:
        message = str(exc)
        status = dict(base, status='rejected', detail=message)
        saved = complete_order(job, 'rejected', detail=message)
    except Exception:
        print_exc()
        message = '计算失败，请检查输入和 worker 日志'
        status = dict(base, status='rejected', detail=message)
        saved = complete_order(job, 'rejected', detail=message)
    status['_saved'] = saved
    return status


def store_status_in_redis(token, status):
    saved = status.pop('_saved', True)
    if saved:
        broker.set(f'compute:{token}', json.dumps(status, allow_nan=False), ex=86400)
        return
    # Do not let this late response replace a ready/newer order.
    row = database_record(token)
    if row is not None:
        current = record_to_view(row)
        broker.set(f'compute:{token}', json.dumps(current, allow_nan=False), ex=86400)
    else:
        broker.set(f'compute:{token}', json.dumps(status, allow_nan=False), ex=86400)


def ensure_schema():
    # The API normally creates metadata; retry once to survive concurrent
    # first-boot CREATE TABLE races in compose.
    for attempt in range(5):
        try:
            metadata.create_all(engine)
            return
        except Exception:
            if attempt == 4:
                raise
            time.sleep(1)


def serve():
    ensure_schema()
    while True:
        broker.ping()
        pulse.touch()
        item = broker.blmove(QUEUE, f'{QUEUE}:processing', timeout=2, src='LEFT', dest='RIGHT')
        if item is None:
            continue
        job = json.loads(item)
        status = process_job(job)
        with broker.pipeline() as pipe:
            store_status_in_redis(job['token'], status)
            pipe.lrem(f'{QUEUE}:processing', 1, item)
            pipe.execute()
        pulse.touch()


if __name__ == '__main__':
    recover_processing()
    serve()
