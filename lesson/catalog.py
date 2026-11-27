import json

from wire import json_text


class LessonCatalog:
    def __init__(self, connection):
        self.connection = connection

    @staticmethod
    def initialize(connection):
        connection.execute('''
            CREATE TABLE IF NOT EXISTS plans (
                classroom TEXT PRIMARY KEY, document TEXT NOT NULL
            )
        ''')
        connection.execute('''
            CREATE TABLE IF NOT EXISTS soundchecks (
                classroom TEXT NOT NULL REFERENCES plans(classroom),
                seat TEXT NOT NULL, result TEXT NOT NULL,
                PRIMARY KEY (classroom, seat)
            )
        ''')

    def find_plan(self, classroom):
        row = self.connection.execute(
            'SELECT document FROM plans WHERE classroom = ?', (classroom,),
        ).fetchone()
        return None if row is None else json.loads(row['document'])

    def save_plan(self, plan):
        self.connection.execute(
            'INSERT INTO plans(classroom, document) VALUES (?, ?)',
            (plan['classroom'], json_text(plan)),
        )

    def save_check(self, classroom, seat, result):
        self.connection.execute('''
            INSERT INTO soundchecks(classroom, seat, result) VALUES (?, ?, ?)
            ON CONFLICT(classroom, seat) DO UPDATE SET result = excluded.result
        ''', (classroom, seat, json_text(result)))

    def read_check(self, classroom, seat):
        row = self.connection.execute(
            'SELECT result FROM soundchecks WHERE classroom = ? AND seat = ?',
            (classroom, seat),
        ).fetchone()
        return None if row is None else json.loads(row['result'])
