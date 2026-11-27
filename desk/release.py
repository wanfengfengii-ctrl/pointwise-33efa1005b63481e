from desk.status import submit_request
from wire import control_parameters


def release_solo(store, link, classroom, operation, start_round):
    parameters = control_parameters('release', {'start_round': start_round})
    request = store.admit(classroom, operation, 'release', parameters)
    return submit_request(store, link, request)
