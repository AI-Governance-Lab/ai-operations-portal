"""Unit tests for 3-Tier Access Policy, Session Shield & Key Derivation."""

import time
import unittest
from src.security_guard import (
    derive_domain_key,
    get_daily_salt,
    hash_client_session,
    sign_invite_payload,
    verify_signed_invite_token,
    EnvStaticAccessGuard,
)


class TestSecurityGuard(unittest.TestCase):
    """Verifies cryptographic domain separation, zero-IP session hashing, and invite tokens."""

    def test_domain_key_separation(self) -> None:
        master = "sk-master-secret-key-1234567890"
        key_invite = derive_domain_key(master, "magic_invite")
        key_ledger = derive_domain_key(master, "audit_ledger")
        self.assertEqual(len(key_invite), 32)
        self.assertEqual(len(key_ledger), 32)
        self.assertNotEqual(key_invite, key_ledger)

    def test_daily_salt_determinism_with_secret(self) -> None:
        master = "sk-master-secret-key-1234567890"
        salt1 = get_daily_salt(master)
        salt2 = get_daily_salt(master)
        self.assertEqual(salt1, salt2)
        self.assertEqual(len(salt1), 16)

    def test_hash_client_session_never_contains_raw_ip(self) -> None:
        raw_ip = "198.51.100.25"
        session_hash = hash_client_session(raw_ip, master_secret="unit-test-secret")
        self.assertTrue(session_hash.startswith("anon-"))
        self.assertNotIn("198.51.100", session_hash)
        self.assertNotIn("25", session_hash.split("-")[1])

    def test_invite_token_lifecycle_and_tamper_rejection(self) -> None:
        master = "sk-unit-test-master-key"
        payload = {"pid": "VIP-9999", "lbl": "Test-Recruiter", "exp": int(time.time()) + 3600}
        token = sign_invite_payload(payload, master)
        self.assertTrue(token.startswith("INV1."))

        verified = verify_signed_invite_token(token, master)
        self.assertIsNotNone(verified)
        self.assertEqual(verified["pid"], "VIP-9999")
        self.assertEqual(verified["lbl"], "Test-Recruiter")

        # Wrong master key must be rejected
        wrong = verify_signed_invite_token(token, "sk-different-master-key")
        self.assertIsNone(wrong)

        # Tampered signature must be rejected
        tampered = token[:-2] + "00"
        self.assertIsNone(verify_signed_invite_token(tampered, master))

        # Expired token must be rejected
        expired_payload = {"pid": "VIP-OLD", "exp": int(time.time()) - 10}
        expired_token = sign_invite_payload(expired_payload, master)
        self.assertIsNone(verify_signed_invite_token(expired_token, master))


if __name__ == "__main__":
    unittest.main()
