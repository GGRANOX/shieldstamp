"""Unit tests. The verification tests replay a REAL stamp transaction captured from
the regtest network (tests/fixtures/regtest_stamp.json), so decryption and txid
computation run through librustzcash on real Zcash bytes without needing a node."""

import copy
import json
import os
import tempfile
import unittest
from pathlib import Path

from shieldstamp import core, memo, merkle, zcrypto

FX = json.loads((Path(__file__).parent / "fixtures/regtest_stamp.json").read_text())


class FakeNode:
    """Serves the captured chain data like a zcashd verifier node would."""

    def __init__(self, raw_override=None, best_hash=None, confirmations=3):
        self.raw = {FX["receipts"]["dataset.csv"]["anchor"]["txid"]: FX["raw_tx"], FX["other_txid"]: FX["other_raw_tx"]}
        if raw_override:
            self.raw.update(raw_override)
        self.best_hash = best_hash
        self.confirmations = confirmations

    def call(self, method, *p):
        b = FX["block"]
        if method == "getrawtransaction":
            if p[0] not in self.raw:
                raise RuntimeError("No such mempool or blockchain transaction")
            return self.raw[p[0]]
        if method == "getblock":
            if p[0] != b["hash"]:
                raise RuntimeError("Block not found")
            if len(p) > 1 and p[1] == 2:
                raise RuntimeError("not needed")
            return {"hash": b["hash"], "height": b["height"], "time": b["time"], "tx": b["tx"],
                    "confirmations": self.confirmations}
        if method == "getblockhash":
            return self.best_hash or (b["hash"] if p[0] == b["height"] else "00" * 32)
        raise AssertionError(method)


class Docs:
    def __enter__(self):
        self.dir = tempfile.TemporaryDirectory()
        for name, text in FX["docs"].items():
            Path(self.dir.name, name).write_text(text)
        return Path(self.dir.name)

    def __exit__(self, *a):
        self.dir.cleanup()


def run(name, receipt=None, node=None, **kw):
    with Docs() as d:
        return core.verify(node or FakeNode(), d / name, receipt or FX["receipts"][name], **kw)


def failed(v):
    return [c.name for c in v.checks if not c.ok]


class MerkleTests(unittest.TestCase):
    def test_every_leaf_reaches_root_for_1_to_17_leaves(self):
        for n in range(1, 18):
            leaves = [merkle.leaf_hash(os.urandom(32), os.urandom(32)) for _ in range(n)]
            root, paths = merkle.build(leaves)
            for leaf, path in zip(leaves, paths):
                self.assertEqual(merkle.root_from_path(leaf, path), root, n)

    def test_single_leaf_root_is_leaf(self):
        leaf = merkle.leaf_hash(b"\1" * 32, b"\2" * 32)
        self.assertEqual(merkle.build([leaf]), (leaf, [[]]))

    def test_salt_changes_leaf(self):
        doc = os.urandom(32)
        self.assertNotEqual(merkle.leaf_hash(b"\0" * 32, doc), merkle.leaf_hash(b"\1" * 32, doc))

    def test_leaf_and_node_are_domain_separated(self):
        a, b = os.urandom(32), os.urandom(32)
        self.assertNotEqual(merkle.leaf_hash(a, b), merkle.node_hash(a, b))

    def test_wrong_sibling_side_breaks_path(self):
        leaves = [merkle.leaf_hash(os.urandom(32), os.urandom(32)) for _ in range(4)]
        root, paths = merkle.build(leaves)
        bad = [dict(s, side="L" if s["side"] == "R" else "R") for s in paths[0]]
        self.assertNotEqual(merkle.root_from_path(leaves[0], bad), root)

    def test_bad_inputs(self):
        with self.assertRaises(ValueError):
            merkle.build([])
        with self.assertRaises(ValueError):
            merkle.leaf_hash(b"short", b"\0" * 32)
        with self.assertRaises(ValueError):
            merkle.root_from_path(b"\0" * 32, [{"side": "X", "hash": "00" * 32}])


class MemoTests(unittest.TestCase):
    def test_roundtrip_with_zero_padding(self):
        root = os.urandom(32)
        m = memo.encode(root, 3).ljust(512, b"\0")
        self.assertEqual(memo.decode(m), (root, 3))

    def test_rejects_other_memos(self):
        for m in [b"", b"hello", b"SHIELDSTAMP1 zz 1", b"SHIELDSTAMP1 " + b"A" * 64 + b" 1",
                  b"SHIELDSTAMP1 " + b"a" * 64 + b" 0", b"\xff" * 20,
                  b"SHIELDSTAMP2 " + b"a" * 64 + b" 1"]:
            self.assertIsNone(memo.decode(m), m)


