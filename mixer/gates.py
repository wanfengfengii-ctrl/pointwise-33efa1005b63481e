from wire import Problem


def permitted_parts(parts, active_rounds):
    permitted = set(parts)
    for allowed in active_rounds:
        permitted.intersection_update(allowed)
    return permitted


def open_round(state, classroom, operation, allowed):
    if not set(allowed).issubset(state.read_levels(classroom)):
        raise Problem(404, 'part_not_found')
    start_round = f'{len(classroom)}:{classroom}:{operation}'
    state.add_round(classroom, start_round, allowed)
    return start_round


def finish_round(state, classroom, start_round, operation):
    if state.find_round(classroom, start_round) is None:
        raise Problem(404, 'round_not_found')
    return state.end_round(classroom, start_round, operation)
