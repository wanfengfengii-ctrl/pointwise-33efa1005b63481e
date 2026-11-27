from dataclasses import dataclass

from wire import Problem, fields, identifier


LANES = ('near', 'far')


@dataclass(frozen=True)
class SeatRoute:
    seat: str
    part: str
    lane: str


def validate_routes(value):
    if not isinstance(value, list) or len(value) != 2:
        raise Problem(400, 'two_seats_required')
    routes = []
    for item in value:
        fields(item, 'seat', 'part', 'lane')
        route = SeatRoute(*(identifier(item[key], key) for key in ('seat', 'part', 'lane')))
        if route.lane not in LANES:
            raise Problem(400, 'unknown_lane')
        routes.append(route)
    for attribute in ('seat', 'part', 'lane'):
        if getattr(routes[0], attribute) == getattr(routes[1], attribute):
            raise Problem(400, f'duplicate_{attribute}')
    return sorted(routes, key=lambda route: route.seat)


def route_for_seat(plan, seat):
    for item in plan['seats']:
        if item['seat'] == seat:
            return SeatRoute(**item)
    raise Problem(404, 'seat_not_found')
