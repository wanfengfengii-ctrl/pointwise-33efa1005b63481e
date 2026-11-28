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
        serve_mixer.clock_ms = self.clock
        server = serve_mixer(self.root / "mixer.sqlite3")
        self.mixer = ServiceThread(server)
        with self.proxy.server.lock:
            self.proxy.server.upstream = self.mixer.url

    def origin(self):
        """Return the current clock value as a fresh zero point for a test.

        The clock never moves backwards, so each test treats the current value
        as its own time zero; subsequent moves only add positive offsets.
        """
        return self.clock()

    # Hold-check helpers -------------------------------------------------
    def hold_open(self, check, minimums=None, duration_ms=5000, classroom=ROOM):
        return self.ok(
            'desk', 'hold-check', classroom=classroom, check=check,
            minimums=minimums or {'甲': 10, '乙': 10},
            duration_ms=duration_ms,
        )

    def hold_status(self, check, classroom=ROOM):
        return self.ok('desk', 'hold-check', get=True,
                       classroom=classroom, check=check)

    def hold_certificate(self, check, classroom=ROOM):
        return self.ok('desk', 'hold-certificate',
                       classroom=classroom, check=check)

    def assert_window(self, view, origin_ms, duration_ms, run):
        self.assertEqual(view['status'], 'qualified')
        window = view['window']
        self.assertEqual((window['start_ms'], window['end_ms']),
                         (origin_ms, origin_ms + duration_ms))
        self.assertEqual(window['end_ms'] - window['start_ms'], duration_ms)
        self.assertEqual(window['run'], run)
        self.assertTrue(window['evidence'])
        return window


class V1EvidenceDemo(HoldCheckLab):
    """The original V1调音/收课/复领 regression, unchanged."""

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


class BoundaryZeroTests(HoldCheckLab):
    """归零时点 4999 与 5000：恰满时越界先认定达标。"""
    duration = 5000

    def test_zeroing_at_4999_fails_at_5000_succeeds(self):
        summary = {}
        for drop in (4999, 5000):
            room = f"边界-{drop}"
            origin = self.origin()
            self.prime(room)
            self.assertEqual(self.output(room), {'甲': 40, '乙': 20})
            opened = self.hold_open('合声一', classroom=room)
            self.assertEqual(opened['status'], 'running')
            self.assertIsNone(opened['window'])
            self.assertIsNone(opened['certificate'])
            self.clock.move_to(origin + drop)
            self.fader('乙', 0, room)
            self.clock.move_to(origin + 5500)
            self.fader('乙', 20, room)
            # 当前读数前后一致
            self.assertEqual(self.output(room), {'甲': 40, '乙': 20})
            view = self.hold_status('合声一', room)
            summary[str(drop)] = view['status']
            if drop == 4999:
                self.assertEqual(view['status'], 'running')
                self.assertIsNone(view['window'])
                self.error('desk', 'hold-certificate', 409, 'hold_not_qualified',
                           classroom=room, check='合声一')
            else:
                window = self.assert_window(view, origin, self.duration,
                                            self.mixer.server.run_id)
                document = self.hold_certificate('合声一', room)
                self.assertEqual(document, {
                    'classroom': room,
                    'check': '合声一',
                    'minimums': {'甲': 10, '乙': 10},
                    'duration_ms': self.duration,
                    'window': window,
                })
                # 复领同一文档
                self.assertEqual(self.hold_certificate('合声一', room), document)
                self.assertEqual(self.hold_status('合声一', room)['certificate'], document)
        print('POINTWISE_SCENARIO ' + json.dumps({
            'case_id': 'hold-boundary',
            'zero_points': [4999, 5000],
            'status_by_zero_point': summary,
            'oracle': '乙在4999归零只持续4999毫秒不达标；恰满5000毫秒归零先认定达标，当前读数同为甲40乙20。',
        }, ensure_ascii=False, sort_keys=True), flush=True)

    def test_qualified_change_continues_and_solo_mask_breaks(self):
        duration = 5000
        room = '段内变化'
        origin = self.origin()
        self.prime(room)
        self.hold_open('合声一', classroom=room)
        self.clock.move_to(origin + 3000)
        # 段内把乙调到15，仍高于下限10，合格变化接续
        self.assertEqual(self.fader('乙', 15, room)['output'], {'甲': 40, '乙': 15})
        self.clock.move_to(origin + duration)
        view = self.hold_status('合声一', room)
        window = self.assert_window(view, origin, duration, self.mixer.server.run_id)
        self.hold_certificate('合声一', room)

        # 原独听入口使乙归零：实际返听按同一越界规则（证据已保留）
        room2 = '独听遮盖'
        origin2 = self.origin()
        self.prime(room2)
        self.clock.move_to(origin2)
        self.hold_open('合声二', classroom=room2)
        self.clock.move_to(origin2 + 2000)
        start_round = self.round_id(self.start('Solo甲', ['甲'], room2))
        self.assertEqual(self.output(room2), {'甲': 40, '乙': 0})
        self.clock.move_to(origin2 + 6000)
        self.leave('结束独听', start_round, room2)
        self.assertEqual(self.output(room2), {'甲': 40, '乙': 20})
        self.clock.move_to(origin2 + 11000)
        view2 = self.hold_status('合声二', room2)
        # 乙被遮盖为0越界打断，重开合格段从 origin2+6000 起算
        self.assert_window(view2, origin2 + 6000, duration, self.mixer.server.run_id)
        self.assertNotEqual(view2['window']['evidence'], window['evidence'])


