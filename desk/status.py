from desk.mixer_link import MixerUnavailable
from wire import Problem, identifier


def request_view(request):
    if request.receipt is None:
        return {
            'status': 'pending',
            'classroom': request.classroom,
            'operation': request.operation,
            'kind': request.kind,
            'parameters': request.parameters,
        }
    return {
        'status': 'applied',
        'receipt': {key: value for key, value in request.receipt.items() if key != 'admission'},
    }


def _matches(request, receipt):
    if not isinstance(receipt, dict):
        return False
    if any(receipt.get(key) != value for key, value in request.identity().items()):
        return False
    if type(receipt.get('admission')) is not int:
        return False
    try:
        start_round = identifier(receipt.get('start_round'), 'start_round', 256)
    except Problem:
        return False
    if request.kind == 'release' and start_round != request.parameters['start_round']:
        return False
    output = receipt.get('output')
    cutoff = receipt.get('cutoff')
    event = receipt.get('event')
    return (
        isinstance(output, dict) and len(output) == 2
        and all(type(value) is int and 0 <= value <= 100 for value in output.values())
        and type(receipt.get('round_changed')) is bool
        and type(cutoff) is int and cutoff >= 0 and 'event' in receipt
        and (event is None or (type(event) is int and 0 < event == cutoff))
    )


def confirm_receipt(store, request, receipt):
    if _matches(request, receipt):
        current = store.confirm(request, receipt)
        if current is not None:
            return request_view(current)
    return request_view(request)


def submit_request(store, link, request):
    if request.receipt is not None:
        return request_view(request)
    try:
        receipt = link.submit(request)
    except MixerUnavailable:
        return request_view(request)
    except Problem:
        store.discard_unaccepted(request)
        raise
    return confirm_receipt(store, request, receipt)


def lookup_request(store, link, classroom, operation):
    request = store.get(classroom, operation)
    if request is None:
        raise Problem(404, 'operation_not_found')
    if request.receipt is not None:
        return request_view(request)
    try:
        receipt = link.read_receipt(classroom, operation)
    except MixerUnavailable:
        return request_view(request)
    return confirm_receipt(store, request, receipt)
