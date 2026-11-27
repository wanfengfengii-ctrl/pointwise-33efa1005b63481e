from copy import deepcopy
from dataclasses import asdict, dataclass

from wire import Problem


@dataclass(frozen=True)
class ClosingSummary:
    classroom: str
    record: str
    cutoff: int
    events: list

    def document(self):
        return asdict(self)


def build_summary(classroom, record, history):
    if history.get('classroom') != classroom:
        raise Problem(503, 'invalid_played_history')
    events, cutoff = history.get('events'), history.get('cutoff')
    if not isinstance(events, list) or type(cutoff) is not int or cutoff != len(events):
        raise Problem(503, 'invalid_played_history')
    previous = None
    for sequence, event in enumerate(events, start=1):
        if (
            not isinstance(event, dict) or event.get('classroom') != classroom
            or type(event.get('sequence')) is not int or event['sequence'] != sequence
            or not isinstance(event.get('before'), dict) or not isinstance(event.get('after'), dict)
            or event['before'] == event['after']
            or (previous is not None and event['before'] != previous)
        ):
            raise Problem(503, 'invalid_played_history')
        previous = event['after']
    return ClosingSummary(classroom, record, cutoff, deepcopy(events))