class ReopenCutoffTests(HoldCheckLab):
    """重开切断未证实计量，已证实首段保留（同一数据库）。"""
    duration = 5000

    def test_unproven_candidate_resets_after_reopen(self):
        room = '重开-未证实'
        origin = self.origin()
        self.prime(room)
        self.hold_open('合声一', classroom=room)
        self.clock.move_to(origin + 4000)
        view = self.hold_status('合声一', room)
        self.assertEqual(view['status'], 'running')
        old_run = self.mixer.server.run_id
        self.reopen()
        new_run = self.mixer.server.run_id
        self.assertNotEqual(old_run, new_run)
        # 重开后首次查证：旧候选被切断，新运行期重新起算，尚未达标
        self.clock.move_to(origin + 6000)
        view = self.hold_status('合声一', room)
        self.assertEqual(view['status'], 'running')
        self.error('desk', 'hold-certificate', 409, 'hold_not_qualified',
                   classroom=room, check='合声一')
        # 保持音量到 origin+11000：新运行期的 5000 毫秒时段
        self.clock.move_to(origin + 11000)
        view = self.hold_status('合声一', room)
        self.assert_window(view, origin + 6000, self.duration, new_run)
        document = self.hold_certificate('合声一', room)
        self.assertEqual(document['window']['run'], new_run)

    def test_proven_window_survives_reopen_via_verify(self):
        room = '重开-查证证实'
        origin = self.origin()
        self.prime(room)
        self.hold_open('合声一', classroom=room)
        old_run = self.mixer.server.run_id
        self.clock.move_to(origin + self.duration)
        # 无输出变化的回查直接证实达标
        view = self.hold_status('合声一', room)
        self.assert_window(view, origin, self.duration, old_run)
        self.reopen()
        self.assertNotEqual(old_run, self.mixer.server.run_id)
        document = self.hold_certificate('合声一', room)
        self.assertEqual(document['window'], {
            'run': old_run,
            'start_ms': origin,
            'end_ms': origin + self.duration,
            'evidence': view['window']['evidence'],
        })
        self.assertEqual(document['window']['evidence'], view['window']['evidence'])

    def test_proven_window_survives_reopen_via_zeroing(self):
        room = '重开-归零证实'
        origin = self.origin()
        self.prime(room)
        self.hold_open('合声一', classroom=room)
        old_run = self.mixer.server.run_id
        self.clock.move_to(origin + self.duration)
        # 归零这一输出变化先核对变化前的一段，恰满5000证实
        self.fader('乙', 0, room)
        view = self.hold_status('合声一', room)
        self.assert_window(view, origin, self.duration, old_run)
        self.clock.move_to(origin + 5500)
        self.fader('乙', 20, room)
        self.reopen()
        document = self.hold_certificate('合声一', room)
        self.assertEqual(document['window']['run'], old_run)
        self.assertEqual((document['window']['start_ms'], document['window']['end_ms']),
                         (origin, origin + self.duration))


