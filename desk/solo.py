from desk.status import submit_request
from wire import control_parameters


def start_solo(store, link, classroom, operation, allow):
    parameters = control_parameters('solo', {'allow': allow})
    request = store.admit(classroom, operation, 'solo', parameters)
    return submit_request(store, link, request)
