"""Contract and error-path tests for dual-seat hold checks."""
from hold_check_lab import HoldCheckLab
from tests.support import ROOM


class HoldCheckContractTests(HoldCheckLab):
    duration = 5000

    def test_validation_and_unknown_identifiers(self):
        origin = self.origin()
        self.prime()
        self.clock.move_to(origin)
        # 非法时长
        for bad_duration in (0, -1, 1.5, '5000', None):
            with self.subTest(bad_duration=bad_duration):
                self.error('desk', 'hold-check', 400, 'invalid_duration',
                           classroom=ROOM, check='坏时长',
                           minimums={'甲': 10, '乙': 10}, duration_ms=bad_duration)
        # 非法下限
        for bad_minimums in (
            {'甲': 10},
            {'甲': 10, '乙': 101},
            {'甲': -1, '乙': 10},
            {'甲': 10, '丙': 10},
            {},
        ):
            with self.subTest(bad_minimums=bad_minimums):
                self.error('desk', 'hold-check', 400, 'invalid_minimums',
                           classroom=ROOM, check='坏下限',
                           minimums=bad_minimums, duration_ms=self.duration)
        # 字段缺失/多余
        self.error('desk', 'hold-check', 400, 'invalid_fields',
                   classroom=ROOM, check='缺字段', minimums={'甲': 10, '乙': 10})
        # 未知课堂
        self.error('desk', 'hold-check', 404, 'classroom_not_found',
                   classroom='未开课堂', check='合声一',
                   minimums={'甲': 10, '乙': 10}, duration_ms=self.duration)
        # 未知校听号
        self.error('desk', 'hold-check', 404, 'hold_not_found', get=True,
                   classroom=ROOM, check='不存在')
        self.error('desk', 'hold-certificate', 404, 'hold_not_found',
                   classroom=ROOM, check='不存在')

    def test_statuses_pending_running_qualified_and_signed(self):
        origin = self.origin()
        self.prime()
        self.clock.move_to(origin)
        opened = self.hold_open('合声一')
        self.assertEqual(opened, {
            'classroom': ROOM, 'check': '合声一',
            'minimums': {'甲': 10, '乙': 10}, 'duration_ms': self.duration,
            'status': 'running', 'window': None, 'certificate': None,
        })
        self.clock.move_to(origin + 4000)
        running = self.hold_status('合声一')
        self.assertEqual(running['status'], 'running')
        self.assertIsNone(running['window'])
        self.error('desk', 'hold-certificate', 409, 'hold_not_qualified',
                   classroom=ROOM, check='合声一')
        self.clock.move_to(origin + self.duration)
        qualified = self.hold_status('合声一')
        self.assertEqual(qualified['status'], 'qualified')
        window = qualified['window']
        self.assertEqual(window['start_ms'], origin)
        self.assertEqual(window['end_ms'], origin + self.duration)
        self.assertTrue(window['run'] and window['evidence'])
        # 签单固定条件、时段和出处
        document = self.hold_certificate('合声一')
        self.assertEqual(set(document), {'classroom', 'check', 'minimums',
                                         'duration_ms', 'window'})
        self.assertEqual(document['window'], window)
        # 状态回包中的 certificate 即这份原签件；重复签单幂等
        self.assertEqual(self.hold_status('合声一')['certificate'], document)
        self.assertEqual(self.hold_certificate('合声一'), document)

    def test_repost_same_parameters_is_idempotent_including_lost_reply(self):
        origin = self.origin()
        self.prime()
        self.clock.move_to(origin)
        self.hold_open('合声一')
        # 同号同参续办不改变计量
        again = self.hold_open('合声一')
        self.assertEqual(again['status'], 'running')
        # 受理后回包丢失，原号原参重投仍以首次受理为准
        self.fault('after', 'hold-observe', '合声二')
        lost = self.hold_open('合声二')
        self.assertEqual(lost['status'], 'pending')
        self.saw_fault('after', 'hold-observe', '合声二', 200)
        resent = self.hold_open('合声二')
        self.assertEqual(resent['status'], 'running')
        self.clock.move_to(origin + self.duration)
        view = self.hold_status('合声二')
        self.assertEqual(view['window']['start_ms'], origin)

    def test_undelivered_open_stays_pending_and_blocks_certificate(self):
        origin = self.origin()
        self.prime()
        self.clock.move_to(origin)
        self.fault('before', 'hold-observe', '合声一')
        pending = self.hold_open('合声一')
        self.assertEqual(pending['status'], 'pending')
        # 原开办尚未送达时，查询只报待核
        self.assertEqual(self.hold_status('合声一')['status'], 'pending')
        self.error('desk', 'hold-certificate', 503, 'hold_pending',
                   classroom=ROOM, check='合声一')
        # 续送后受理
        self.assertEqual(self.hold_open('合声一')['status'], 'running')

    def test_qualified_view_and_certificate_survive_mixer_outage(self):
        origin = self.origin()
        self.prime()
        self.clock.move_to(origin)
        self.hold_open('合声一')
        self.clock.move_to(origin + self.duration)
        document = self.hold_certificate('合声一')
        self.stop_mixer()
        # 混音端离线：控台凭已存视图与签件应答，查证不改变返听
        view = self.hold_status('合声一')
        self.assertEqual(view['status'], 'qualified')
        self.assertEqual(view['window'], document['window'])
        self.assertEqual(self.hold_certificate('合声一'), document)

    def test_solo_mask_is_judged_by_actual_output(self):
        origin = self.origin()
        self.prime()
        self.clock.move_to(origin)
        # 独听生效中开办：乙实际返听为0，不满足下限
        start_round = self.round_id(self.start('独听', ['甲']))
        self.assertEqual(self.output(), {'甲': 40, '乙': 0})
        opened = self.hold_open('合声一')
        self.assertEqual(opened['status'], 'running')
        self.clock.move_to(origin + 3000)
        self.leave('退独听', start_round)
        self.assertEqual(self.output(), {'甲': 40, '乙': 20})
        # 解除遮盖后的输出变化才起算合格段
        self.clock.move_to(origin + 8000)
        view = self.hold_status('合声一')
        self.assertEqual(view['window']['start_ms'], origin + 3000)
        self.assertEqual(view['window']['end_ms'], origin + 3000 + self.duration)

    def test_verification_does_not_change_monitor_output(self):
        origin = self.origin()
        self.prime()
        self.clock.move_to(origin)
        self.hold_open('合声一')
        before = self.output()
        for offset in (1000, 2000, 4999, 5000):
            self.clock.move_to(origin + offset)
            self.hold_status('合声一')
            self.assertEqual(self.output(), before)
        self.hold_certificate('合声一')
        self.assertEqual(self.output(), before)
