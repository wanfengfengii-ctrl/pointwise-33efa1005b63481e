from dataclasses import dataclass

from timeline.events import PlayedEvent
from wire import Problem


@dataclass(frozen=True)
class PlayedSegment:
    classroom: str
    cutoff: int
    events: tuple[PlayedEvent, ...]


def read_played_prefix(connection, classroom):
    if connection.execute('SELECT 1 FROM plans WHERE classroom = ?', (classroom,)).fetchone() is None:
        raise Problem(404, 'classroom_not_found')
    rows = connection.execute('''
        SELECT * FROM played_events WHERE classroom = ? ORDER BY sequence
    ''', (classroom,))
    events = tuple(PlayedEvent.from_row(row) for row in rows)
    cutoff = events[-1].sequence if events else 0
    return PlayedSegment(classroom, cutoff, events)
