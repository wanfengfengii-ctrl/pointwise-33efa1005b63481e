import json

from wire import Problem, json_text


class MixerState:
    def __init__(self, connection):
        self.connection = connection

    @staticmethod
    def initialize(connection):
        connection.execute('''
            CREATE TABLE IF NOT EXISTS levels (
                classroom TEXT NOT NULL REFERENCES plans(classroom),
                part TEXT NOT NULL,
                value INTEGER NOT NULL CHECK (value BETWEEN 0 AND 100),
                PRIMARY KEY (classroom, part)
            )
        ''')
        connection.execute('''
            CREATE TABLE IF NOT EXISTS mix_outputs (
                classroom TEXT PRIMARY KEY REFERENCES plans(classroom),
                output TEXT NOT NULL
            )
        ''')
        connection.execute('''
            CREATE TABLE IF NOT EXISTS solo_rounds (
                classroom TEXT NOT NULL REFERENCES plans(classroom),
                start_round TEXT NOT NULL,
                allowed TEXT NOT NULL,
                ended_by TEXT,
                PRIMARY KEY (classroom, start_round)
            )
        ''')

    def create_levels(self, classroom, parts):
        self.connection.executemany(
            'INSERT INTO levels(classroom, part, value) VALUES (?, ?, 0)',
            [(classroom, part) for part in parts],
        )
        self.connection.execute(
            'INSERT INTO mix_outputs(classroom, output) VALUES (?, ?)',
            (classroom, json_text(dict.fromkeys(parts, 0))),
        )

    def read_levels(self, classroom):
        rows = self.connection.execute(
            'SELECT part, value FROM levels WHERE classroom = ? ORDER BY part', (classroom,),
        )
        levels = {row['part']: row['value'] for row in rows}
        if not levels:
            raise Problem(404, 'classroom_not_found')
        return levels

    def set_level(self, classroom, part, value):
        updated = self.connection.execute(
            'UPDATE levels SET value = ? WHERE classroom = ? AND part = ?',
            (value, classroom, part),
        )
        if updated.rowcount != 1:
            raise Problem(404, 'part_not_found')

    def read_output(self, classroom):
        row = self.connection.execute(
            'SELECT output FROM mix_outputs WHERE classroom = ?', (classroom,),
        ).fetchone()
        if row is None:
            raise Problem(404, 'classroom_not_found')
        return json.loads(row['output'])

    def publish_output(self, classroom, output):
        self.connection.execute(
            'UPDATE mix_outputs SET output = ? WHERE classroom = ?',
            (json_text(output), classroom),
        )

    def add_round(self, classroom, start_round, allowed):
        self.connection.execute('''
            INSERT INTO solo_rounds(classroom, start_round, allowed) VALUES (?, ?, ?)
        ''', (classroom, start_round, json_text(allowed)))

    def find_round(self, classroom, start_round):
        return self.connection.execute('''
            SELECT allowed, ended_by FROM solo_rounds
            WHERE classroom = ? AND start_round = ?
        ''', (classroom, start_round)).fetchone()

    def active_rounds(self, classroom):
        rows = self.connection.execute('''
            SELECT allowed FROM solo_rounds WHERE classroom = ? AND ended_by IS NULL
        ''', (classroom,))
        return [json.loads(row['allowed']) for row in rows]

    def end_round(self, classroom, start_round, operation):
        updated = self.connection.execute('''
            UPDATE solo_rounds SET ended_by = ?
            WHERE classroom = ? AND start_round = ? AND ended_by IS NULL
        ''', (operation, classroom, start_round))
        return updated.rowcount == 1
