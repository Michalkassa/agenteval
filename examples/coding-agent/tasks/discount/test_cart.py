import unittest

from cart import discounted


class DiscountTest(unittest.TestCase):
    def test_takes_the_percentage_off(self):
        self.assertEqual(discounted(100, 20), 80)
