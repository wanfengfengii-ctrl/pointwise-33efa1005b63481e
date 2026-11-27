import json
from dataclasses import asdict, dataclass

from wire import Problem, json_text


@dataclass(frozen=True)
class FirstReceipt:
    classroom: str
    operation: str
    kind: str
    parameters: dict
    admission: int
    start_round: str
    output: dict
    round_changed: bool
    cutoff: int
    event: int | None

    def evidence(self):
        return asdict(self)


def initialize_receipts(connection):
    connection.execute('''
        CREATE TABLE IF NOT EXISTS first_receipts (
            classroom TEXT NOT NULL REFERENCES plans(classroom),
            operation TEXT NOT NULL, document TEXT NOT NULL,
            PRIMARY KEY (classroom, operation)
        )
    ''')
    connection.execute('''
        CREATE TABLE IF NOT EXISTS declined_admissions (
            classroom TEXT NOT NULL, operation TEXT NOT NULL, admission INTEGER NOT NULL,
            identity TEXT NOT NULL, status INTEGER NOT NULL, error TEXT NOT NULL,
            PRIMARY KEY (classroom, operation, admission)
        )
    ''')


def store_first_receipt(connection, receipt):
    connection.execute('''
        INSERT INTO first_receipts(classroom, operation, document) VALUES (?, ?, ?)
    ''', (receipt.classroom, receipt.operation, json_text(receipt.evidence())))


def read_first_receipt(connection, classroom, operation):
    row = connection.execute('''
        SELECT document FROM first_receipts WHERE classroom = ? AND operation = ?
    ''', (classroom, operation)).fetchone()
    return None if row is None else FirstReceipt(**json.loads(row['document']))


def store_decline(connection, identity, error):
    connection.execute('''
        INSERT INTO declined_admissions(classroom, operation, admission, identity, status, error)
        VALUES (?, ?, ?, ?, ?, ?)
    ''', (
        identity['classroom'], identity['operation'], identity['admission'],
        json_text(identity), error.status, error.code,
    ))
    return Problem(error.status, error.code, identity)


def read_decline(connection, identity):
    row = connection.execute('''
        SELECT identity, status, error FROM declined_admissions
        WHERE classroom = ? AND operation = ? AND admission = ?
    ''', (identity['classroom'], identity['operation'], identity['admission'])).fetchone()
    if row is None:
        return None
    if json.loads(row['identity']) != identity:
        raise Problem(409, 'operation_conflict')
    return Problem(row['status'], row['error'], identity)
