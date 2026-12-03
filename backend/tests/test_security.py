from app.core.security import hash_password, password_needs_rehash, verify_password


def test_hash_is_argon2id_and_not_plaintext():
    hashed = hash_password("correct horse battery staple")
    assert hashed.startswith("$argon2id$")
    assert "correct horse" not in hashed


def test_verify_accepts_correct_and_rejects_wrong_password():
    hashed = hash_password("s3cret-passphrase")
    assert verify_password(hashed, "s3cret-passphrase") is True
    assert verify_password(hashed, "S3cret-passphrase") is False


def test_verify_rejects_garbage_hash_without_raising():
    assert verify_password("not-a-hash", "whatever") is False


def test_hashes_are_salted():
    assert hash_password("same-password-123") != hash_password("same-password-123")


def test_fresh_hash_does_not_need_rehash():
    assert password_needs_rehash(hash_password("another-passphrase")) is False
