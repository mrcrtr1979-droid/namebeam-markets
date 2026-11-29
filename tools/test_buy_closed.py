"""The /buy/ page sells nothing (payer rule D, Terry 2026-11-27 9:36PM CT: keep the record free and close paid business access to it).
Run: python3 tools/test_buy_closed.py"""
import os, re, unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEAD = re.compile(r'7sY28rbNy58RbD25ledIA0V|dRmaEX2cY6cVayY14YdIA18|5kQ5kD2cYdFn36w4hadIA12|fZufZh6tebxfgXm6pidIA1a')


def read(rel):
    return open(os.path.join(ROOT, rel), encoding='utf-8').read()


class BuyClosed(unittest.TestCase):
    def test_buy_page_has_no_checkout_link_or_price(self):
        s = read('buy/index.html')
        self.assertNotIn('buy.stripe.com', s)
        self.assertIsNone(re.search(r'\$\s?\d', s), 'a price is printed on /buy/')

    def test_buy_page_has_no_as_of_marker(self):
        self.assertNotIn('nb:buy-asof', read('buy/index.html'))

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
