import hashlib
from pathlib import Path

from paper_splitter.services.hashing import sha256_file


def test_sha256_file_matches_hashlib(tmp_path):
    p = tmp_path / "x.bin"
    data = b"hello world\n" * 1000
    p.write_bytes(data)
    expected = hashlib.sha256(data).hexdigest()
    assert sha256_file(p) == expected


def test_sha256_file_empty(tmp_path):
    p = tmp_path / "empty.bin"
    p.write_bytes(b"")
    assert sha256_file(p) == hashlib.sha256(b"").hexdigest()


def test_sha256_file_chunks_correctly(tmp_path):
    # 大于默认 chunk size 1MB，验证流式拼接正确
    p = tmp_path / "big.bin"
    data = b"A" * (3 * 1024 * 1024 + 17)
    p.write_bytes(data)
    assert sha256_file(p) == hashlib.sha256(data).hexdigest()
