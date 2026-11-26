import numpy as np
from sklearn.linear_model import TheilSenRegressor

SEED = 1086

TRAINING = 'training'
VALIDATION = 'validation'
GROUP_ALIASES = {
    TRAINING: TRAINING,
    'train': TRAINING,
    'training_set': TRAINING,
    'train_set': TRAINING,
    '训练': TRAINING,
    '训练组': TRAINING,
    '训练集': TRAINING,
    VALIDATION: VALIDATION,
    'validate': VALIDATION,
    'val': VALIDATION,
    'test': VALIDATION,
    'heldout': VALIDATION,
    'held_out': VALIDATION,
    'holdout': VALIDATION,
    '验证': VALIDATION,
    '验证组': VALIDATION,
    '验证集': VALIDATION,
}
GROUP_LABELS = {TRAINING: '训练组', VALIDATION: '验证组'}


def as_arrays(records):
    return (np.array([[row['load_kg']] for row in records]), np.array([row['rms'] for row in records]))


def ordered_records(records):
    return sorted(records, key=lambda row: (row['load_kg'], row['code']))


def group_of(row):
    """Return the canonical split for a snapshot row, if one was frozen."""
    for key in ('group', 'split', 'group_code', 'group_key', 'subset'):
        value = row.get(key)
        if isinstance(value, str) and value in GROUP_ALIASES:
            return GROUP_ALIASES[value]
    if row.get('validation') is True or row.get('held_out') is True or row.get('holdout') is True:
        return VALIDATION
    if row.get('training') is True or row.get('train') is True:
        return TRAINING
    return None


def assignments_for(records):
    """Freeze the deterministic every-fourth-row split used by calculate()."""
    assignments = {}
    for index, row in enumerate(ordered_records(records)):
        group = VALIDATION if index % 4 == 0 else TRAINING
        assignments[row['code']] = group
    return assignments


def annotate_groups(records, assignments=None):
    assignments = assignments or {}
    frozen = assignments_for(records) if records else {}
    annotated = []
    for row in ordered_records(records):
        item = dict(row)
        group = assignments.get(row['code']) or group_of(item) or frozen.get(row['code'], TRAINING)
        item['group'] = group
        item['split'] = group
        item['group_code'] = group
        item['group_key'] = 'train' if group == TRAINING else 'validation'
        item['group_name'] = GROUP_LABELS[group]
        item['group_label'] = GROUP_LABELS[group]
        item['label'] = GROUP_LABELS[group]
        item['training'] = group == TRAINING
        item['validation'] = group == VALIDATION
        item['held_out'] = group == VALIDATION
        annotated.append(item)
    return annotated


def split_records(data):
    records = data['records']
    ordered = ordered_records(records)
    assignments = data.get('assignments') or {}
    if assignments:
        if all(assignments.get(row['code']) in GROUP_ALIASES for row in records):
            train = [row for row in ordered
                     if GROUP_ALIASES[assignments[row['code']]] == TRAINING]
            holdout = [row for row in ordered
                       if GROUP_ALIASES[assignments[row['code']]] == VALIDATION]
            if train and holdout:
                return train, holdout
    frozen_groups = [group_of(row) for row in records]
    if all(frozen_groups):
        group_by_code = {row['code']: group for row, group in zip(records, frozen_groups)}
        train = [row for row in ordered if group_by_code[row['code']] == TRAINING]
        holdout = [row for row in ordered if group_by_code[row['code']] == VALIDATION]
        if train and holdout:
            return train, holdout
    train = [row for i, row in enumerate(ordered) if i % 4 != 0]
    holdout = [row for i, row in enumerate(ordered) if i % 4 == 0]
    return train, holdout


def calculate(data):
    train, holdout = split_records(data)
    X, y = as_arrays(train)
    if len(set(X.ravel())) < 4:
        raise ValueError('验证至少需要四个不同训练重量')
    model = TheilSenRegressor(random_state=SEED, max_subpopulation=1000, max_iter=500, tol=1e-5)
    model.fit(X, y)
    slope = float(model.coef_[0])
    intercept = float(model.intercept_)
    low, high = float(X.min()), float(X.max())
    max_observed = min(high, data['workshop_kg'])
    target = (data['rms_goal'] - intercept) / slope if slope > 1e-6 else 0
    ceiling = min(max_observed, target) if max_observed >= low and target >= low else 0.
    hold_X, hold_y = as_arrays(holdout)
    residual = y - model.predict(X)
    baseline = float(np.median(residual))
    mad = float(np.median(np.abs(residual - baseline)))
    threshold = max(mad * 1.4826 * 3.5, .03)
    return {
        'ceiling_kg': float(np.floor(ceiling * 10) / 10), 'slope': round(slope, 7),
        'intercept': round(intercept, 6),
        'validation_mae': round(float(np.mean(np.abs(hold_y - model.predict(hold_X)))), 6),
        'exclusion_count': int(np.count_nonzero(np.abs(residual - baseline) > threshold)),
        'evidence_span': f'{low:.1f}–{high:.1f}',
        'training': len(train), 'held_out': len(holdout),
    }
