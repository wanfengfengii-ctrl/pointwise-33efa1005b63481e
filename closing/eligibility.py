from wire import Problem


class PendingDeskWork(Problem):
    def __init__(self):
        super().__init__(409, 'pending_desk_work')


def ensure_closable(store, connection, classroom):
    if store.has_pending(connection, classroom):
        raise PendingDeskWork()
