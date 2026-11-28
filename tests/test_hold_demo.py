"""Runnable demonstration: open a dual-seat hold check, sign the qualified
certificate, then reclaim the same document by its original check number.

Run from the repository root:

    python3 -B -m tests.test_hold_demo
"""
import json
import tempfile
import unittest
from pathlib import Path

from hold_check_lab import HoldCheckLab
from tests.support import ROOM


class HoldCheckDemo(HoldCheckLab):
    duration = 5000

    def test_sign_and_reclaim_certificate_by_number(self):
        origin = self.origin()
        self.prime()
        self.clock.move_to(origin)
        self.assertEqual(self.output(), {'甲': 40, '乙': 20})

        opened = self.hold_open('合声一')
        print('POINTWISE_DEMO 开办校听: ' + json.dumps(opened, ensure_ascii=False),
              flush=True)
        self.assertEqual(opened['status'], 'running')

        # 段内合格变化接续：乙调到15仍不低于下限10
        self.clock.move_to(origin + 3000)
        self.fader('乙', 15)
        self.clock.move_to(origin + self.duration)
        qualified = self.hold_status('合声一')
        print('POINTWISE_DEMO 查证达标: ' + json.dumps(qualified, ensure_ascii=False),
              flush=True)
        self.assertEqual(qualified['status'], 'qualified')

        document = self.hold_certificate('合声一')
        print('POINTWISE_DEMO 签发校听单: ' + json.dumps(document, ensure_ascii=False),
              flush=True)

        # 停混音端、重开控台，按原号领回同一文档
        self.stop_mixer()
        self.stop_desk()
        self.start_desk()
        reclaimed = self.hold_certificate('合声一')
        print('POINTWISE_DEMO 按号复领: ' + json.dumps(reclaimed, ensure_ascii=False),
              flush=True)
        self.assertEqual(reclaimed, document)
        self.assertEqual(reclaimed['window']['start_ms'], origin)
        self.assertEqual(reclaimed['window']['end_ms'], origin + self.duration)


if __name__ == '__main__':
    unittest.main()
