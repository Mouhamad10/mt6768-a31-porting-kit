import hashlib
import json
import tempfile
import unittest
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import patch_transaction as tx


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


class PatchTransactionTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.src = self.root / "src"
        self.dst = self.root / "dst"
        self.src.mkdir()
        self.dst.mkdir()
        self.backups = self.root / "backups"
        self.plan = self.root / "plan.json"
        self.report = self.root / "report.json"

    def tearDown(self):
        self.tmp.cleanup()

    def write_plan(self, operations):
        self.plan.write_text(json.dumps({"schema_version": 1, "operations": operations}))

    def test_dry_run_does_not_mutate(self):
        target = self.dst / "build.prop"
        target.write_text("ro.foo=old\n")
        old = target.read_bytes()
        self.write_plan([{"action":"replace_text","target":"build.prop",
                          "expected_sha256":digest(old),"old_text":"ro.foo=old",
                          "new_text":"ro.foo=new","expected_matches":1}])
        result = tx.execute(self.plan,self.src,self.dst,self.report,self.backups,False)
        self.assertEqual(result["status"],"validated")
        self.assertEqual(target.read_bytes(),old)
        self.assertFalse(self.backups.exists())

    def test_apply_and_rollback_replace(self):
        target = self.dst / "build.prop"
        target.write_text("ro.foo=old\n")
        old = target.read_bytes()
        self.write_plan([{"action":"replace_text","target":"build.prop",
                          "expected_sha256":digest(old),"old_text":"ro.foo=old",
                          "new_text":"ro.foo=new"}])
        tx.execute(self.plan,self.src,self.dst,self.report,self.backups,True)
        self.assertEqual(target.read_text(),"ro.foo=new\n")
        tx.rollback(self.report,self.dst,self.backups)
        self.assertEqual(target.read_bytes(),old)

    def test_copy_requires_hash_and_absent_target(self):
        source=self.src/"donor.xml"; source.write_text("<x/>")
        self.write_plan([{"action":"copy","source":"donor.xml","target":"etc/donor.xml",
                          "source_sha256":digest(b"<x/>")}])
        (self.dst/"etc").mkdir()
        tx.execute(self.plan,self.src,self.dst,self.report,self.backups,True)
        self.assertEqual((self.dst/"etc/donor.xml").read_text(),"<x/>")
        tx.rollback(self.report,self.dst,self.backups)
        self.assertFalse((self.dst/"etc/donor.xml").exists())

    def test_rejects_hash_mismatch_before_mutation(self):
        target=self.dst/"build.prop"; target.write_text("a=b\n")
        self.write_plan([{"action":"replace_text","target":"build.prop",
                          "expected_sha256":"0"*64,"old_text":"a=b","new_text":"a=c"}])
        with self.assertRaises(ValueError):
            tx.execute(self.plan,self.src,self.dst,self.report,self.backups,True)
        self.assertEqual(target.read_text(),"a=b\n")
        self.assertFalse(self.backups.exists())

    def test_rejects_match_count_mismatch(self):
        target=self.dst/"build.prop"; target.write_text("a=b\na=b\n")
        self.write_plan([{"action":"replace_text","target":"build.prop",
                          "expected_sha256":digest(target.read_bytes()),
                          "old_text":"a=b","new_text":"a=c","expected_matches":1}])
        with self.assertRaises(ValueError):
            tx.execute(self.plan,self.src,self.dst,self.report,self.backups,True)
        self.assertEqual(target.read_text(),"a=b\na=b\n")

    def test_delete_can_be_rolled_back(self):
        target=self.dst/"obsolete.rc"; target.write_text("service x /bin/x\n")
        original=target.read_bytes()
        self.write_plan([{"action":"delete","target":"obsolete.rc",
                          "expected_sha256":digest(original)}])
        tx.execute(self.plan,self.src,self.dst,self.report,self.backups,True)
        self.assertFalse(target.exists())
        tx.rollback(self.report,self.dst,self.backups)
        self.assertEqual(target.read_bytes(),original)

    def test_rejects_path_traversal(self):
        self.write_plan([{"action":"copy","source":"../outside","target":"out",
                          "source_sha256":"0"*64}])
        with self.assertRaises(ValueError):
            tx.execute(self.plan,self.src,self.dst,self.report,self.backups,False)

    def test_refuses_rollback_after_target_was_changed(self):
        target=self.dst/"build.prop"; target.write_text("a=b\n")
        self.write_plan([{"action":"replace_text","target":"build.prop",
                          "expected_sha256":digest(target.read_bytes()),
                          "old_text":"a=b","new_text":"a=c"}])
        tx.execute(self.plan,self.src,self.dst,self.report,self.backups,True)
        target.write_text("a=d\n")
        with self.assertRaises(ValueError):
            tx.rollback(self.report,self.dst,self.backups)


if __name__ == "__main__":
    unittest.main()
