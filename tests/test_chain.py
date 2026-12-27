import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "server"))

import chain
from keccak import keccak256, selector


class ChainTests(unittest.TestCase):
    def test_keccak_empty(self):
        self.assertEqual(
            keccak256(b"").hex(),
            "c5d2460186f7233c927e7db2dcc703c0e500b653ca82273b7bfad8045d85a470",
        )

    def test_known_selector(self):
        self.assertEqual(selector("phase()"), "0xb1c9fe6e")

    def test_live_offer_read(self):
        offer = chain.offer_snapshot()
        self.assertEqual(offer["chain_id"], 56)
        self.assertEqual(offer["sale"].lower(), chain.SALE.lower())
        self.assertIn(offer["phase"], (0, 1, 2))
        self.assertGreaterEqual(offer["supply_left_pct"], 0)
        self.assertEqual(offer["source"], "BNB Chain read")

    def test_mint_calldata_uses_documented_selector(self):
        data = chain.mint_calldata("")
        self.assertTrue(data.startswith(selector("mintPhase2(address)")))
        self.assertEqual(len(data), 10 + 64)


if __name__ == "__main__":
    unittest.main()
