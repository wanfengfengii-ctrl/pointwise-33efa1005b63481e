import argparse
from http.server import ThreadingHTTPServer

from closing.issue import file_lesson
from closing.readback import ClosingRecords, read_record
from desk.hold import HoldStore, get_hold_check, issue_certificate, open_hold_check
from desk.mixer_link import MixerLink
from desk.release import release_solo
from desk.requests import DeskRequestStore
from desk.solo import start_solo
from desk.status import lookup_request
from wire import JsonHandler, Problem, fields, identifier, transaction


class DeskHttpHandler(JsonHandler):
    def route(self, method, path, data):
        store, link = self.server.requests, self.server.link
        hold_store = self.server.hold_store
        match method, path:
            case 'POST', '/solo':
                fields(data, 'classroom', 'operation', 'allow')
                classroom = identifier(data['classroom'], 'classroom')
                operation = identifier(data['operation'], 'operation')
                return 200, start_solo(store, link, classroom, operation, data['allow'])
            case 'POST', '/release':
                fields(data, 'classroom', 'operation', 'start_round')
                classroom = identifier(data['classroom'], 'classroom')
                operation = identifier(data['operation'], 'operation')
                return 200, release_solo(store, link, classroom, operation, data['start_round'])
            case 'GET', '/lookup':
                fields(data, 'classroom', 'operation')
                classroom = identifier(data['classroom'], 'classroom')
                operation = identifier(data['operation'], 'operation')
                return 200, lookup_request(store, link, classroom, operation)
            case ('POST', '/file') | ('GET', '/read'):
                fields(data, 'classroom', 'record')
                classroom = identifier(data['classroom'], 'classroom')
                record = identifier(data['record'], 'record')
                if method == 'POST':
                    return 200, file_lesson(store, link, classroom, record)
                return 200, read_record(store.database, classroom, record)
            case 'POST', '/hold-check':
                return 200, open_hold_check(hold_store, link, data)
            case 'GET', '/hold-check':
                fields(data, 'classroom', 'check')
                classroom = identifier(data['classroom'], 'classroom')
                check_name = identifier(data['check'], 'check')
                return 200, get_hold_check(hold_store, link, classroom, check_name)
            case 'POST', '/hold-certificate':
                fields(data, 'classroom', 'check')
                classroom = identifier(data['classroom'], 'classroom')
                check_name = identifier(data['check'], 'check')
                return 200, issue_certificate(hold_store, link, classroom, check_name)
            case _:
                raise Problem(404, 'route_not_found')


def serve_desk(database, mixer_url, port=0):
    with transaction(database, write=True) as connection:
        DeskRequestStore.initialize(connection)
        ClosingRecords.initialize(connection)
        HoldStore.initialize(connection)
    server = ThreadingHTTPServer(('127.0.0.1', port), DeskHttpHandler)
    server.requests = DeskRequestStore(database)
    server.hold_store = HoldStore(database)
    server.link = MixerLink(mixer_url)
    return server


def main():
    parser = argparse.ArgumentParser(description='青禾领练控台服务')
    parser.add_argument('--db', required=True)
    parser.add_argument('--port', type=int, default=8762)
    parser.add_argument('--mixer', required=True)
    args = parser.parse_args()
    with serve_desk(args.db, args.mixer, args.port) as server:
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            return


if __name__ == '__main__':
    main()
