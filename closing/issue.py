from closing.eligibility import ensure_closable
from closing.readback import ClosingRecords
from closing.summary import build_summary
from desk.mixer_link import MixerUnavailable
from wire import Problem, transaction


def file_lesson(store, link, classroom, record):
    with transaction(store.database, write=True) as connection:
        records = ClosingRecords(connection)
        existing = records.find(classroom, record)
        if existing is not None:
            return existing.document()
        ensure_closable(store, connection, classroom)
        try:
            history = link.read_played_history(classroom)
        except MixerUnavailable as error:
            raise Problem(503, 'mixer_unavailable') from error
        summary = build_summary(classroom, record, history)
        records.save(summary)
        return summary.document()
