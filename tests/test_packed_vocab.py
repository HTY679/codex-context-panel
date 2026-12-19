"""Check packed release vocabularies against every rank in the source table."""
from pathlib import Path
import sys
import tempfile
import unittest
import zlib

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from composition import _mergeable_ranks
from scripts.pack_vocab import pack


class PackedVocabularyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = ROOT / 'vendor'
        cls.raw = (cls.source / 'o200k_base.tiktoken').read_bytes()
        cls.packed = pack(cls.raw)

    def test_all_ranks_and_compressed_size(self):
        with tempfile.TemporaryDirectory() as tmp:
            vendor = Path(tmp)
            (vendor / 'o200k_base.bin').write_bytes(self.packed)
            decoded = _mergeable_ranks(vendor)
            self.assertEqual(len(decoded), 199998)
            self.assertTrue(decoded == _mergeable_ranks(self.source))
        self.assertLess(len(zlib.compress(self.packed, 9)), len(zlib.compress(self.raw, 9)) // 2)

    def test_reject_damaged_input_or_release(self):
        with self.assertRaises(ValueError):
            pack(self.raw[:-1])
        with tempfile.TemporaryDirectory() as tmp:
            vendor = Path(tmp)
            (vendor / 'o200k_base.bin').write_bytes(self.packed[:-1])
            (vendor / 'o200k_base.tiktoken').write_bytes(self.raw)
            with self.assertRaises(ValueError):
                _mergeable_ranks(vendor)
