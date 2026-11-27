import json

from closing.summary import ClosingSummary
from wire import Problem, json_text, transaction


class ClosingRecords:
    def __init__(self, connection):
        self.connection = connection

    @staticmethod
    def initialize(connection):
        connection.execute('''
            CREATE TABLE IF NOT EXISTS closing_records (
                classroom TEXT NOT NULL, record TEXT NOT NULL, document TEXT NOT NULL,
                PRIMARY KEY (classroom, record)
            )
        ''')

    def find(self, classroom, record):
        row = self.connection.execute('''
            SELECT document FROM closing_records WHERE classroom = ? AND record = ?
        ''', (classroom, record)).fetchone()
        return None if row is None else ClosingSummary(**json.loads(row['document']))

    def save(self, summary):
        self.connection.execute('''
            INSERT INTO closing_records(classroom, record, document) VALUES (?, ?, ?)
        ''', (summary.classroom, summary.record, json_text(summary.document())))


def read_record(database, classroom, record):
    with transaction(database) as connection:
        summary = ClosingRecords(connection).find(classroom, record)
        if summary is None:
            raise Problem(404, 'record_not_found')
        return summary.document()
