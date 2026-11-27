from lesson.channels import LANES, SeatRoute
from mixer.gates import permitted_parts


def project_output(state, classroom):
    levels = state.read_levels(classroom)
    allowed = permitted_parts(levels, state.active_rounds(classroom))
    return {part: level if part in allowed else 0 for part, level in levels.items()}


def listen(state, classroom):
    return state.read_output(classroom)


def trial_play(route: SeatRoute):
    return {lane: 30 if lane == route.lane else 0 for lane in LANES}
