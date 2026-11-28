"""Mixer side of dual-seat continuous hold checks.

The mixer owns the field clock and the actual monitor mix, so it also owns the
hold-check measurement.  A hold check is admitted once (reposts with the same
parameters are idempotent; changed parameters conflict).  Three kinds of
observation are timed by the mixer:

* the first admission of the check,
* every actual monitor-output change,
* every verification call made for this check.

At each observation both seats are judged against their volume floors.  A
candidate segment starts on the first qualified observation; qualified changes
continue it and any seat crossing its floor breaks it.  When an output change
arrives, the segment ending just before the change is checked first, so a
segment that reaches the full duration exactly at that millisecond still
proves the first qualified window.  Reopening the mixer starts a new run:
unproven candidates are cut off, while an already proven window (and its run
reference) survives.
"""
import json

from mixer.hold_runtime import current_run, now_ms
from mixer.output import listen
from mixer.state import MixerState
from wire import Problem, fields, identifier, json_text


def initialize_hold_checks(connection):
    connection.execute('''
        CREATE TABLE IF NOT EXISTS hold_checks (
            classroom TEXT NOT NULL REFERENCES plans(classroom),
            check_name TEXT NOT NULL,
            minimums TEXT NOT NULL,
            duration_ms INTEGER NOT NULL CHECK (duration_ms > 0),
            run_id TEXT NOT NULL,
            admitted_at INTEGER NOT NULL,
            candidate_start INTEGER,
            proof_run TEXT,
            proof_start INTEGER,
            proof_end INTEGER,
            evidence TEXT,
            PRIMARY KEY (classroom, check_name)
        )
    ''')
    connection.execute('''
        CREATE TABLE IF NOT EXISTS hold_observations (
            observation_id INTEGER PRIMARY KEY AUTOINCREMENT,
            classroom TEXT NOT NULL,
            check_name TEXT NOT NULL,
            run_id TEXT NOT NULL,
            at_ms INTEGER NOT NULL,
            kind TEXT NOT NULL CHECK (kind IN ('admission', 'change', 'verify')),
            output TEXT NOT NULL
        )
    ''')


def _plan_parts(connection, classroom):
    row = connection.execute(
        'SELECT document FROM plans WHERE classroom = ?', (classroom,),
    ).fetchone()
    if row is None:
        raise Problem(404, 'classroom_not_found')
    return sorted(part for seat in json.loads(row['document'])['seats']
                  for part in (seat['part'],))


def validate_minimums(connection, classroom, value):
    if not isinstance(value, dict) or not value:
        raise Problem(400, 'invalid_minimums')
    parts = _plan_parts(connection, classroom)
    if set(value) != set(parts):
        raise Problem(400, 'invalid_minimums')
    minimums = {}
    for part in parts:
        floor = value[part]
        if type(floor) is not int or not 0 <= floor <= 100:
            raise Problem(400, 'invalid_minimums')
        minimums[part] = floor
    return minimums


def _qualified(minimums, output):
    return all(isinstance(output.get(part), int) and output[part] >= floor
               for part, floor in minimums.items())


def _row(connection, classroom, check_name):
    return connection.execute('''
        SELECT * FROM hold_checks WHERE classroom = ? AND check_name = ?
    ''', (classroom, check_name)).fetchone()


def _log_observation(connection, classroom, check_name, kind, output):
    connection.execute('''
        INSERT INTO hold_observations(
            classroom, check_name, run_id, at_ms, kind, output
        ) VALUES (?, ?, ?, ?, ?, ?)
    ''', (classroom, check_name, current_run(), now_ms(), kind, json_text(output)))
    return connection.execute('SELECT last_insert_rowid()').fetchone()[0]


def _prove(connection, row, start_ms, end_ms, observation_id):
    evidence = (
        f'hold-evidence:{row["classroom"]}:{row["check_name"]}:'
        f'observation-{observation_id}'
    )
    connection.execute('''
        UPDATE hold_checks
        SET proof_run = ?, proof_start = ?, proof_end = ?, evidence = ?
        WHERE classroom = ? AND check_name = ?
    ''', (row['run_id'], start_ms, end_ms, evidence,
          row['classroom'], row['check_name']))


def _start_candidate(connection, row, at_ms):
    connection.execute('''
        UPDATE hold_checks SET run_id = ?, candidate_start = ?
        WHERE classroom = ? AND check_name = ?
    ''', (current_run(), at_ms, row['classroom'], row['check_name']))


def _clear_candidate(connection, row):
    connection.execute('''
        UPDATE hold_checks SET candidate_start = NULL
        WHERE classroom = ? AND check_name = ?
    ''', (row['classroom'], row['check_name']))


def _prepare_run(connection, row):
    """Cut unproven candidates carried over from a previous mixer run."""
    if row['evidence'] is None and row['run_id'] != current_run() and row['candidate_start'] is not None:
        _clear_candidate(connection, row)
        return _row(connection, row['classroom'], row['check_name'])
    return row


