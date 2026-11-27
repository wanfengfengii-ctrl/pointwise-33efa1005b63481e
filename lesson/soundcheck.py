from dataclasses import asdict, dataclass

from lesson.catalog import LessonCatalog
from lesson.channels import route_for_seat
from mixer.output import trial_play
from wire import Problem, identifier


@dataclass(frozen=True)
class SoundcheckResult:
    classroom: str
    seat: str
    part: str
    lane: str
    played: dict


def check_seat(connection, classroom, seat):
    seat = identifier(seat, 'seat')
    catalog = LessonCatalog(connection)
    plan = catalog.find_plan(classroom)
    if plan is None:
        raise Problem(404, 'classroom_not_found')
    route = route_for_seat(plan, seat)
    played = trial_play(route)
    result = asdict(SoundcheckResult(classroom, seat, route.part, route.lane, played))
    catalog.save_check(classroom, seat, result)
    return result