class RustCoreTests(unittest.TestCase):
    """Real Zcash bytes through librustzcash/orchard via the zs-crypto binary."""

    def test_txid_recomputed_from_raw_bytes(self):
        self.assertEqual(zcrypto.txid(FX["raw_tx"]), FX["receipts"]["dataset.csv"]["anchor"]["txid"])

    def test_uivk_derived_from_ufvk_matches_receipt(self):
        self.assertEqual(zcrypto.uivk_from_ufvk(FX["ufvk_stamp_account"]),
                         FX["receipts"]["dataset.csv"]["disclosure"]["orchard_uivk"])

    def test_disclosed_key_opens_exactly_the_stamp_note(self):
        out = zcrypto.decrypt(FX["receipts"]["dataset.csv"]["disclosure"]["orchard_uivk"], FX["raw_tx"])
        self.assertEqual(out["orchard_actions"], 2)
        self.assertEqual(len(out["decrypted"]), 1)  # the change note stays hidden
        self.assertEqual(out["decrypted"][0]["value_zat"], 0)
        root, n = memo.decode(out["decrypted"][0]["memo"])
        self.assertEqual((root.hex(), n), (FX["receipts"]["dataset.csv"]["commitment"]["root"], 3))

    def test_other_key_opens_nothing(self):
        out = zcrypto.decrypt(FX["uivk_other_account"], FX["raw_tx"])
        self.assertEqual(out["decrypted"], [])

    def test_no_transparent_parts(self):
        out = zcrypto.decrypt(FX["uivk_other_account"], FX["raw_tx"])
        self.assertEqual((out["transparent_in"], out["transparent_out"], out["sapling_outputs"]), (0, 0, 0))

    def test_garbage_rejected(self):
        with self.assertRaises(zcrypto.CryptoError):
            zcrypto.decrypt("uivkregtest1notakey", FX["raw_tx"])
        with self.assertRaises(zcrypto.CryptoError):
            zcrypto.txid("00" * 40)


class LineTreeTests(unittest.TestCase):
    def test_split_keeps_every_byte(self):
        for data in [b"", b"a", b"a\n", b"a\nb", b"a\r\nb\n\n", os.urandom(300)]:
            self.assertEqual(b"".join(merkle.split_lines(data)), data)

    def test_lines_root_binds_content_and_order(self):
        seed = os.urandom(32)
        base = merkle.lines_tree(b"one\ntwo\n", seed)[0]
        self.assertNotEqual(base, merkle.lines_tree(b"two\none\n", seed)[0])
        self.assertNotEqual(base, merkle.lines_tree(b"one\ntwo", seed)[0])  # missing final newline
        self.assertNotEqual(base, merkle.lines_tree(b"one\ntwo\n", os.urandom(32))[0])


class ExcerptTests(unittest.TestCase):
    """Disclose one line of a stamped file, keep every other line hidden."""

    def make(self, name="thesis-draft-v3.md", lines=(4,)):
        with Docs() as d:
            return core.make_excerpt(d / name, FX["receipts"][name], list(lines))

    def test_one_line_verifies_against_the_real_transaction(self):
        ex = self.make()
        v = core.verify_excerpt(FakeNode(), ex)
        self.assertTrue(v.ok, failed(v))
        self.assertIn("11.2%", ex["disclosed"][0]["text"])

    def test_several_lines_and_last_line_without_newline(self):
        n = FX["receipts"]["thesis-draft-v3.md"]["document"]["lines"]
        self.assertTrue(core.verify_excerpt(FakeNode(), self.make(lines=(1, n))).ok)
        self.assertTrue(core.verify_excerpt(FakeNode(), self.make("dataset.csv", (150,))).ok)

    def test_hidden_lines_and_secrets_are_not_in_the_excerpt(self):
        ex = self.make()
        text = json.dumps(ex)
        r = FX["receipts"]["thesis-draft-v3.md"]
        for secret in [r["commitment"]["line_seed"], r["document"]["sha256"], r["commitment"]["lines_root"],
                       "Authors", "Acknowledgements", "dataset.csv"]:
            self.assertNotIn(secret, text)

    def test_edited_line_fails(self):
        ex = self.make()
        ex["disclosed"][0]["bytes_hex"] = ex["disclosed"][0]["bytes_hex"].replace(b"11.2".hex(), b"09.8".hex())
        self.assertFalse(core.verify_excerpt(FakeNode(), ex).ok)

    def test_moved_line_fails(self):
        ex = self.make()
        ex["disclosed"][0]["line"] = 1  # claim the result was the title line
        self.assertIn("disclosed lines", failed(core.verify_excerpt(FakeNode(), ex)))

    def test_lines_from_two_documents_cannot_be_mixed(self):
        a, b = self.make(), self.make("dataset.csv", (2,))
        a["disclosed"].append(b["disclosed"][0])
        self.assertFalse(core.verify_excerpt(FakeNode(), a).ok)

    def test_excerpt_needs_the_stamped_file(self):
        with Docs() as d:
            (d / "thesis-draft-v3.md").write_text("something else\n")
            with self.assertRaises(ValueError):
                core.make_excerpt(d / "thesis-draft-v3.md", FX["receipts"]["thesis-draft-v3.md"], [1])

    def test_excerpt_deadline(self):
        t = FX["block"]["time"]
        self.assertEqual(failed(core.verify_excerpt(FakeNode(), self.make(), deadline_time=t - 1)),
                         ["before deadline"])


