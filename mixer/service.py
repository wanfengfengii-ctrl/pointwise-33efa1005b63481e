import argparse
import time
import uuid
from http.server import ThreadingHTTPServer

from lesson.catalog import LessonCatalog
from lesson.plans import load_plan
from lesson.soundcheck import check_seat
from mixer.effects import apply_release, apply_solo
from mixer.faders import set_fader
from mixer.hold import (
    admit_hold_check, hold_status, initialize_hold_checks, verify_hold_check,
)
from mixer.hold_runtime import configure_runtime
from mixer.output import listen
from mixer.state import MixerState
from timeline.events import initialize_events
from timeline.receipts import initialize_receipts
from timeline.views import read_operation_result, read_played_history
from wire import JsonHandler, Problem, fields, identifier, transaction


class MixerHttpHandler(JsonHandler):
    def route(self, method, path, data):
        database = self.server.database
        if method == 'POST' and path in ('/apply-solo', '/apply-release'):
            apply = apply_solo if path == '/apply-solo' else apply_release
            return 200, apply(database, data)
        if method == 'POST':
            with transaction(database, write=True) as connection:
                return 200, self._write(connection, path, data)
        with transaction(database, write=path == '/hold-observe') as connection:
            return 200, self._read(connection, path, data)

    @staticmethod
    def _write(connection, path, data):
        match path:
            case '/load':
                fields(data, 'classroom', 'version', 'seats')
                classroom = identifier(data['classroom'], 'classroom')
                return load_plan(connection, classroom, data['version'], data['seats'])
            case '/check':
                fields(data, 'classroom', 'seat')
                classroom = identifier(data['classroom'], 'classroom')
                return check_seat(connection, classroom, data['seat'])
            case '/fader':
                fields(data, 'classroom', 'part', 'value')
                classroom = identifier(data['classroom'], 'classroom')
                return set_fader(connection, classroom, data['part'], data['value'])
            case '/hold-observe':
                return admit_hold_check(connection, data)
            case _:
                raise Problem(404, 'route_not_found')

    @staticmethod
    def _read(connection, path, data):
        match path:
            case '/listen':
                fields(data, 'classroom')
                classroom = identifier(data['classroom'], 'classroom')
                return {'classroom': classroom, 'output': listen(MixerState(connection), classroom)}
            case '/check':
                fields(data, 'classroom', 'seat')
                classroom = identifier(data['classroom'], 'classroom')
                seat = identifier(data['seat'], 'seat')
                catalog = LessonCatalog(connection)
                if catalog.find_plan(classroom) is None:
                    raise Problem(404, 'classroom_not_found')
                result = catalog.read_check(classroom, seat)
                if result is None:
                    raise Problem(404, 'check_not_found')
                return result
            case '/first-receipt':
                fields(data, 'classroom', 'operation')
                classroom = identifier(data['classroom'], 'classroom')
                operation = identifier(data['operation'], 'operation')
                return read_operation_result(connection, classroom, operation)
            case '/played':
                fields(data, 'classroom')
                return read_played_history(connection, identifier(data['classroom'], 'classroom'))
            case '/hold-observe':
                return verify_hold_check(connection, data)
            case _:
                raise Problem(404, 'route_not_found')


def serve_mixer(database, port=0):
    clock_ms = getattr(serve_mixer, 'clock_ms', None)
    if clock_ms is None:
        clock_ms = lambda: int(time.monotonic() * 1000)
    run_id = f'run-{uuid.uuid4()}'
    configure_runtime(clock_ms, run_id)
    with transaction(database, write=True) as connection:
        LessonCatalog.initialize(connection)
        MixerState.initialize(connection)
        initialize_events(connection)
        initialize_receipts(connection)
        initialize_hold_checks(connection)
    server = ThreadingHTTPServer(('127.0.0.1', port), MixerHttpHandler)
    server.database = database
    server.clock_ms = clock_ms
    server.run_id = run_id
    return server


def main():
    parser = argparse.ArgumentParser(description='青禾返听混音服务')
    parser.add_argument('--db', required=True)
    parser.add_argument('--port', type=int, default=8761)
    args = parser.parse_args()
    with serve_mixer(args.db, args.port) as server:
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            return


if __name__ == '__main__':
    main()
