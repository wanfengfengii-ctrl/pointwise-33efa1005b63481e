import json
import unittest

from tests.support import ROOM, RehearsalCase, sample


class RehearsalDayTests(RehearsalCase):
    def test_sample_day(self):
        script = sample('rehearsal.json')
        plan = self.ok('mixer', 'load', **sample('lesson.json'))
        for seat, expected_trial in (
            ('靠门席', {'near': 30, 'far': 0}),
            ('靠窗席', {'near': 0, 'far': 30}),
        ):
            result = self.ok('mixer', 'check', classroom=ROOM, seat=seat)
            self.assertEqual(result['played'], expected_trial)
        for part, level in script['initial_levels'].items():
            self.fader(part, level)
        self.assertEqual(self.output(), {'甲': 40, '乙': 20})
        start_round = self.round_id(self.start(script['solo_operation'], script['allow']))
        self.stop_desk()
        actual_masked = self.fader(**script['local_change'])['output']
        self.assertEqual(actual_masked, {'甲': 40, '乙': 0})
        self.assertEqual(self.output(), actual_masked)
        self.start_desk()
        released = self.leave(script['release_operation'], start_round)
        self.assertEqual(self.round_id(released), start_round)
        self.assertEqual(self.lookup(script['release_operation']), released)
        record = self.file(script['record'])
        self.assertEqual(self.read(script['record']), record)
        last_event = record['events'][-1]
        expected = {'masked': {'甲': 40, '乙': 0}, 'restored': {'甲': 40, '乙': 65}}
        actual = {'masked': actual_masked, 'restored': self.output()}
        downstream_expected = {
            'receipt_output': {'甲': 40, '乙': 65},
            'cutoff': 4,
            'event': 4,
            'source': 'release',
            'operation': script['release_operation'],
            'before': {'甲': 40, '乙': 0},
            'after': {'甲': 40, '乙': 65},
        }
        downstream_actual = {
            'receipt_output': released['receipt']['output'],
            'cutoff': record['cutoff'],
            'event': last_event['sequence'],
            'source': last_event['source'],
            'operation': last_event['operation'],
            'before': last_event['before'],
            'after': last_event['after'],
        }
        self.assertEqual(actual, expected)
        self.assertEqual(downstream_actual, downstream_expected)
        self.assertEqual(last_event['start_round'], start_round)
        self.assertEqual(released['receipt']['event'], last_event['sequence'])
        print('POINTWISE_SCENARIO ' + json.dumps({
            'case_id': 'v4',
            'input': {'plan': plan, 'rehearsal': script},
            'expected': expected,
            'actual': actual,
            'downstream_expected': downstream_expected,
            'downstream_actual': downstream_actual,
            'code_paths': ['mixer/faders.py', 'mixer/output.py', 'mixer/effects.py', 'desk/status.py', 'closing/issue.py'],
            'oracle': '手算甲独听期间乙为 0，结束后乙采用 65。两次直接调音、开始独听和退出各形成一次可听变化。',
        }, ensure_ascii=False, sort_keys=True), flush=True)


if __name__ == '__main__':
    unittest.main()