class VerifyTests(unittest.TestCase):
    def test_all_three_documents_verify(self):
        for name in FX["docs"]:
            v = run(name)
            self.assertTrue(v.ok, (name, failed(v)))
            self.assertEqual(len(v.checks), 5)

    def test_modified_document_fails(self):
        r = FX["receipts"]["thesis-draft-v3.md"]
        with Docs() as d:
            (d / "thesis-draft-v3.md").write_text(FX["docs"]["thesis-draft-v3.md"] + " ")
            v = core.verify(FakeNode(), d / "thesis-draft-v3.md", r)
        self.assertFalse(v.ok)
        self.assertIn("document hash", failed(v))
        self.assertIn("encrypted memo", failed(v))

    def test_other_document_with_this_receipt_fails(self):
        with Docs() as d:
            v = core.verify(FakeNode(), d / "dataset.csv", FX["receipts"]["analysis.py"])
        self.assertFalse(v.ok)

    def test_forged_root_in_receipt_does_not_help(self):
        r = copy.deepcopy(FX["receipts"]["analysis.py"])
        r["commitment"]["salt"] = "11" * 32  # attacker changes salt and claims a matching root
        leaf = merkle.leaf_hash(bytes.fromhex(r["commitment"]["salt"]), bytes.fromhex(r["commitment"]["lines_root"]))
        r["commitment"]["root"] = merkle.root_from_path(leaf, r["commitment"]["merkle_path"]).hex()
        v = run("analysis.py", r)
        self.assertEqual(failed(v), ["encrypted memo"])  # the chain, not the receipt, decides

    def test_wrong_viewing_key_fails(self):
        r = copy.deepcopy(FX["receipts"]["dataset.csv"])
        r["disclosure"]["orchard_uivk"] = FX["uivk_other_account"]
        v = run("dataset.csv", r)
        self.assertIn("encrypted memo", failed(v))

    def test_unknown_transaction_fails(self):
        r = copy.deepcopy(FX["receipts"]["dataset.csv"])
        r["anchor"]["txid"] = "ab" * 32
        self.assertIn("transaction on chain", failed(run("dataset.csv", r)))

    def test_node_serving_other_bytes_is_caught(self):
        txid = FX["receipts"]["dataset.csv"]["anchor"]["txid"]
        v = run("dataset.csv", node=FakeNode(raw_override={txid: FX["other_raw_tx"]}))
        self.assertIn("transaction on chain", failed(v))

    def test_receipt_claiming_earlier_block_fails(self):
        r = copy.deepcopy(FX["receipts"]["dataset.csv"])
        r["anchor"]["height"] -= 5
        r["anchor"]["block_time"] -= 3600
        self.assertIn("mined in block", failed(run("dataset.csv", r)))

    def test_block_not_in_best_chain_fails(self):
        self.assertIn("mined in block", failed(run("dataset.csv", node=FakeNode(best_hash="ff" * 32))))

    def test_min_confirmations(self):
        self.assertIn("mined in block", failed(run("dataset.csv", node=FakeNode(confirmations=2),
                                                     min_confirmations=6)))

    def test_deadlines(self):
        t, h = FX["block"]["time"], FX["block"]["height"]
        self.assertTrue(run("dataset.csv", deadline_time=t, deadline_height=h).ok)
        self.assertEqual(failed(run("dataset.csv", deadline_time=t - 1)), ["before deadline"])
        self.assertEqual(failed(run("dataset.csv", deadline_height=h - 1)), ["before deadline height"])

    def test_unknown_format(self):
        r = copy.deepcopy(FX["receipts"]["dataset.csv"])
        r["format"] = "something/9"
        self.assertFalse(run("dataset.csv", r).ok)

    def test_receipt_reveals_no_other_document(self):
        r = FX["receipts"]["dataset.csv"]
        text = json.dumps(r)
        for name in FX["docs"]:
            if name != "dataset.csv":
                self.assertNotIn(name, text)
                self.assertNotIn(FX["receipts"][name]["document"]["sha256"], text)


if __name__ == "__main__":
    unittest.main()
