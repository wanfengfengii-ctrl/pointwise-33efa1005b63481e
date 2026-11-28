from http.client import HTTPException

from wire import Problem, http_json


class MixerUnavailable(Exception):
    pass


class MixerLink:
    def __init__(self, base_url):
        self.base_url = base_url

    def _call(self, path, payload=None, query=None):
        try:
            status, body = http_json(self.base_url, path, payload=payload, query=query)
        except (OSError, HTTPException, ValueError) as error:
            raise MixerUnavailable() from error
        if not isinstance(body, dict):
            raise MixerUnavailable()
        return status, body

    def submit(self, request):
        identity = request.identity()
        payload = {key: value for key, value in identity.items() if key != 'kind'}
        status, body = self._call('/apply-' + request.kind, payload=payload)
        if status == 200:
            return body
        if (
            status in (400, 404, 409)
            and body.get('proof') == identity
            and isinstance(body.get('error'), str)
        ):
            raise Problem(status, body['error'])
        raise MixerUnavailable()

    def read_receipt(self, classroom, operation):
        status, body = self._call('/first-receipt', query={'classroom': classroom, 'operation': operation})
        if status == 200:
            return body
        if status == 404 and body.get('error') == 'receipt_not_found':
            return None
        raise MixerUnavailable()

    def read_played_history(self, classroom):
        status, body = self._call('/played', query={'classroom': classroom})
        if status == 200:
            return body
        if status == 404 and body.get('error') == 'classroom_not_found':
            raise Problem(404, 'classroom_not_found')
        raise MixerUnavailable()

    def open_hold_check(self, payload):
        status, body = self._call('/hold-observe', payload=payload)
        if status == 200:
            return body
        if status in (400, 404, 409) and isinstance(body.get('error'), str):
            raise Problem(status, body['error'])
        raise MixerUnavailable()

    def verify_hold_check(self, classroom, check_name):
        status, body = self._call(
            '/hold-observe',
            query={'classroom': classroom, 'check': check_name},
        )
        if status == 200:
            return body
        if status in (400, 404, 409) and isinstance(body.get('error'), str):
            raise Problem(status, body['error'])
        raise MixerUnavailable()
