"""Process-wide runtime for hold checks: mixer clock and run identity.

The mixer measures hold checks by its own clock.  Every mixer process receives
a run identifier; reopening the mixer (same database, new process) starts a new
run so that unproven measurements are cut off while already proven windows keep
their original run reference.
"""
from dataclasses import dataclass


@dataclass
class HoldRuntime:
    clock_ms: object
    run_id: str


_runtime = HoldRuntime(clock_ms=lambda: 0, run_id='run-1')


def configure_runtime(clock_ms, run_id):
    global _runtime
    _runtime = HoldRuntime(clock_ms=clock_ms, run_id=run_id)


def now_ms():
    value = _runtime.clock_ms()
    if type(value) is not int:
        raise ValueError('hold clock must return integer milliseconds')
    return value


def current_run():
    return _runtime.run_id
