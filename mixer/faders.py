from mixer.hold import observe_output_change
from mixer.output import listen, project_output
from mixer.state import MixerState
from timeline.events import append_played_event
from wire import Problem, identifier


def initialize_faders(connection, classroom, parts):
    MixerState(connection).create_levels(classroom, parts)


def set_fader(connection, classroom, part, value):
    part = identifier(part, 'part')
    if type(value) is not int or not 0 <= value <= 100:
        raise Problem(400, 'invalid_value')
    state = MixerState(connection)
    before = listen(state, classroom)
    state.set_level(classroom, part, value)
    after = project_output(state, classroom)
    if after != before:
        state.publish_output(classroom, after)
        append_played_event(connection, classroom, 'fader', before, after, part=part)
        observe_output_change(connection, classroom, after)
    return {'classroom': classroom, 'part': part, 'value': value, 'output': after}
