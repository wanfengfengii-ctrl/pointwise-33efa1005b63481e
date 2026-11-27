import json
from dataclasses import dataclass

from wire import json_text


@dataclass(frozen=True)
class PlayedEvent:
    classroom: str
    sequence: int
    source: str
    part: str | None
    operation: str | None
    start_round: str | None
    before: dict
    after: dict

    @classmethod
    def from_row(cls, row):
        return cls(
            row['classroom'], row['sequence'], row['source'], row['part'],
            row['operation'], row['start_round'],
            json.loads(row['before_output']), json.loads(row['after_output']),
        )


def initialize_events(connection):
    connection.execute('''
        CREATE TABLE IF NOT EXISTS played_events (
            classroom TEXT NOT NULL REFERENCES plans(classroom),
            sequence INTEGER NOT NULL CHECK (sequence > 0),
            source TEXT NOT NULL CHECK (source IN ('fader', 'solo', 'release')),
            part TEXT, operation TEXT, start_round TEXT,
            before_output TEXT NOT NULL, after_output TEXT NOT NULL,
            PRIMARY KEY (classroom, sequence)
        )
    ''')


def latest_sequence(connection, classroom):
    return connection.execute('''
        SELECT COALESCE(MAX(sequence), 0) AS cutoff FROM played_events WHERE classroom = ?
    ''', (classroom,)).fetchone()['cutoff']


def append_played_event(connection, classroom, source, before, after, *,
                        part=None, operation=None, start_round=None):
    if before == after:
        return None
    sequence = latest_sequence(connection, classroom) + 1
    connection.execute('''
        INSERT INTO played_events(
            classroom, sequence, source, part, operation, start_round, before_output, after_output
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
    ''', (classroom, sequence, source, part, operation, start_round, json_text(before), json_text(after)))
    return sequence
