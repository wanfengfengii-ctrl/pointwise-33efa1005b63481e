"""Desk side of dual-seat continuous hold checks.

The desk registers hold checks by (classroom, check) and keeps the signed
certificates.  Measurement lives on the mixer (``/hold-observe``); the desk
forwards openings and verifications, remembers the last mixer view so queries
survive a mixer outage, and only signs a certificate against evidence whose
classroom, check number and conditions all match its own registration.
"""
import json

from desk.mixer_link import MixerUnavailable
from wire import Problem, fields, identifier, json_text, transaction


class HoldStore:
    def __init__(self, database):
        self.database = database

    @staticmethod
    def initialize(connection):
        connection.execute('''
            CREATE TABLE IF NOT EXISTS hold_requests (
                classroom TEXT NOT NULL, check_name TEXT NOT NULL,
                minimums TEXT NOT NULL, duration_ms INTEGER NOT NULL,
                admitted INTEGER NOT NULL DEFAULT 0,
                last_view TEXT,
                PRIMARY KEY (classroom, check_name)
            )
        ''')
        connection.execute('''
            CREATE TABLE IF NOT EXISTS hold_certificates (
                classroom TEXT NOT NULL, check_name TEXT NOT NULL,
                document TEXT NOT NULL,
                PRIMARY KEY (classroom, check_name)
            )
        ''')

    def find(self, connection, classroom, check_name):
        return connection.execute('''
            SELECT * FROM hold_requests WHERE classroom = ? AND check_name = ?
        ''', (classroom, check_name)).fetchone()

    def insert(self, connection, classroom, check_name, minimums, duration_ms):
        connection.execute('''
            INSERT INTO hold_requests(
                classroom, check_name, minimums, duration_ms, admitted
            ) VALUES (?, ?, ?, ?, 0)
        ''', (classroom, check_name, json_text(minimums), duration_ms))

    def delete(self, connection, classroom, check_name):
        connection.execute('''
            DELETE FROM hold_requests WHERE classroom = ? AND check_name = ?
        ''', (classroom, check_name))

    def mark_admitted(self, connection, classroom, check_name, view):
        connection.execute('''
            UPDATE hold_requests SET admitted = 1, last_view = ?
            WHERE classroom = ? AND check_name = ?
        ''', (json_text(_stripped_view(view)), classroom, check_name))

    def save_view(self, connection, classroom, check_name, view):
        connection.execute('''
            UPDATE hold_requests SET last_view = ?
            WHERE classroom = ? AND check_name = ?
        ''', (json_text(_stripped_view(view)), classroom, check_name))

    def certificate(self, connection, classroom, check_name):
        row = connection.execute('''
            SELECT document FROM hold_certificates
            WHERE classroom = ? AND check_name = ?
        ''', (classroom, check_name)).fetchone()
        return None if row is None else json.loads(row['document'])

    def save_certificate(self, connection, document):
        connection.execute('''
            INSERT INTO hold_certificates(classroom, check_name, document)
            VALUES (?, ?, ?)
        ''', (document['classroom'], document['check'], json_text(document)))


def _stripped_view(view):
    return {key: value for key, value in view.items() if key != 'certificate'}


def _validate_minimums(value):
    if not isinstance(value, dict) or not value:
        raise Problem(400, 'invalid_minimums')
    minimums = {}
    for part, floor in value.items():
        identifier(part, 'part')
        if type(floor) is not int or not 0 <= floor <= 100:
            raise Problem(400, 'invalid_minimums')
        minimums[part] = floor
    return minimums


def _pending_view(row, certificate):
    return {
        'classroom': row['classroom'],
        'check': row['check_name'],
        'minimums': json.loads(row['minimums']),
        'duration_ms': row['duration_ms'],
        'status': 'pending',
        'window': None,
        'certificate': certificate,
    }


