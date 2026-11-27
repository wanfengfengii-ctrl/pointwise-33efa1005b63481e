from dataclasses import asdict

from timeline.events import PlayedEvent
from timeline.receipts import read_first_receipt
from timeline.segments import read_played_prefix
from wire import Problem


def read_operation_result(connection, classroom, operation):
    receipt = read_first_receipt(connection, classroom, operation)
    if receipt is None:
        raise Problem(404, 'receipt_not_found')
    return receipt.evidence()


def read_played_history(connection, classroom):
    segment = read_played_prefix(connection, classroom)
    return {
        'classroom': segment.classroom,
        'cutoff': segment.cutoff,
        'events': [event_detail(event) for event in segment.events],
    }


def event_detail(event: PlayedEvent):
    return asdict(event)
