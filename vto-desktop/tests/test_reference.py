import unittest

from vto.core.reference import Reference


class TestReference(unittest.TestCase):
    def _full(self):
        ref = Reference()
        ref.set_point(1, (0, 100))
        ref.set_point(2, (200, 100))
        ref.set_point(3, (0, 0))
        ref.set_point(4, (100, 0))  # 100 px == 20 cm
        return ref

    def test_progressive_capture(self):
        ref = Reference()
        self.assertEqual(ref.next_unset_index(), 1)
        ref.set_point(1, (1, 1))
        self.assertEqual(ref.next_unset_index(), 2)
        self.assertFalse(ref.has_null_line())
        ref.set_point(2, (2, 2))
        self.assertTrue(ref.has_null_line())
        self.assertFalse(ref.is_complete())

    def test_null_line_and_scale(self):
        ref = self._full()
        self.assertTrue(ref.is_complete())
        self.assertIsNotNone(ref.null_line())
        self.assertAlmostEqual(ref.scale_cm_per_px(), 0.2, places=6)

    def test_incomplete_scale_is_none(self):
        ref = Reference()
        ref.set_point(1, (0, 0))
        ref.set_point(2, (1, 0))
        self.assertIsNone(ref.scale_cm_per_px())

    def test_bad_index(self):
        with self.assertRaises(ValueError):
            Reference().set_point(5, (0, 0))

    def test_flip_front(self):
        ref = Reference()
        self.assertTrue(ref.front_positive)
        ref.flip_front()
        self.assertFalse(ref.front_positive)

    def test_serialisation_roundtrip(self):
        ref = self._full()
        ref.flip_front()
        data = ref.to_dict()
        restored = Reference.from_dict(data)
        self.assertEqual(restored.points, ref.points)
        self.assertEqual(restored.front_positive, ref.front_positive)
        self.assertAlmostEqual(restored.scale_cm_per_px(), ref.scale_cm_per_px(), places=6)

    def test_from_empty(self):
        ref = Reference.from_dict(None)
        self.assertEqual(ref.next_unset_index(), 1)


if __name__ == "__main__":
    unittest.main()
