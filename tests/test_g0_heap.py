import unittest

from test_dolphin_g0 import g0  # also sets the project's tools import path
from g0_heap import HeapLedger


class HeapAccountingTests(unittest.TestCase):
    def test_small_remainder_is_charged_to_allocation(self):
        heap = HeapLedger()
        heap.create(0, 0x8000, 0x1000, 320)
        self.assertEqual(heap.allocate(0x8000, 0x1020, 64), (64, 224))
        # The allocator cannot keep a 32-byte fragment. Charge the whole cell.
        self.assertEqual(heap.allocate(0x8000, 0x1060, 224), (256, 0))
        self.assertEqual(heap.peak, 320)
        heap.free(0, 0x1020)
        heap.free(0, 0x1060)
        self.assertEqual(heap.heaps[0x8000], {0x1000: 320})
        self.assertEqual(heap.total, 0)

    def test_free_payload_accounts_for_fragment_headers(self):
        heap = HeapLedger()
        heap.create(0, 0x8000, 0x1000, 256)
        heap.allocate(0x8000, 0x1020, 64)
        heap.allocate(0x8000, 0x1060, 64)
        heap.free(0, 0x1020)
        self.assertEqual(sum(n - 32 for n in heap.heaps[0x8000].values()), 128)
        heap.free(0, 0x1060)
        self.assertEqual(heap.heaps[0x8000], {0x1000: 256})


if __name__ == '__main__':
    unittest.main()