def _stored_view(row, certificate):
    if row['last_view'] is None:
        return _pending_view(row, certificate)
    view = json.loads(row['last_view'])
    view['certificate'] = certificate
    return view


def _with_certificate(store, connection, view):
    view = dict(view)
    view['certificate'] = store.certificate(
        connection, view['classroom'], view['check'])
    return view


def open_hold_check(store, link, body):
    fields(body, 'classroom', 'check', 'minimums', 'duration_ms')
    classroom = identifier(body['classroom'], 'classroom')
    check_name = identifier(body['check'], 'check')
    duration = body['duration_ms']
    if type(duration) is not int or duration <= 0:
        raise Problem(400, 'invalid_duration')
    minimums = _validate_minimums(body['minimums'])
    with transaction(store.database, write=True) as connection:
        row = store.find(connection, classroom, check_name)
        if row is not None:
            if (json.loads(row['minimums']) != minimums
                    or row['duration_ms'] != duration):
                raise Problem(409, 'hold_conflict')
            already_registered = True
        else:
            store.insert(connection, classroom, check_name, minimums, duration)
            row = store.find(connection, classroom, check_name)
            already_registered = False
    payload = {
        'classroom': classroom, 'check': check_name,
        'minimums': minimums, 'duration_ms': duration,
    }
    try:
        view = link.open_hold_check(payload)
    except MixerUnavailable:
        with transaction(store.database) as connection:
            return _stored_view(store.find(connection, classroom, check_name),
                                store.certificate(connection, classroom, check_name))
    except Problem:
        if not already_registered:
            with transaction(store.database, write=True) as connection:
                store.delete(connection, classroom, check_name)
        raise
    with transaction(store.database, write=True) as connection:
        store.mark_admitted(connection, classroom, check_name, view)
        return _with_certificate(store, connection, view)


def get_hold_check(store, link, classroom, check_name):
    with transaction(store.database) as connection:
        row = store.find(connection, classroom, check_name)
        if row is None:
            raise Problem(404, 'hold_not_found')
        certificate = store.certificate(connection, classroom, check_name)
        if not row['admitted']:
            return _pending_view(row, certificate)
    try:
        view = link.verify_hold_check(classroom, check_name)
    except MixerUnavailable:
        with transaction(store.database) as connection:
            return _stored_view(store.find(connection, classroom, check_name),
                                store.certificate(connection, classroom, check_name))
    with transaction(store.database, write=True) as connection:
        store.save_view(connection, classroom, check_name, view)
        return _with_certificate(store, connection, view)


def issue_certificate(store, link, classroom, check_name):
    with transaction(store.database) as connection:
        row = store.find(connection, classroom, check_name)
        if row is None:
            raise Problem(404, 'hold_not_found')
        existing = store.certificate(connection, classroom, check_name)
        if existing is not None:
            return existing
        if not row['admitted']:
            raise Problem(503, 'hold_pending')
        registered = {
            'minimums': json.loads(row['minimums']),
            'duration_ms': row['duration_ms'],
        }
    try:
        view = link.verify_hold_check(classroom, check_name)
    except MixerUnavailable as error:
        raise Problem(503, 'hold_pending') from error
    if (view.get('minimums') != registered['minimums']
            or view.get('duration_ms') != registered['duration_ms']
            or view.get('classroom') != classroom
            or view.get('check') != check_name):
        raise Problem(409, 'hold_conflict')
    with transaction(store.database, write=True) as connection:
        store.save_view(connection, classroom, check_name, view)
        if view['status'] == 'pending':
            raise Problem(503, 'hold_pending')
        if view['status'] != 'qualified' or not isinstance(view.get('window'), dict):
            raise Problem(409, 'hold_not_qualified')
        document = {
            'classroom': classroom,
            'check': check_name,
            'minimums': registered['minimums'],
            'duration_ms': registered['duration_ms'],
            'window': view['window'],
        }
        store.save_certificate(connection, document)
        return document
