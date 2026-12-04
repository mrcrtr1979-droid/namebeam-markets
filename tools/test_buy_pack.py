"""The /buy/ page offers one product: the 397 USD Agency Evidence Pack, open to anyone (Terry 2026-12-04, re-offer; supersedes payer rule D).
Run: python3 tools/test_buy_pack.py"""
import os, re, unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LIVE = '3cIeVdaJu9p7bD26pidIA1b'
DEAD = re.compile(r'7sY28rbNy58RbD25ledIA0V|dRmaEX2cY6cVayY14YdIA18|5kQ5kD2cYdFn36w4hadIA12|fZufZh6tebxfgXm6pidIA1a')


def read(rel):
    return open(os.path.join(ROOT, rel), encoding='utf-8').read()


class BuyPack(unittest.TestCase):
    def test_buy_page_links_only_the_live_pack_link(self):
        s = read('buy/index.html')
        links = re.findall(r'https://buy\.stripe\.com/([A-Za-z0-9]+)', s)
        self.assertEqual(links, [LIVE])

    def test_buy_page_prints_the_price_beside_the_pack(self):
        s = read('buy/index.html')
        self.assertIn('Agency Evidence Pack', s)
        self.assertIn('$397', s)
        self.assertNotIn('$49', s)

    def test_buy_page_does_not_say_paid_access_is_closed(self):
        s = read('buy/index.html')
        self.assertNotIn('is closed', s)
        self.assertNotIn('nothing to buy', s)

    def test_no_page_says_we_do_not_sell_to_measured_businesses(self):
        bad = []
        for dp, dn, fn in os.walk(ROOT):
            dn[:] = [d for d in dn if d not in ('.git', 'node_modules')]
            for f in fn:
                if f.endswith('.html'):
                    if 'do not sell to the businesses' in open(os.path.join(dp, f), encoding='utf-8', errors='replace').read():
                        bad.append(os.path.relpath(os.path.join(dp, f), ROOT))
        self.assertEqual(bad, [])

    def test_no_page_links_a_closed_payment_link(self):
        bad = []
        for dp, dn, fn in os.walk(ROOT):
            dn[:] = [d for d in dn if d not in ('.git', 'node_modules')]
            for f in fn:
                if f.endswith('.html'):
                    if DEAD.search(open(os.path.join(dp, f), encoding='utf-8', errors='replace').read()):
                        bad.append(os.path.relpath(os.path.join(dp, f), ROOT))
        self.assertEqual(bad, [])


if __name__ == '__main__':
    unittest.main()
