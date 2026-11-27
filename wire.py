import json
import sqlite3
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler
from urllib.error import HTTPError
from urllib.parse import parse_qsl, urlencode, urlsplit
from urllib.request import ProxyHandler, Request, build_opener


class Problem(Exception):
    def __init__(self, status, code, proof=None):
        super().__init__(code)
        self.status = status
        self.code = code
        self.proof = proof


def identifier(value, name, limit=80):
    if (
        not isinstance(value, str)
        or not 1 <= len(value) <= limit
        or value != value.strip()
        or any(ord(char) < 32 or 127 <= ord(char) <= 159 or 0xD800 <= ord(char) <= 0xDFFF for char in value)
    ):
        raise Problem(400, f'invalid_{name}')
    return value


def fields(value, *names):
    if not isinstance(value, dict) or set(value) != set(names):
        raise Problem(400, 'invalid_fields')


def control_parameters(kind, value):
    if kind == 'release':
        fields(value, 'start_round')
        return {'start_round': identifier(value['start_round'], 'start_round', 256)}
    fields(value, 'allow')
    allow = value['allow']
    if not isinstance(allow, list) or not allow:
        raise Problem(400, 'invalid_allow')
    return {'allow': sorted({identifier(part, 'part') for part in allow})}


def json_text(value):
    return json.dumps(value, ensure_ascii=True, sort_keys=True, separators=(',', ':'))


@contextmanager
def transaction(database, write=False):
    connection = sqlite3.connect(database, timeout=8, isolation_level=None)
    connection.row_factory = sqlite3.Row
    try:
        connection.execute('PRAGMA foreign_keys = ON')
        connection.execute('BEGIN IMMEDIATE' if write else 'BEGIN')
        yield connection
        connection.commit()
    except BaseException:
        connection.rollback()
        raise
    finally:
        connection.close()


def _unique_object(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError('duplicate field')
    return result


def _invalid_number(value):
    raise ValueError(f'not a JSON number: {value}')


class JsonHandler(BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        pass

    def do_GET(self):
        self._handle()

    def do_POST(self):
        self._handle()

    def _input(self, target):
        if self.command == 'POST':
            if target.query:
                raise ValueError('unexpected query')
            size = int(self.headers.get('Content-Length', '0'))
            if not 1 <= size <= 65536:
                raise ValueError('invalid body length')
            return json.loads(
                self.rfile.read(size).decode('utf-8'),
                object_pairs_hook=_unique_object,
                parse_constant=_invalid_number,
            )
        return _unique_object(parse_qsl(
            target.query, keep_blank_values=True, strict_parsing=True,
            max_num_fields=8, errors='strict',
        ))

    def _handle(self):
        try:
            target = urlsplit(self.path)
            data = self._input(target)
        except (ValueError, RecursionError):
            self.send_json(400, {'error': 'invalid_request'})
            return
        try:
            result = self.route(self.command, target.path, data)
        except Problem as error:
            body = {'error': error.code}
            if error.proof is not None:
                body['proof'] = error.proof
            result = error.status, body
        except sqlite3.OperationalError as error:
            if getattr(error, 'sqlite_errorcode', 0) & 255 not in (sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED):
                raise
            result = 503, {'error': 'storage_busy'}
        if result is None:
            self.close_connection = True
            return
        self.send_json(*result)

    def send_json(self, status, body):
        raw = json_text(body).encode('utf-8')
        try:
            self.send_response(status)
            self.send_header('Content-Type', 'application/json; charset=utf-8')
            self.send_header('Content-Length', str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)
        except (BrokenPipeError, ConnectionResetError):
            self.close_connection = True


def http_json(base, path, payload=None, query=None, timeout=3):
    url = base.rstrip('/') + path
    if query:
        url += '?' + urlencode(query)
    raw = None if payload is None else json_text(payload).encode('utf-8')
    request = Request(url, data=raw, headers={'Content-Type': 'application/json'})
    try:
        response = build_opener(ProxyHandler({})).open(request, timeout=timeout)
    except HTTPError as error:
        response = error
    with response:
        return response.code, json.load(response)
