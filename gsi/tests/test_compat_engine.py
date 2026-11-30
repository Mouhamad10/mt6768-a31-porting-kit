import os, tempfile, pathlib, subprocess, json, unittest
ENGINE=pathlib.Path(__file__).resolve().parents[1]/"compat_engine.py"

class EngineTests(unittest.TestCase):
    def run_engine(self, root, cwd, density="420"):
        env=os.environ.copy(); env["SYSROOT"]=str(root); env["LCD_DENSITY"]=density
        proc=subprocess.run(["python3",str(ENGINE)],cwd=cwd,env=env,capture_output=True, text=True)\n        if proc.returncode: raise AssertionError(proc.stderr or proc.stdout)
        return json.loads((pathlib.Path(cwd)/"compat-report.json").read_text())

    def test_density_idempotence_and_ten_stages(self):
        with tempfile.TemporaryDirectory() as td:
            root=pathlib.Path(td); (root/"system").mkdir()
            p=root/"system"/"build.prop"; p.write_text("ro.build.id=test\n")
            data=self.run_engine(root,td)
            self.assertIn("ro.sf.lcd_density=420",p.read_text())
            first=p.read_text(); self.run_engine(root,td)
            self.assertEqual(first,p.read_text()); self.assertEqual(20,len(data["stages"]))

    def test_existing_density_is_updated_not_duplicated(self):
        with tempfile.TemporaryDirectory() as td:
            root=pathlib.Path(td); (root/"system").mkdir()
            p=root/"system"/"build.prop"; p.write_text("ro.sf.lcd_density=320\nro.build.id=test\n")
            self.run_engine(root,td,"440")
            self.assertEqual(1,p.read_text().count("ro.sf.lcd_density="))
            self.assertIn("ro.sf.lcd_density=440",p.read_text())

    def test_conditional_detection_and_xml_gid_parsing(self):
        with tempfile.TemporaryDirectory() as td:
            root=pathlib.Path(td); (root/"system").mkdir()
            (root/"system"/"build.prop").write_text("ro.build.id=test\nro.build.version.sdk=36\n")
            (root/"system"/"foo_compressed.apex").write_bytes(b"x")
            (root/"system"/"netbpfload").write_bytes(b"x")
            (root/"system"/"platform.xml").write_text('<permissions><group gid="unknown_test"/><group gid="inet"/></permissions>')
            data=self.run_engine(root,td)
            stages={x["stage"]:x for x in data["stages"]}
            self.assertEqual("needs-review",stages["2-bpf-network"]["status"])
            self.assertEqual("needs-review",stages["3-apex"]["status"])
            val=stages["5-validation"]["details"]
            self.assertEqual(["unknown_test","inet"],[x["gid"] for x in val["platform_xml_groups"]])
            self.assertTrue(any(x["property"]=="ro.build.version.sdk" and x["value"]=="36" for x in val["properties"]))

    def test_absent_candidates_are_not_applicable(self):
        with tempfile.TemporaryDirectory() as td:
            root=pathlib.Path(td); (root/"build.prop").write_text("ro.build.id=test\n")
            data=self.run_engine(root,td)
            stages={x["stage"]:x for x in data["stages"]}
            self.assertEqual("not-applicable",stages["2-bpf-network"]["status"])
            self.assertEqual("not-applicable",stages["3-apex"]["status"])


    def test_core_property_conflict_audit(self):
        with tempfile.TemporaryDirectory() as td:
            root=pathlib.Path(td); (root/"system").mkdir(); (root/"product").mkdir()
            (root/"system"/"build.prop").write_text("ro.build.version.sdk=35\nro.product.device=a31\n")
            (root/"product"/"build.prop").write_text("ro.build.version.sdk=36\nro.product.device=a31\n")
            data=self.run_engine(root,td)
            stage={x["stage"]:x for x in data["stages"]}["6-property-consistency"]
            self.assertEqual("needs-review",stage["status"])
            self.assertIn("ro.build.version.sdk",stage["details"]["conflicts"])


    def test_invalid_density_rejected_before_edits(self):
        with tempfile.TemporaryDirectory() as td:
            root=pathlib.Path(td); (root/"system").mkdir()
            p=root/"system"/"build.prop"; p.write_text("ro.build.id=test\n")
            env=os.environ.copy(); env["SYSROOT"]=str(root); env["LCD_DENSITY"]="9999"
            proc=subprocess.run(["python3",str(ENGINE)],cwd=td,env=env,capture_output=True)
            self.assertNotEqual(0,proc.returncode)
            self.assertNotIn("ro.sf.lcd_density=",p.read_text())

    def test_missing_core_properties_are_reported(self):
        with tempfile.TemporaryDirectory() as td:
            root=pathlib.Path(td); (root/"system").mkdir()
            (root/"system"/"build.prop").write_text("ro.build.version.sdk=36\\n")
            data=self.run_engine(root,td)
            stage={x["stage"]:x for x in data["stages"]}["6-property-consistency"]
            self.assertEqual("needs-review",stage["status"])
            self.assertIn("ro.build.version.release",stage["details"]["missing_properties"])
            self.assertTrue(any("absent from all build.prop" in w for w in data["warnings"]))

    def test_second_five_stage_inventory(self):
        with tempfile.TemporaryDirectory() as td:
            root=pathlib.Path(td); (root/"system"/"etc"/"init").mkdir(parents=True); (root/"system"/"overlay").mkdir(); (root/"system"/"etc"/"vintf").mkdir(parents=True)
            (root/"system"/"etc"/"init"/"demo.rc").write_text("service demo /system/bin/demo\\n    class core\\n")
            (root/"system"/"overlay"/"demo.apk").write_bytes(b"apk")
            perm=root/"system"/"etc"/"permissions"/"privapp-permissions-demo.xml"
            perm.parent.mkdir(parents=True,exist_ok=True)
            perm.write_text('<permissions><permission name="android.permission.TEST"/></permissions>')
            (root/"system"/"etc"/"vintf"/"manifest.xml").write_text("<manifest><hal/></manifest>")
            (root/"system"/"dangling").symlink_to("missing-target")
            data=self.run_engine(root,td)
            stages={x["stage"]:x for x in data["stages"]}
            self.assertEqual("needs-review",stages["7-init-services"]["status"])
            self.assertEqual(1,stages["7-init-services"]["details"]["service_count"])
            self.assertEqual(20,len(data["stages"]))
            self.assertEqual("needs-review",stages["11-package-permissions"]["status"])
            self.assertEqual("audit",stages["14-library-duplicates"]["status"])
            self.assertEqual("audit",stages["15-config-surface"]["status"])
            self.assertEqual("needs-review",stages["8-filesystem-metadata"]["status"])
            self.assertEqual("needs-review",stages["9-overlay-packages"]["status"])
            self.assertEqual("needs-review",stages["10-vintf-inventory"]["status"])

if __name__=="__main__": unittest.main()
