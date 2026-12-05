import importlib.util
import pathlib
import tempfile
import unittest
from unittest import mock

P = pathlib.Path(__file__).resolve().parents[1] / "tools/hal_elf_linker_audit.py"
spec = importlib.util.spec_from_file_location("hal_audit", P)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)


class HalElfLinkerAuditTests(unittest.TestCase):
    def record(self, partition, path, soname, needed, machine="AArch64", cls="ELF64"):
        return {"partition": partition, "path": path, "soname": soname, "needed": needed,
                "machine": machine, "elf_class": cls, "endianness": "2's complement, little endian",
                "sha256": "test"}

    def tree(self, root, elf=None, linker=None, hals=None, services=None):
        return {"root": str(root), "elf": elf or [], "linker_configs": linker or [],
                "vintf_hals": hals or [], "init_services": services or []}

    def test_dependency_provider_from_vendor_is_candidate_not_runtime_proof(self):
        system = self.tree("system", [self.record("system", "lib64/libcamera.so",
                                                  "libcamera.so", ["libvendorcam.so"])])
        vendor = self.tree("vendor", [self.record("vendor", "lib64/libvendorcam.so",
                                                  "libvendorcam.so", [])])
        report = mod.build_report(system, vendor, [], vendor_identity="SM-A315G/A315GXXU5DXJ1",
                                  vendor_role="comparison-only")
        self.assertFalse(report["vendor_tree_is_target_match"])
        self.assertEqual("comparison-only", report["vendor_tree_role"])
        self.assertEqual("SM-A315G/A315GXXU5DXJ1", report["vendor_tree_identity"])
        edge = report["dependency_edges"][0]
        self.assertEqual("provider_candidate_found", edge["status"])
        self.assertEqual("vendor", edge["providers"][0]["partition"])
        self.assertEqual("NOT ASSESSED", report["runtime_compatibility"])

    def test_abi_mismatch_is_explicit(self):
        system = self.tree("system", [self.record("system", "lib/libx.so", "libx.so",
                                                  ["libdep.so"], "AArch64", "ELF64")])
        vendor = self.tree("vendor", [self.record("vendor", "lib/libdep.so", "libdep.so",
                                                  [], "ARM", "ELF32")])
        edge = mod.build_report(system, vendor, [])["dependency_edges"][0]
        self.assertEqual("abi_mismatch_candidate", edge["status"])
        self.assertIn("machine", edge["providers"][0]["abi_differences"])


    def test_internal_symlink_alias_resolves_dt_needed(self):
        system = self.tree("system", [self.record("system", "lib64/libcamera.so",
                                                  "libcamera.so", ["libvendorcam.so"])])
        provider = self.record("vendor", "lib64/libvendorcam.so.1", "libvendorcam.so.1", [])
        provider["symlink_aliases"] = ["lib64/libvendorcam.so"]
        vendor = self.tree("vendor", [provider])
        edge = mod.build_report(system, vendor, [])["dependency_edges"][0]
        self.assertEqual("provider_candidate_found", edge["status"])
        self.assertEqual("lib64/libvendorcam.so.1", edge["providers"][0]["path"])

    def test_missing_vendor_is_not_reported_as_missing_device_library(self):
        system = self.tree("system", [self.record("system", "lib64/libx.so", "libx.so",
                                                  ["vendor-only.so"])])
        edge = mod.build_report(system, None, [])["dependency_edges"][0]
        self.assertEqual("not_assessed_without_vendor_tree", edge["status"])

    def test_linker_vintf_and_init_evidence_parsed(self):
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            (root/"system/etc").mkdir(parents=True)
            (root/"system/etc/ld.config.txt").write_text(
                "[system]\n"
                "namespace.default.search.paths = /system/lib64\n"
                "namespace.default.links = vendor\n"
                "namespace.default.link.vendor.shared_libs = libvendor.so\n")
            (root/"vendor/etc/vintf").mkdir(parents=True)
            (root/"vendor/etc/vintf/manifest.xml").write_text(
                '<manifest><hal><name>android.hardware.camera</name><transport>hwbinder</transport>'
                '<version>3.5</version><interface><name>ICameraProvider</name>'
                '<instance>legacy/0</instance></interface></hal></manifest>')
            (root/"vendor/etc/init").mkdir(parents=True)
            (root/"vendor/etc/init/camera.rc").write_text(
                'service vendor.camera-provider-2-4 /vendor/bin/hw/android.hardware.camera.provider@2.4-service\n')
            errors = []
            linker = mod.parse_linker_configs(root, "vendor", errors)
            hals = mod.parse_vintf(root, "vendor", errors)
            services = mod.parse_init_services(root, "vendor", errors)
            self.assertEqual("/system/lib64", linker[0]["namespace_properties"]
                             ["namespace.default.search.paths"][0]["value"])
            self.assertEqual("system", linker[0]["namespace_properties"]
                             ["namespace.default.search.paths"][0]["section"])
            self.assertEqual("android.hardware.camera", hals[0]["name"])
            self.assertEqual("legacy/0", hals[0]["interfaces"][0]["instances"][0])
            self.assertEqual("vendor.camera-provider-2-4", services[0]["name"])
            self.assertEqual([], errors)


    def test_linker_json_and_vendor_service_executable_path(self):
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            (root/"etc").mkdir()
            (root/"etc/linker.config.json").write_text(
                '{"namespace":{"default":{"search":{"paths":["/vendor/lib64"]}}}}')
            errors = []
            rows = mod.parse_linker_configs(root, "vendor", errors)
            self.assertTrue(any("namespace" in key for key in rows[0]["namespace_properties"]))
            self.assertTrue(any("/vendor/lib64" in row["value"]
                                for values in rows[0]["namespace_properties"].values()
                                for row in values))
            self.assertEqual([], errors)
        vendor = self.tree("vendor",
            [self.record("vendor", "bin/hw/camera-service", "camera-service", [])],
            services=[{"partition":"vendor","file":"etc/init/camera.rc","line":1,
                       "name":"camera","executable":"/vendor/bin/hw/camera-service"}])
        report = mod.build_report(self.tree("system"), vendor, [])
        self.assertEqual("ELF_inventory_match", report["init_services"][0]["binary_status"])


    def test_namespaced_vintf_manifest_is_parsed(self):
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            (root/"etc/vintf").mkdir(parents=True)
            (root/"etc/vintf/manifest.xml").write_text(
                '<manifest xmlns="urn:android"><hal format="aidl">'
                '<name>android.hardware.foo</name><transport>inet</transport>'
                '<version>1</version><interface><name>IFoo</name>'
                '<instance>default</instance></interface></hal></manifest>')
            errors = []
            rows = mod.parse_vintf(root, "vendor", errors)
            self.assertEqual("android.hardware.foo", rows[0]["name"])
            self.assertEqual("default", rows[0]["interfaces"][0]["instances"][0])
            self.assertEqual([], errors)


    def test_apex_payload_elf_provider_is_included(self):
        with tempfile.TemporaryDirectory() as td:
            root=pathlib.Path(td); (root/"system/apex").mkdir(parents=True)
            apex=root/"system/apex/com.android.test.apex"
            import zipfile
            with zipfile.ZipFile(apex,"w") as z:
                z.writestr("apex_payload.img",b"fake-ext4-payload")
            fake_tree=self.tree("/tmp/apex-mount",
                [self.record("apex:com.android.test.apex","lib64/libapexdep.so","libapexdep.so",[])])
            with mock.patch.object(mod.subprocess,"run",return_value=mod.subprocess.CompletedProcess([],0,"","")) as run:
                with mock.patch.object(mod,"scan_tree",return_value=fake_tree):
                    errors=[]
                    rows=mod.scan_apex_payloads(root,errors)
            self.assertEqual(1,len(rows))
            self.assertEqual([],errors)
            self.assertEqual(2,run.call_count)
            system=self.tree(root,[self.record("system","bin/consumer","consumer",["libapexdep.so"])])
            report=mod.build_report(system,None,[],rows)
            edge=report["dependency_edges"][0]
            self.assertEqual("provider_candidate_found",edge["status"])
            self.assertEqual("apex:com.android.test.apex",edge["providers"][0]["partition"])
            self.assertEqual(1,report["apex_payload_count"])

    def test_apex_without_payload_is_reported_without_crash(self):
        with tempfile.TemporaryDirectory() as td:
            root=pathlib.Path(td); (root/"system/apex").mkdir(parents=True)
            (root/"system/apex/bad.apex").write_bytes(b"not-zip")
            errors=[]
            self.assertEqual([],mod.scan_apex_payloads(root,errors))
            self.assertEqual(1,len(errors))

    def test_malformed_vintf_is_reported_not_crashed(self):
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            (root/"etc/vintf").mkdir(parents=True)
            (root/"etc/vintf/manifest.xml").write_text("<manifest>")
            errors = []
            self.assertEqual([], mod.parse_vintf(root, "vendor", errors))
            self.assertEqual(1, len(errors))


if __name__ == "__main__":
    unittest.main()
