"""Verification entry: rerun the public hold-check drills plus the original
unittest regression.  Exits non-zero when any assertion fails.

Run from the repository root:

    python3 -B run_verification.py
"""
import sys
import unittest

import hold_check_lab


def main():
    loader = unittest.defaultTestLoader
    suite = unittest.TestSuite()
    suite.addTests(loader.discover('tests', top_level_dir='.'))
    suite.addTests(loader.loadTestsFromModule(hold_check_lab))
    count = suite.countTestCases()
    if not count:
        print('No tests discovered', file=sys.stderr)
        return 1
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    for status, failed_cases in (
        ('FAIL', (test for test, _ in result.failures)),
        ('ERROR', (test for test, _ in result.errors)),
        ('UNEXPECTED_SUCCESS', result.unexpectedSuccesses),
    ):
        for test in failed_cases:
            print(f'{status} {test.id()}')
    successful = result.wasSuccessful()
    print(f'VERIFY SUMMARY total={result.testsRun} failures={len(result.failures)} '
          f'errors={len(result.errors)} result={"PASS" if successful else "FAIL"}')
    return 0 if successful else 1


if __name__ == '__main__':
    raise SystemExit(main())
