"""Verify journal paths and digests without product code."""

from hashlib import sha256


def check_records(case, records, before, after):
    paths = [row["path"] for row in records]
    case.assertTrue(paths, "no journal checks")
    case.assertCountEqual(paths, after.keys())
    for row in records:
        name = row["path"]
        old = before.get(name)
        case.assertEqual(row["before"], None if old is None else sha256(old).hexdigest(), name)
        case.assertEqual(row["after"], sha256(after[name]).hexdigest(), name)
