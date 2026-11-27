import json
import threading
import unittest

from mixer.service import serve_mixer
from tests.support import ROOM, RehearsalCase, ServiceThread


class ManualClock:
    def __init__(self):
        self._lock = threading.Lock()
        self._ms = 0

    def __call__(self):
        with self._lock:
            return self._ms

    def move_to(self, ms):
        with self._lock:
            if type(ms) is not int or ms < self._ms:
                raise ValueError("clock requires nondecreasing integer milliseconds")
            self._ms = ms


class HoldCheckLab(RehearsalCase):
    def setUp(self):
        self.clock = ManualClock()
        super().setUp()

    def start_mixer(self):
        server = serve_mixer(self.root / "mixer.sqlite3")
        server.clock_ms = self.clock
        self.mixer = ServiceThread(server)
        with self.proxy.server.lock:
            self.proxy.server.upstream = self.mixer.url


class V1EvidenceDemo(HoldCheckLab):
    def test_same_receipts_at_different_times(self):
        histories, runs = [], []
        steady = {"甲": 40, "乙": 20}
        quiet = {"甲": 40, "乙": 0}
        for room, origin, drop in ((ROOM, 0, 4999), ("青禾-二课", 10000, 5000)):
            self.clock.move_to(origin)
            self.prime(room)
            before = self.output(room)
            self.clock.move_to(origin + drop)
            middle = self.fader("乙", 0, room)["output"]
            self.clock.move_to(origin + 5500)
            after = self.fader("乙", 20, room)["output"]
            self.assertEqual([before, middle, after], [steady, quiet, steady])
            record = self.file("静听对照", room)
            self.assertEqual(self.read("静听对照", room), record)
            self.assertEqual(record["cutoff"], 4)
            events = [{key: value for key, value in event.items() if key != "classroom"}
                      for event in record["events"]]
            histories.append(events)
            runs.append({"drop_ms": drop, "recovery_ms": 5500, "output": after})

        self.assertEqual(histories[0], histories[1])
        print(json.dumps({"runs": runs, "v1_events": histories[0]},
                         ensure_ascii=False, sort_keys=True), flush=True)


if __name__ == "__main__":
    unittest.main()
