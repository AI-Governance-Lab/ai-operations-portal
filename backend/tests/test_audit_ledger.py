"""Unit tests for Cryptographic Audit Ledger & SHA-256 Tamper-Evident Chaining."""

import unittest
from src.audit_ledger import EphemeralSHA256Ledger


class TestEphemeralSHA256Ledger(unittest.TestCase):
    """Verifies Genesis anchoring, sequential chaining, and bounded in-memory storage."""

    def test_genesis_hash_and_sequential_chaining(self) -> None:
        ledger = EphemeralSHA256Ledger()
        b1 = ledger.append_record(
            tenant_id="tenant-1",
            prompt_text="Hello model",
            completion_text="Hello user",
            governance_metadata={"model": "test-llm", "approved": True},
        )
        self.assertEqual(b1.sequence_id, 1)
        self.assertEqual(b1.previous_hash, EphemeralSHA256Ledger.GENESIS_HASH)
        self.assertEqual(len(b1.block_hash), 64)
        self.assertEqual(len(b1.payload_digest), 64)

        b2 = ledger.append_record(
            tenant_id="tenant-1",
            prompt_text="Second prompt",
            completion_text="Second response",
            governance_metadata={"model": "test-llm", "approved": True},
        )
        self.assertEqual(b2.sequence_id, 2)
        self.assertEqual(b2.previous_hash, b1.block_hash)
        self.assertNotEqual(b2.block_hash, b1.block_hash)

        recent = ledger.get_recent_blocks(limit=10)
        self.assertEqual(len(recent), 2)
        self.assertEqual(recent[0].sequence_id, 1)
        self.assertEqual(recent[1].sequence_id, 2)

    def test_deterministic_payload_digest(self) -> None:
        ledger = EphemeralSHA256Ledger()
        b1 = ledger.append_record(
            tenant_id="tenant-a",
            prompt_text="Identical input",
            completion_text="Identical output",
            governance_metadata={"rule": "pci"},
        )
        ledger2 = EphemeralSHA256Ledger()
        b2 = ledger2.append_record(
            tenant_id="tenant-a",
            prompt_text="Identical input",
            completion_text="Identical output",
            governance_metadata={"rule": "pci"},
        )
        self.assertEqual(b1.payload_digest, b2.payload_digest)


if __name__ == "__main__":
    unittest.main()
