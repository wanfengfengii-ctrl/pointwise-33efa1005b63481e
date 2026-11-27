from dataclasses import asdict

from lesson.catalog import LessonCatalog
from lesson.channels import validate_routes
from mixer.faders import initialize_faders
from wire import Problem, identifier


def load_plan(connection, classroom, version, seats):
    version = identifier(version, 'version')
    routes = validate_routes(seats)
    plan = {
        'classroom': classroom,
        'version': version,
        'seats': [asdict(route) for route in routes],
    }
    catalog = LessonCatalog(connection)
    existing = catalog.find_plan(classroom)
    if existing is not None:
        if existing != plan:
            raise Problem(409, 'plan_already_fixed')
        return existing
    catalog.save_plan(plan)
    initialize_faders(connection, classroom, [route.part for route in routes])
    return plan