class LostResponseTests(HoldCheckLab):
    """开办失答：原号原参续办沿用首次现场受理，改参冲突。"""
    duration = 5000

    def test_lost_open_response_resumes_original_admission(self):
        room = '失答续办'
        origin = self.origin()
        self.prime(room)
        self.fault('before', 'hold-observe', '合声一')
        lost = self.hold_open('合声一', classroom=room)
        self.assertEqual(lost['status'], 'pending')
        self.saw_fault('before', 'hold-observe', '合声一')
        # 原开办请求续送（同号同参）
        resent = self.hold_open('合声一', classroom=room)
        self.assertEqual(resent['status'], 'running')
        self.clock.move_to(origin + self.duration)
        view = self.hold_status('合声一', room)
        self.assert_window(view, origin, self.duration, self.mixer.server.run_id)

    def test_parameter_change_conflicts_and_evidence_must_match(self):
        room = '改参冲突'
        origin = self.origin()
        self.prime(room)
        # 原号下限更严（乙15），另一号下限为乙10
        self.hold_open('合声一', minimums={'甲': 10, '乙': 15},
                       duration_ms=self.duration, classroom=room)
        # 同号改参冲突
        self.error('desk', 'hold-check', 409, 'hold_conflict',
                   classroom=room, check='合声一',
                   minimums={'甲': 10, '乙': 15}, duration_ms=4000)
        self.error('desk', 'hold-check', 409, 'hold_conflict',
                   classroom=room, check='合声一',
                   minimums={'甲': 20, '乙': 20}, duration_ms=self.duration)
        # 另一校听号下限更宽：同一次返听下它能达标而原号越界
        other = self.hold_open('合声二', duration_ms=self.duration, classroom=room)
        self.assertEqual(other['status'], 'running')
        self.clock.move_to(origin + 3000)
        self.assertEqual(
            self.fader('乙', 12, room)['output'], {'甲': 40, '乙': 12})
        self.clock.move_to(origin + self.duration)
        other_view = self.hold_status('合声二', room)
        self.assertEqual(other_view['status'], 'qualified')
        original = self.hold_status('合声一', room)
        self.assertEqual(original['status'], 'running')
        self.assertIsNone(original['window'])
        # 只有其他校听号的证据时，原单无签发资格
        self.error('desk', 'hold-certificate', 409, 'hold_not_qualified',
                   classroom=room, check='合声一')
        # 另一时长的证据同样无资格（用另一课堂保证独立计量）
        room_b = '异时证据'
        origin_b = self.origin()
        self.prime(room_b)
        self.hold_open('合声三', duration_ms=3000, classroom=room_b)
        self.clock.move_to(origin_b + 8000)
        self.assertEqual(self.hold_status('合声三', room_b)['status'], 'qualified')
        self.error('desk', 'hold-certificate', 404, 'hold_not_found',
                   classroom=room_b, check='合声一')

    def test_signed_certificate_is_reclaimable_after_mixer_offline(self):
        room = '离线复领'
        origin = self.origin()
        self.prime(room)
        self.hold_open('合声一', classroom=room)
        self.clock.move_to(origin + self.duration)
        document = self.hold_certificate('合声一', room)
        # 停混音端、重开控台（控台使用原数据库）
        self.stop_mixer()
        self.stop_desk()
        self.start_desk()
        self.assertEqual(self.hold_certificate('合声一', room), document)
        view = self.hold_status('合声一', room)
        self.assertEqual(view['status'], 'qualified')
        self.assertEqual(view['window'], document['window'])
        self.assertEqual(view['certificate'], document)
        self.assertEqual(view['minimums'], document['minimums'])
        self.assertEqual(view['duration_ms'], document['duration_ms'])
        # 未知号仍按404
        self.error('desk', 'hold-check', 404, 'hold_not_found', get=True,
                   classroom=room, check='不存在')
        self.error('desk', 'hold-certificate', 404, 'hold_not_found',
                   classroom=room, check='不存在')


if __name__ == "__main__":
    unittest.main()
