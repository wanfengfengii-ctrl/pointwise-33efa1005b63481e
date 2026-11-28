from mixer.gates import finish_round, open_round
from mixer.hold import observe_output_change
from mixer.output import listen, project_output
from mixer.state import MixerState
from timeline.events import append_played_event, latest_sequence
from timeline.receipts import (
    FirstReceipt, read_decline, read_first_receipt, store_decline, store_first_receipt,
)
from wire import Problem, control_parameters, fields, identifier, transaction


def _change_round(state, identity):
    classroom, operation = identity['classroom'], identity['operation']
    if identity['kind'] == 'solo':
        return open_round(state, classroom, operation, identity['parameters']['allow']), True
    start_round = identity['parameters']['start_round']
    return start_round, finish_round(state, classroom, start_round, operation)


def _first_effect(connection, identity):
    state = MixerState(connection)
    classroom = identity['classroom']
    before = listen(state, classroom)
    start_round, changed = _change_round(state, identity)
    after = project_output(state, classroom)
    event = None
    if before != after:
        state.publish_output(classroom, after)
        event = append_played_event(
            connection, classroom, identity['kind'], before, after,
            operation=identity['operation'], start_round=start_round,
        )
        observe_output_change(connection, classroom, after)
    receipt = FirstReceipt(
        **identity, start_round=start_round, output=after, round_changed=changed,
        cutoff=latest_sequence(connection, classroom), event=event,
    )
    store_first_receipt(connection, receipt)
    return receipt.evidence()


def _apply(database, kind, body):
    fields(body, 'classroom', 'operation', 'parameters', 'admission')
    admission = body['admission']
    if type(admission) is not int or not 0 < admission < 2**63:
        raise Problem(400, 'invalid_admission')
    identity = {
        'classroom': identifier(body['classroom'], 'classroom'),
        'operation': identifier(body['operation'], 'operation'),
        'kind': kind,
        'parameters': control_parameters(kind, body['parameters']),
        'admission': admission,
    }
    with transaction(database, write=True) as connection:
        rejection = read_decline(connection, identity)
        if rejection is None:
            existing = read_first_receipt(connection, identity['classroom'], identity['operation'])
            if existing is not None:
                evidence = existing.evidence()
                if any(evidence[key] != value for key, value in identity.items()):
                    raise Problem(409, 'operation_conflict')
                return evidence
            connection.execute('SAVEPOINT first_effect')
            try:
                evidence = _first_effect(connection, identity)
            except Problem as error:
                connection.execute('ROLLBACK TO first_effect')
                rejection = store_decline(connection, identity, error)
            connection.execute('RELEASE first_effect')
            if rejection is None:
                return evidence
    raise rejection


def apply_solo(database, body):
    return _apply(database, 'solo', body)


def apply_release(database, body):
    return _apply(database, 'release', body)