def _evaluate_change(connection, row, output, at_ms):
    """Evaluate against an output change observed at ``at_ms``."""
    minimums = json.loads(row['minimums'])
    candidate_start = row['candidate_start']
    # The previous output held up to this millisecond.  A segment that reaches
    # the full duration exactly now still qualifies before the change applies.
    if candidate_start is not None and at_ms - candidate_start >= row['duration_ms']:
        observation_id = _log_observation(
            connection, row['classroom'], row['check_name'], 'change', output)
        _prove(connection, row, candidate_start,
               candidate_start + row['duration_ms'], observation_id)
        return
    if _qualified(minimums, output):
        if candidate_start is None:
            _start_candidate(connection, row, at_ms)
    elif candidate_start is not None:
        _clear_candidate(connection, row)
    _log_observation(connection, row['classroom'], row['check_name'], 'change', output)


def _evaluate_verify(connection, row, output, at_ms):
    """Evaluate a verification (query) observation at ``at_ms``."""
    minimums = json.loads(row['minimums'])
    candidate_start = row['candidate_start']
    if _qualified(minimums, output):
        if candidate_start is None:
            _start_candidate(connection, row, at_ms)
        elif at_ms - candidate_start >= row['duration_ms']:
            observation_id = _log_observation(
                connection, row['classroom'], row['check_name'], 'verify', output)
            _prove(connection, row, candidate_start,
                   candidate_start + row['duration_ms'], observation_id)
            return
    elif candidate_start is not None:
        _clear_candidate(connection, row)
    _log_observation(connection, row['classroom'], row['check_name'], 'verify', output)


def _current_output(connection, classroom):
    return listen(MixerState(connection), classroom)


def admit_hold_check(connection, body):
    fields(body, 'classroom', 'check', 'minimums', 'duration_ms')
    classroom = identifier(body['classroom'], 'classroom')
    check_name = identifier(body['check'], 'check')
    duration = body['duration_ms']
    if type(duration) is not int or duration <= 0:
        raise Problem(400, 'invalid_duration')
    minimums = validate_minimums(connection, classroom, body['minimums'])
    existing = _row(connection, classroom, check_name)
    if existing is not None:
        if (json.loads(existing['minimums']) != minimums
                or existing['duration_ms'] != duration):
            raise Problem(409, 'hold_conflict')
        return hold_status(connection, classroom, check_name)
    at_ms = now_ms()
    output = _current_output(connection, classroom)
    qualified = _qualified(minimums, output)
    connection.execute('''
        INSERT INTO hold_checks(
            classroom, check_name, minimums, duration_ms, run_id,
            admitted_at, candidate_start
        ) VALUES (?, ?, ?, ?, ?, ?, ?)
    ''', (classroom, check_name, json_text(minimums), duration, current_run(),
          at_ms, at_ms if qualified else None))
    row = _row(connection, classroom, check_name)
    _log_observation(connection, classroom, check_name, 'admission', output)
    return hold_status(connection, classroom, check_name)


def observe_output_change(connection, classroom, output):
    """Fan an actual monitor-output change out to every admitted check."""
    rows = connection.execute('''
        SELECT * FROM hold_checks WHERE classroom = ?
    ''', (classroom,)).fetchall()
    if not rows:
        return
    at_ms = now_ms()
    for row in rows:
        if row['evidence'] is not None:
            _log_observation(connection, classroom, row['check_name'], 'change', output)
            continue
        row = _prepare_run(connection, row)
        _evaluate_change(connection, row, output, at_ms)


def verify_hold_check(connection, body):
    fields(body, 'classroom', 'check')
    classroom = identifier(body['classroom'], 'classroom')
    check_name = identifier(body['check'], 'check')
    row = _row(connection, classroom, check_name)
    if row is None:
        raise Problem(404, 'hold_not_found')
    output = _current_output(connection, classroom)
    if row['evidence'] is None:
        row = _prepare_run(connection, row)
        _evaluate_verify(connection, row, output, now_ms())
    else:
        _log_observation(connection, classroom, check_name, 'verify', output)
    return hold_status(connection, classroom, check_name)


def hold_status(connection, classroom, check_name):
    row = _row(connection, classroom, check_name)
    if row is None:
        raise Problem(404, 'hold_not_found')
    minimums = json.loads(row['minimums'])
    if row['evidence'] is not None:
        status = 'qualified'
        window = {
            'run': row['proof_run'],
            'start_ms': row['proof_start'],
            'end_ms': row['proof_end'],
            'evidence': row['evidence'],
        }
    elif row['run_id'] != current_run():
        # Mixer reopened: unproven measurements were cut and no qualified
        # observation in the new run has restarted a segment yet.
        status = 'pending'
        window = None
    else:
        status = 'running'
        window = None
    return {
        'classroom': classroom,
        'check': check_name,
        'minimums': minimums,
        'duration_ms': row['duration_ms'],
        'status': status,
        'window': window,
    }
