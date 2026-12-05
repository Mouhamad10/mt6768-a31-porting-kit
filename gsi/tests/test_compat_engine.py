import os, tempfile, pathlib, subprocess, json, unittest
ENGINE=pathlib.Path(__file__).resolve().parents[1]/"compat_engine.py"

class EngineTests(unittest.TestCase):
    def run_engine(self, root, cwd, density="420"):
        env=os.environ.copy(); env["SYSROOT"]=str(root); env["LCD_DENSITY"]=density
        proc=subprocess.run(["python3",str(ENGINE)],cwd=cwd,env=env,capture_output=True, text=True)
        if proc.returncode: raise AssertionError(proc.stderr or proc.stdout)
        return json.loads((pathlib.Path(cwd)/"compat-report.json").read_text())

    def test_density_idempotence_and_ten_stages(self):
        with tempfile.TemporaryDirectory() as td:
            root=pathlib.Path(td); (root/"system").mkdir()
            p=root/"system"/"build.prop"; p.write_text("ro.build.id=test\n")
            data=self.run_engine(root,td)
            self.assertIn("ro.sf.lcd_density=420",p.read_text())
            first=p.read_text(); self.run_engine(root,td)
            self.assertEqual(first,p.read_text()); self.assertEqual(20,len(data["stages"]))


    def test_density_only_changes_system_partition_property_file(self):
        with tempfile.TemporaryDirectory() as td:
            root=pathlib.Path(td)
            (root/"system_ext").mkdir(); (root/"product").mkdir(); (root/"vendor").mkdir()
            target=root/"build.prop"; target.write_text("ro.build.id=test\n")
            others=[]
            for part in ("system_ext","product","vendor"):
                p=root/part/"build.prop"; p.write_text("ro.sf.lcd_density=360\n"); others.append(p)
            before=[p.read_bytes() for p in others]
            self.run_engine(root,td,"440")
            self.assertIn("ro.sf.lcd_density=440",target.read_text())
            self.assertEqual(before,[p.read_bytes() for p in others])

    def test_density_missing_system_build_prop_is_non_mutating(self):
        with tempfile.TemporaryDirectory() as td:
            root=pathlib.Path(td); (root/"product").mkdir()
            p=root/"product"/"build.prop"; p.write_text("ro.sf.lcd_density=360\n")
            data=self.run_engine(root,td,"440")
            self.assertEqual("needs-review",data["stages"][0]["status"])
            self.assertEqual("ro.sf.lcd_density=360\n",p.read_text())

    def test_existing_density_is_updated_not_duplicated(self):
        with tempfile.TemporaryDirectory() as td:
            root=pathlib.Path(td); (root/"system").mkdir()
            p=root/"system"/"build.prop"; p.write_text("ro.sf.lcd_density=320\nro.build.id=test\nro.sf.lcd_density=360\n")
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


    def test_density_symlink_escape_is_rejected(self):
        with tempfile.TemporaryDirectory() as td, tempfile.TemporaryDirectory() as outside:
            root=pathlib.Path(td)
            external=pathlib.Path(outside)/"build.prop"
            external.write_text("ro.sf.lcd_density=360\n")
            (root/"build.prop").symlink_to(external)
            data=self.run_engine(root,td,"440")
            self.assertEqual("ro.sf.lcd_density=360\n",external.read_text())
            stage={x["stage"]:x for x in data["stages"]}["1-base-properties"]
            self.assertEqual("needs-review",stage["status"])
            self.assertIn("symlink",stage["details"]["reason"])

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
            (root/"system"/"build.prop").write_text("ro.build.version.sdk=36\n")
            data=self.run_engine(root,td)
            stage={x["stage"]:x for x in data["stages"]}["6-property-consistency"]
            self.assertEqual("needs-review",stage["status"])
            self.assertIn("ro.build.version.release",stage["details"]["missing_properties"])
            self.assertTrue(any("Required global System properties are absent" in w for w in data["warnings"]))

    def test_second_five_stage_inventory(self):
        with tempfile.TemporaryDirectory() as td:
            root=pathlib.Path(td); (root/"system"/"etc"/"init").mkdir(parents=True); (root/"system"/"overlay").mkdir(); (root/"system"/"etc"/"vintf").mkdir(parents=True)
            (root/"system"/"etc"/"init"/"demo.rc").write_text("service demo /system/bin/demo\n    class core\n")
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

    def test_stages_11_to_15_individual_inventory(self):
        with tempfile.TemporaryDirectory() as td:
            root=pathlib.Path(td); system=root/"system"
            (system/"priv-app"/"Demo").mkdir(parents=True)
            (system/"etc"/"permissions").mkdir(parents=True)
            (system/"etc"/"permissions"/"privapp-permissions-demo.xml").write_text('<permissions><permission name="android.permission.TEST"/></permissions>')
            (system/"lib64").mkdir(); (system/"lib64"/"dup.so").write_bytes(b"a")
            (root/"vendor"/"lib64").mkdir(parents=True); (root/"vendor"/"lib64"/"dup.so").write_bytes(b"b")
            (system/"etc"/"firmware").mkdir(parents=True); (system/"etc"/"firmware"/"demo.fw").write_bytes(b"fw")
            (system/"fonts").mkdir(); (system/"fonts"/"demo.ttf").write_bytes(b"font")
            (system/"etc"/"demo.cfg").write_text("x")
            data=self.run_engine(root,td); stages={x["stage"]:x for x in data["stages"]}
            self.assertEqual("needs-review",stages["11-package-permissions"]["status"])
            self.assertIn("android.permission.TEST",[x["permission"] for x in stages["11-package-permissions"]["details"]["permission_names"]])
            self.assertEqual(1,stages["12-firmware-modules"]["details"]["count"])
            self.assertEqual(1,stages["13-ui-assets"]["details"]["count"])
            self.assertIn("dup.so",stages["14-library-duplicates"]["details"]["duplicate_basenames"])
            self.assertTrue(stages["15-config-surface"]["details"]["partition_extension_counts"])

    def test_stage16_does_not_report_sibling_partitions_missing_for_system_image(self):
        with tempfile.TemporaryDirectory() as td:
            root=pathlib.Path(td)
            (root/"build.prop").write_text("ro.build.version.sdk=36\n")
            data=self.run_engine(root,td)
            stage={x["stage"]:x for x in data["stages"]}["16-partition-layout"]
            self.assertEqual("not-assessable",stage["status"])
            self.assertEqual("system-image-root",stage["details"]["scope"])
            self.assertNotIn("missing",stage["details"])

    def test_report_identifies_selected_a31_target_profile(self):
        with tempfile.TemporaryDirectory() as td:
            root=pathlib.Path(td)
            (root/"build.prop").write_text("ro.build.version.sdk=36\n")
            data=self.run_engine(root,td)
            self.assertEqual("SM-A315F",data["target_profile"]["model"])
            self.assertEqual("MT6768",data["target_profile"]["soc"])
            self.assertTrue(data["target_profile"]["capacity_verified"])
            self.assertEqual(4282175488, data["target_profile"]["system_partition_limit_bytes"])

    def test_stage16_accepts_a31_merged_system_ext_layout(self):
        with tempfile.TemporaryDirectory() as td:
            root=pathlib.Path(td)
            for part in ("system","vendor","product","odm"):
                (root/part).mkdir()
            (root/"system"/"build.prop").write_text("ro.build.version.sdk=36\n")
            data=self.run_engine(root,td)
            stage={x["stage"]:x for x in data["stages"]}["16-partition-layout"]
            self.assertEqual("audit",stage["status"])
            self.assertEqual([],stage["details"]["missing"])
            self.assertEqual("merged_under_system",stage["details"]["system_ext"]["target_layout"])
            self.assertFalse(stage["details"]["system_ext"]["separate_partition_present"])

    def test_stages_16_to_20_individual_inventory_and_nonmutation(self):
        with tempfile.TemporaryDirectory() as td:
            root=pathlib.Path(td); system=root/"system"; system.mkdir()
            (system/"build.prop").write_text("ro.sf.lcd_density=420\n")
            (system/"etc").mkdir(); (system/"etc"/"demo.fc").write_text("/demo u:object_r:demo:s0\n# comment\n")
            (system/"etc"/"linker.config").write_text("namespace.default\n")
            (system/"demo.rc").write_text("on boot\nimport /system/etc/demo.rc\n")
            (system/"good.xml").write_text("<root><child/></root>")
            (system/"bad.xml").write_text("<root>")
            before={str(p):p.read_bytes() for p in root.rglob("*") if p.is_file()}
            data=self.run_engine(root,td); stages={x["stage"]:x for x in data["stages"]}
            s16=stages["16-partition-layout"]["details"]
            self.assertTrue(s16["partitions"]["system"]["present"])
            self.assertIn("vendor",s16["missing"])
            self.assertEqual(1,stages["17-selinux-file-contexts"]["details"]["count"])
            self.assertEqual(1,stages["18-linker-config"]["details"]["count"])
            self.assertEqual(2,stages["19-init-triggers-imports"]["details"]["count"])
            s20=stages["20-xml-wellformedness"]["details"]
            self.assertEqual(1,s20["valid_count"]); self.assertEqual(1,s20["invalid_count"])
            after={str(p):p.read_bytes() for p in root.rglob("*") if p.is_file() and p.name != "compat-report.json"}
            self.assertEqual(before,after,"audit stages must not mutate source files")


    def test_workflow_has_eroFS_tree_processing_and_no_passthrough(self):
        workflow=pathlib.Path(__file__).resolve().parents[2]/".github"/"workflows"/"gsi-port.yml"
        text=workflow.read_text()
        self.assertIn('mount -t erofs -o loop,ro system.raw sysroot',text)
        self.assertIn('echo "SRC=tree" > src.txt',text)
        self.assertIn('SRC=(mount|tree)',text)
        self.assertIn("tools/erofs_rebuild.py",text)
        builder=(pathlib.Path(__file__).resolve().parents[2]/"tools"/"erofs_rebuild.py").read_text()
        self.assertIn("cmd+=['-zlz4']",builder)
        self.assertIn("cmd+=['-zlz4hc,'+str(compression_level)]",builder)
        self.assertNotIn('echo "SRC=image" > src.txt',text)
        self.assertIn('No extracted source tree to repack',text)


    def test_android_mount_symlinks_are_not_false_dangling(self):
        with tempfile.TemporaryDirectory() as td:
            root=pathlib.Path(td)
            (root/"system"/"bin").mkdir(parents=True)
            (root/"system"/"bin"/"init").write_text("init")
            (root/"system"/"lib64").mkdir(parents=True)
            (root/"init").symlink_to("/system/bin/init")
            (root/"sdcard").symlink_to("/storage/self/primary")
            (root/"system"/"lib64"/"libc.so").symlink_to("/apex/com.android.runtime/lib64/bionic/libc.so")
            data=self.run_engine(root,td)
            stage={x["stage"]:x for x in data["stages"]}["8-filesystem-metadata"]
            self.assertEqual("audit",stage["status"])
            self.assertEqual([],stage["details"]["dangling_symlinks"])
            self.assertEqual(2,len(stage["details"]["external_mount_symlinks"]))

    def test_partition_scoped_identity_does_not_trigger_missing_property_warning(self):
        with tempfile.TemporaryDirectory() as td:
            root=pathlib.Path(td); (root/"system").mkdir()
            (root/"system"/"build.prop").write_text(
                "ro.build.version.sdk=37\n"
                "ro.build.version.release=17\n"
                "ro.build.version.security_patch=2026-11-05\n"
                "ro.product.system.device=m3qxxx\n"
                "ro.product.system.model=SM-S948B\n"
                "ro.system.build.fingerprint=samsung/m3qxxx/qssi_64:17/BUILD:user/release-keys\n"
            )
            data=self.run_engine(root,td)
            stage={x["stage"]:x for x in data["stages"]}["6-property-consistency"]
            self.assertEqual("audit",stage["status"])
            self.assertEqual([],stage["details"]["missing_global_properties"])
            self.assertIn("ro.product.device",stage["details"]["namespaced_only_properties"])
            self.assertIn("ro.vndk.version",stage["details"]["vendor_scope_expected_not_present_in_system_image"])

    def test_samsung_multi_root_xml_is_separated_from_real_xml_errors(self):
        with tempfile.TemporaryDirectory() as td:
            root=pathlib.Path(td); etc=root/"system"/"etc"; (etc/"default-permissions").mkdir(parents=True)
            (etc/"valid.xml").write_text("<root><item/></root>")
            (etc/"ADP.xml").write_text("<record/><record/>")
            (etc/"other.xml").write_text("<a/><b/>")
            (etc/"PAICheck.xml").write_text("")
            (etc/"default-permissions"/"default-permissions-com.samsung.android.simagent.xml").write_text(
                '<permissions>\n<exception package="com.samsung.android.simagent">\n'
            )
            data=self.run_engine(root,td)
            stage={x["stage"]:x for x in data["stages"]}["20-xml-wellformedness"]
            self.assertEqual("needs-review",stage["status"])
            self.assertEqual(2,stage["details"]["invalid_count"])
            self.assertEqual(1,stage["details"]["multi_root_or_fragment_count"])
            self.assertEqual(1,stage["details"]["empty_placeholder_count"])

if __name__=="__main__": unittest.main()
