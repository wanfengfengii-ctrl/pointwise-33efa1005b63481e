from tests.support import ROOM, RehearsalCase, sample


class SetupTests(RehearsalCase):
    def test_reload_and_seat_routes(self):
        original = self.load()
        self.assertEqual(self.output(), {'甲': 0, '乙': 0})
        checks = {}
        for seat, part, lane, played in (
            ('靠门席', '甲', 'near', {'near': 30, 'far': 0}),
            ('靠窗席', '乙', 'far', {'near': 0, 'far': 30}),
        ):
            expected = {'classroom': ROOM, 'seat': seat, 'part': part, 'lane': lane, 'played': played}
            self.assertEqual(self.ok('mixer', 'check', classroom=ROOM, seat=seat), expected)
            checks[seat] = expected
        self.assertEqual(self.output(), {'甲': 0, '乙': 0})
        self.fader('甲', 40)
        self.fader('乙', 20)
        self.reopen()
        retry = sample('lesson.json')
        retry['seats'].reverse()
        self.assertEqual(self.ok('mixer', 'load', **retry), original)
        for seat, expected in checks.items():
            self.assertEqual(self.ok('mixer', 'check', get=True, classroom=ROOM, seat=seat), expected)
        self.assertEqual(self.output(), {'甲': 40, '乙': 20})
        history = self.file('校听后收课')
        self.assertEqual(history['cutoff'], 2)
        self.assertEqual([event['source'] for event in history['events']], ['fader', 'fader'])

    def test_bad_lane_rejects_entire_plan(self):
        original = self.load()
        left = self.ok('mixer', 'check', classroom=ROOM, seat='靠门席')
        right = self.ok('mixer', 'check', classroom=ROOM, seat='靠窗席')
        self.fader('乙', 20)
        invalid = sample('lesson.json')
        invalid['seats'][0]['lane'] = 'far'
        invalid['seats'][1]['lane'] = 'nowhere'
        self.error('mixer', 'load', 400, 'unknown_lane', **invalid)
        self.error('mixer', 'load', 400, 'unknown_lane', **dict(invalid, classroom='未建课'))
        self.error('mixer', 'listen', 404, 'classroom_not_found', get=True, classroom='未建课')
        self.error('mixer', 'check', 404, 'seat_not_found', classroom=ROOM, seat='陌生席')
        self.assertEqual(self.ok('mixer', 'check', get=True, classroom=ROOM, seat='靠门席'), left)
        self.assertEqual(self.ok('mixer', 'check', classroom=ROOM, seat='靠门席'), left)
        self.assertEqual(self.ok('mixer', 'check', classroom=ROOM, seat='靠窗席'), right)
        self.assertEqual(self.load(), original)
        self.assertEqual(self.output(), {'甲': 0, '乙': 20})
        self.error('mixer', 'load', 409, 'plan_already_fixed', **dict(original, version='晨练-2'))
        changed = sample('lesson.json')
        changed['seats'][0]['lane'], changed['seats'][1]['lane'] = 'far', 'near'
        self.error('mixer', 'load', 409, 'plan_already_fixed', **changed)
