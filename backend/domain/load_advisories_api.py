from fastapi import APIRouter, Depends

from core.auth import actor, allow
from core.audit import record
from core.db import transaction
from core.records import scan
from domain import load_advisories_service as service
from domain.load_advisories_model import load_advisories
from domain.load_advisories_schemas import ConfirmLoad, FitDetail, FitLoad, RetryFit

router = APIRouter()

@router.get('/load_advisories')
def list_load_advisories(user=Depends(actor)):
    with transaction() as conn:
        return scan(conn, load_advisories)


@router.get('/load_advisories/fit-detail')
@router.get('/load_advisories/fit_detail')
def get_fit_detail(token: str | None = None, code: str | None = None,
                   fit_id: str | None = None, id: str | None = None,
                   order: str | None = None, fit: str | None = None,
                   advisory: str | None = None, advisory_code: str | None = None, user=Depends(actor)):
    token = token or fit_id or id or order or fit
    code = code or advisory or advisory_code
    with transaction() as conn:
        return service.fit_detail(conn, user, token=token, code=code)


@router.post('/load_advisories/fit-detail')
@router.post('/load_advisories/fit_detail')
@router.post('/load_advisories/detail')
@router.post('/load_advisories/orders/detail')
@router.post('/load_advisories/{code}/detail')
def post_fit_detail(data: FitDetail | None = None, code: str | None = None, user=Depends(actor)):
    with transaction() as conn:
        if data is None:
            data = FitDetail(code=code)
        elif code and not data.code:
            data = data.model_copy(update={'code': code})
        return service.fit_detail(conn, user, data=data)


@router.get('/load_advisories/detail')
def get_detail_alias(token: str | None = None, code: str | None = None,
                     fit_id: str | None = None, id: str | None = None,
                     order: str | None = None, fit: str | None = None,
                     advisory: str | None = None, advisory_code: str | None = None, user=Depends(actor)):
    token = token or fit_id or id or order or fit
    code = code or advisory or advisory_code
    with transaction() as conn:
        return service.fit_detail(conn, user, token=token, code=code)


@router.get('/load_advisories/orders')
@router.get('/load_advisories/fit-orders')
def list_fit_orders(user=Depends(actor)):
    from sqlalchemy import select

    from domain.load_advisories_model import fit_orders
    with transaction() as conn:
        rows = [dict(row) for row in conn.execute(
            select(fit_orders).order_by(fit_orders.c.created_at.desc())).mappings()]
        if user['role'] == 'reviewer':
            return rows
        return [row for row in rows if row.get('owner') == user['sub']]


@router.get('/load_advisories/detail/{token}')
@router.get('/load_advisories/details/{token}')
@router.get('/load_advisories/snapshot/{token}')
@router.get('/load_advisories/orders/{token}')
@router.get('/load_advisories/fit-orders/{token}')
@router.get('/load_advisories/fit-detail/{token}')
@router.get('/load_advisories/fit/{token}')
@router.get('/load_advisories/fit-load/{token}')
@router.get('/load_advisories/trials/{token}')
@router.get('/fit_orders/{token}')
def order_detail_by_token(token: str, user=Depends(actor)):
    with transaction() as conn:
        return service.fit_detail(conn, user, token=token)


@router.get('/load_advisories/{code}/detail')
@router.get('/load_advisories/{code}/readings')
@router.get('/load_advisories/{code}/snapshot')
def advisory_detail(code: str, user=Depends(actor)):
    with transaction() as conn:
        return service.fit_detail(conn, user, code=code)


@router.get('/load_advisories/{code}')
def get_load_advisory(code: str, user=Depends(actor)):
    with transaction() as conn:
        return service.fit_detail(conn, user, code=code)


@router.post('/load_advisories/fit-load')
def fit_load(data: FitLoad, user=Depends(actor)):
    allow(user, ('operator', 'reviewer'))
    with transaction() as conn:
        output = service.fit_load(conn, user, data)
        record(conn, user, 'load_advisories.fit_load')
        return output


@router.post('/load_advisories/retry-fit')
@router.post('/load_advisories/retry_fit')
@router.post('/load_advisories/retry')
@router.post('/load_advisories/retry-load')
@router.post('/load_advisories/fit-retry')
@router.post('/load_advisories/retry-compute')
@router.post('/load_advisories/{token}/retry')
@router.post('/load_advisories/retry/{token}')
@router.post('/load_advisories/retry-fit/{token}')
@router.post('/load_advisories/fit-load/{token}/retry')
def retry_fit(data: RetryFit | None = None, token: str | None = None, user=Depends(actor)):
    allow(user, ('operator', 'reviewer'))
    if data is None:
        data = RetryFit(token=token)
    elif token and not data.token:
        data = data.model_copy(update={'token': token})
    with transaction() as conn:
        output = service.retry_fit(conn, user, data)
        record(conn, user, 'load_advisories.retry_fit')
        return output


@router.post('/compute/retry')
def retry_compute(data: RetryFit, user=Depends(actor)):
    allow(user, ('operator', 'reviewer'))
    with transaction() as conn:
        output = service.retry_fit(conn, user, data)
        record(conn, user, 'load_advisories.retry_fit')
        return output


@router.get('/compute/{token}/detail')
def compute_detail(token: str, user=Depends(actor)):
    with transaction() as conn:
        return service.fit_detail(conn, user, token=token)


@router.post('/compute/{token}/retry')
def retry_compute_token(token: str, user=Depends(actor)):
    allow(user, ('operator', 'reviewer'))
    data = RetryFit(token=token)
    with transaction() as conn:
        output = service.retry_fit(conn, user, data)
        record(conn, user, 'load_advisories.retry_fit')
        return output


@router.post('/load_advisories/confirm-load')
def confirm_load(data: ConfirmLoad, user=Depends(actor)):
    allow(user, ('reviewer',))
    with transaction() as conn:
        output = service.confirm_load(conn, user, data)
        record(conn, user, 'load_advisories.confirm_load')
        return output
