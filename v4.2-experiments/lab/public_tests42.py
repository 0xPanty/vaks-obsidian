"""Run the repository's self-contained development tests only.

The old scoring module and the two pilot replays require an external study
package. They are deliberately excluded even if it happens to be installed.
"""
from pathlib import Path
import sys
import unittest


def suite():
    root=Path(__file__).resolve().parents[1]
    loader=unittest.TestLoader()
    result=unittest.TestSuite()
    for p in sorted((root/'tests').glob('test*.py')):
        if p.name=='test_protocol.py':
            continue
        selector='tests.'+p.stem
        if p.name=='test_timeline.py':
            selector+='.TimelineTests'
        result.addTests(loader.loadTestsFromName(selector))
    if loader.errors:
        raise RuntimeError('\n'.join(loader.errors))
    return result


if __name__=='__main__':
    print('仓内开发测试。未运行依赖外部材料的旧评分模块和两项早期复跑。',flush=True)
    tests=suite()
    result=unittest.TextTestRunner(verbosity=2 if '-v' in sys.argv else 1).run(tests)
    raise SystemExit(0 if result.wasSuccessful() else 1)
