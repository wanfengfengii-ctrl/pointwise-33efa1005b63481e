import json
from dataclasses import dataclass

from wire import Problem, json_text, transaction


@dataclass(frozen=True)
class DeskRequest:
    classroom: str
    operation: str
    kind: str
    parameters: dict
    admission: int
    receipt: dict | None

    @classmethod
    def from_row(cls, row):
        if row is None:
            return None
        return cls(
            row['classroom'], row['operation'], row['kind'], json.loads(row['parameters']),
            row['admission'], None if row['receipt'] is None else json.loads(row['receipt']),
        )

    def identity(self):
        return {
            'classroom': self.classroom,
            'operation': self.operation,
            'kind': self.kind,
            'parameters': self.parameters,
            'admission': self.admission,
        }


class DeskRequestStore:
    def __init__(self, database):
        self.database = database

    @staticmethod
    def initialize(connection):
        connection.execute('''
            CREATE TABLE IF NOT EXISTS desk_requests (
                admission INTEGER PRIMARY KEY AUTOINCREMENT,
                classroom TEXT NOT NULL, operation TEXT NOT NULL,
                kind TEXT NOT NULL, parameters TEXT NOT NULL, receipt TEXT,
                UNIQUE (classroom, operation)
            )
        ''')
        connection.execute('''
            CREATE INDEX IF NOT EXISTS pending_by_classroom
            ON desk_requests(classroom) WHERE receipt IS NULL
        ''')

    @staticmethod
    def _find(connection, classroom, operation):
        row = connection.execute('''
            SELECT * FROM desk_requests WHERE classroom = ? AND operation = ?
        ''', (classroom, operation)).fetchone()
        return DeskRequest.from_row(row)

    def admit(self, classroom, operation, kind, parameters):
        with transaction(self.database, write=True) as connection:
            request = self._find(connection, classroom, operation)
            if request is not None:
                if request.kind != kind or request.parameters != parameters:
                    raise Problem(409, 'operation_conflict')
                return request
            inserted = connection.execute('''
                INSERT INTO desk_requests(classroom, operation, kind, parameters) VALUES (?, ?, ?, ?)
            ''', (classroom, operation, kind, json_text(parameters)))
            return DeskRequest(classroom, operation, kind, parameters, inserted.lastrowid, None)

    def get(self, classroom, operation):
        with transaction(self.database) as connection:
            return self._find(connection, classroom, operation)

    def confirm(self, request, receipt):
        with transaction(self.database, write=True) as connection:
            connection.execute('''
                UPDATE desk_requests SET receipt = ? WHERE admission = ? AND receipt IS NULL
            ''', (json_text(receipt), request.admission))
            current = self._find(connection, request.classroom, request.operation)
            if current is None or current.admission != request.admission:
                return None
            return current

    def discard_unaccepted(self, request):
        with transaction(self.database, write=True) as connection:
            connection.execute('''
                DELETE FROM desk_requests WHERE admission = ? AND receipt IS NULL
            ''', (request.admission,))

    def has_pending(self, connection, classroom):
        return connection.execute('''
            SELECT 1 FROM desk_requests WHERE classroom = ? AND receipt IS NULL LIMIT 1
        ''', (classroom,)).fetchone() is not None
