from tests.support import ROOM, RehearsalCase


class PracticeTests(RehearsalCase):
    def test_direct_faders_and_limits(self):
        self.prime()
        self.assertEqual(self.output(), {'甲': 40, '乙': 20})
        before = self.file('调音前')
        for value in (-1, 101, True, False, None, '30', 20.0, {}, []):
            with self.subTest(value=value):
                self.error('mixer', 'fader', 400, 'invalid_value', classroom=ROOM, part='乙', value=value)
        self.error('mixer', 'fader', 400, 'invalid_fields', classroom=ROOM, part='乙')
        self.error('mixer', 'fader', 404, 'part_not_found', classroom=ROOM, part='丙', value=50)
        self.assertEqual(self.file('拒绝后')['events'], before['events'])
        self.assertEqual(self.output(), {'甲': 40, '乙': 20})
        self.assertEqual(self.fader('甲', 100)['output'], {'甲': 100, '乙': 20})
        self.assertEqual(self.fader('乙', 0)['output'], {'甲': 100, '乙': 0})
        self.assertEqual(self.output(), {'甲': 100, '乙': 0})

    def test_masked_local_change_survives_desk_disconnect(self):
        self.prime()
        start_round = self.round_id(self.start('S1', ['甲']))
        self.stop_desk()
        self.assertEqual(self.output(), {'甲': 40, '乙': 0})
        adjusted = self.fader('乙', 65)
        self.assertEqual(adjusted, {'classroom': ROOM, 'part': '乙', 'value': 65, 'output': {'甲': 40, '乙': 0}})
        self.start_desk()
        reply = self.leave('R', start_round)
        self.assertEqual(reply['receipt']['output'], {'甲': 40, '乙': 65})
        self.assertEqual(self.output(), {'甲': 40, '乙': 65})
        self.assertEqual(self.lookup('R'), reply)
        record = self.file('遮盖演练')
        self.assertEqual(record['cutoff'], 4)
        self.assertEqual([event['source'] for event in record['events']], ['fader', 'fader', 'solo', 'release'])
        self.assertEqual(record['events'][-1]['before'], {'甲': 40, '乙': 0})
        self.assertEqual(record['events'][-1]['after'], {'甲': 40, '乙': 65})
        self.assertEqual(record['events'][-1]['sequence'], reply['receipt']['event'])

    def test_overlap_in_both_release_orders(self):
        for first, between in [(0, {'甲': 0, '乙': 65}), (1, {'甲': 40, '乙': 0})]:
            with self.subTest(first=first):
                classroom = f'顺序-{first}'
                self.prime(classroom)
                rounds = [
                    self.round_id(self.start('S1', ['甲'], classroom)),
                    self.round_id(self.start('S2', ['乙'], classroom)),
                ]
                self.assertEqual(self.output(classroom), {'甲': 0, '乙': 0})
                self.assertEqual(self.fader('乙', 65, classroom)['output'], {'甲': 0, '乙': 0})
                self.assertEqual(self.leave('先退', rounds[first], classroom)['receipt']['output'], between)
                self.assertEqual(self.output(classroom), between)
                ended_again = self.leave('再退旧单', rounds[first], classroom)['receipt']
                self.assertFalse(ended_again['round_changed'])
                self.assertIsNone(ended_again['event'])
                self.assertEqual(ended_again['output'], between)
                self.assertEqual(self.leave('后退', rounds[1 - first], classroom)['receipt']['output'], {'甲': 40, '乙': 65})
                self.assertEqual(self.output(classroom), {'甲': 40, '乙': 65})

    def test_unchanged_output_still_has_control_receipts(self):
        self.load()
        start = self.start('S', ['乙', '甲', '乙'])
        self.assertEqual(self.start('S', ['甲', '乙']), start)
        self.assertTrue(start['receipt']['round_changed'])
        self.assertIsNone(start['receipt']['event'])
        self.assertEqual(start['receipt']['cutoff'], 0)
        reply = self.leave('R', self.round_id(start))
        self.assertTrue(reply['receipt']['round_changed'])
        self.assertIsNone(reply['receipt']['event'])
        self.assertEqual(self.lookup('R'), reply)
        self.assertEqual(self.file('空实播')['events'], [])
