import json
import tempfile
import threading
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path

from desk.service import serve_desk
from mixer.service import serve_mixer
from wire import JsonHandler, Problem, http_json


SAMPLES = Path(__file__).resolve().parent.parent / 'samples'
ROOM = '青禾-一课'


def sample(name):
    return json.loads((SAMPLES / name).read_text(encoding='utf-8'))


class ServiceThread:
    def __init__(self, server):
        self.server = server
        self.url = f'http://127.0.0.1:{server.server_port}'
        self.thread = threading.Thread(target=server.serve_forever, kwargs={'poll_interval': 0.02})
        self.thread.start()

    def stop(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=3)
        if self.thread.is_alive():
            raise RuntimeError('HTTP server did not stop')


class FaultProxy(JsonHandler):
    def route(self, method, path, data):
        with self.server.lock:
            key = data.get('operation') or data.get('check')
            phase = self.server.faults.pop((path, key), None)
            upstream = self.server.upstream
        if phase == 'before':
            self._record(phase, path, key, None)
            return None
        if upstream is None:
            raise Problem(503, 'upstream_offline')
        if method == 'POST':
            status, body = http_json(upstream, path, payload=data)
        else:
            status, body = http_json(upstream, path, query=data)
        if phase == 'after':
            self._record(phase, path, key, status)
            return None
        return status, body

    def _record(self, phase, path, key, status):
        with self.server.lock:
            self.server.hits.append((phase, path, key, status))


class RehearsalCase(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory(prefix='qinghe-tests-')
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        proxy = ThreadingHTTPServer(('127.0.0.1', 0), FaultProxy)
        proxy.upstream = None
        proxy.faults = {}
        proxy.hits = []
        proxy.lock = threading.Lock()
        self.proxy = ServiceThread(proxy)
        self.addCleanup(self.proxy.stop)
        self.mixer = None
        self.desk = None
        self.addCleanup(self.stop_mixer)
        self.addCleanup(self.stop_desk)
        self.start_mixer()
        self.start_desk()

    def start_mixer(self):
        self.mixer = ServiceThread(serve_mixer(self.root / 'mixer.sqlite3'))
        with self.proxy.server.lock:
            self.proxy.server.upstream = self.mixer.url

    def stop_mixer(self):
        if self.mixer is not None:
            with self.proxy.server.lock:
                self.proxy.server.upstream = None
            self.mixer.stop()
            self.mixer = None

    def start_desk(self):
        self.desk = ServiceThread(serve_desk(self.root / 'desk.sqlite3', self.proxy.url))

    def stop_desk(self):
        if self.desk is not None:
            self.desk.stop()
            self.desk = None

    def reopen(self):
        self.stop_desk()
        self.stop_mixer()
        self.start_mixer()
        self.start_desk()

    def fault(self, phase, action, operation):
        with self.proxy.server.lock:
            self.proxy.server.faults[('/' + action, operation)] = phase

    def saw_fault(self, phase, action, operation, upstream_status=None):
        with self.proxy.server.lock:
            self.assertIn((phase, '/' + action, operation, upstream_status), self.proxy.server.hits)

    def call(self, side, action, *, get=False, **data):
        service = getattr(self, side)
        if get:
            return http_json(service.url, '/' + action, query=data)
        return http_json(service.url, '/' + action, payload=data)

    def ok(self, side, action, *, get=False, **data):
        status, body = self.call(side, action, get=get, **data)
        self.assertEqual(status, 200, (action, body))
        return body

    def error(self, side, action, status, code, *, get=False, **data):
        self.assertEqual(self.call(side, action, get=get, **data), (status, {'error': code}))

    def load(self, classroom=ROOM, version='晨练-1'):
        plan = sample('lesson.json')
        plan.update(classroom=classroom, version=version)
        return self.ok('mixer', 'load', **plan)

    def fader(self, part, value, classroom=ROOM):
        return self.ok('mixer', 'fader', classroom=classroom, part=part, value=value)

    def prime(self, classroom=ROOM):
        self.load(classroom)
        self.fader('甲', 40, classroom)
        self.fader('乙', 20, classroom)

    def output(self, classroom=ROOM):
        return self.ok('mixer', 'listen', get=True, classroom=classroom)['output']

    def start(self, operation, allow, classroom=ROOM):
        return self.ok('desk', 'solo', classroom=classroom, operation=operation, allow=allow)

    def leave(self, operation, start_round, classroom=ROOM):
        return self.ok('desk', 'release', classroom=classroom, operation=operation, start_round=start_round)

    def lookup(self, operation, classroom=ROOM):
        return self.ok('desk', 'lookup', get=True, classroom=classroom, operation=operation)

    def file(self, record, classroom=ROOM):
        return self.ok('desk', 'file', classroom=classroom, record=record)

    def read(self, record, classroom=ROOM):
        return self.ok('desk', 'read', get=True, classroom=classroom, record=record)

    def round_id(self, result):
        self.assertEqual(result['status'], 'applied')
        return result['receipt']['start_round']
