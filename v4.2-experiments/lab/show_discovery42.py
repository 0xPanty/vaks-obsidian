"""Build the self-contained public reader from verified local replay only."""
import argparse
import json
from pathlib import Path
from lab.discovery_trial42 import replay
from lab.bridge42 import replay as bridges
from lab.noise42 import replay as noise
from lab.revisit_story42 import STEPS
from lab.try_discovery42 import BEFORE, ARRIVAL, ASK, replay as batch
from vaks.learning import require

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT/'试用自主发现.html'
TEMPLATE = Path(__file__).with_name('discovery_page42.html')


def page():
    x = replay()
    x.update(updates=[t for _,t in STEPS], batch=batch(), bridges=bridges(), noise=noise(),
             batchDocs=BEFORE | ARRIVAL, batchQuestion=ASK)
    data = json.dumps(x,ensure_ascii=False,sort_keys=True,separators=(',',':'))
    # Prevent any source text from closing the JSON element, including excerpts
    # that happen to contain markup. Dynamic text in the viewer is escaped too.
    data = data.replace('<', r'\u003c').replace('>', r'\u003e').replace('&', r'\u0026')
    src = TEMPLATE.read_text(encoding='utf-8')
    require(src.count('%%REPLAY%%') == 1, '试用页模板无效。')
    return src.replace('%%REPLAY%%',data)


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--check',action='store_true')
    opts=p.parse_args()
    html = page()
    if opts.check:
        require(OUT.read_bytes() == html.encode(), '试用页和复核记录不一致。')
        print('试用页与原始阅读记录一致。')
    else:
        OUT.write_text(html,encoding='utf-8')
        print(OUT.name)


if __name__ == '__main__':
    main()
