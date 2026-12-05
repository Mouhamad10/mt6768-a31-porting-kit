import importlib.util
import pathlib
import struct
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("bpf_system_audit", ROOT / "tools/bpf_system_audit.py")
MOD = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MOD)


class BpfSystemAuditTests(unittest.TestCase):
    def test_parse_enum_with_implicit_and_explicit_values(self):
        header = """
        enum bpf_map_type {
            BPF_MAP_TYPE_UNSPEC,
            BPF_MAP_TYPE_HASH,
            BPF_MAP_TYPE_ARRAY = 2,
            BPF_MAP_TYPE_RINGBUF = 27,
        };
        """
        self.assertEqual(MOD.parse_enum(header, "bpf_map_type"), {
            "BPF_MAP_TYPE_UNSPEC": 0,
            "BPF_MAP_TYPE_HASH": 1,
            "BPF_MAP_TYPE_ARRAY": 2,
            "BPF_MAP_TYPE_RINGBUF": 27,
        })

    def test_parse_helper_ids_from_mapper(self):
        header = """
        #define __BPF_FUNC_MAPPER(FN) \
            FN(unspec), \
            FN(map_lookup_elem), \
            FN(map_update_elem), \
            FN(ktime_get_ns)
        """
        self.assertEqual(MOD.parse_helper_ids(header), {
            0: "unspec", 1: "map_lookup_elem", 2: "map_update_elem", 3: "ktime_get_ns"
        })

    def test_classify_android_network_program_sections(self):
        self.assertEqual(MOD.classify_program_section("sched_cls/ingress"),
                         ("BPF_PROG_TYPE_SCHED_CLS", None))
        self.assertEqual(MOD.classify_program_section("cgroup/connect4"),
                         ("BPF_PROG_TYPE_CGROUP_SOCK_ADDR", "BPF_CGROUP_INET4_CONNECT"))
        self.assertEqual(MOD.classify_program_section("xdp"), ("BPF_PROG_TYPE_XDP", None))
        self.assertEqual(MOD.classify_program_section(".BTF"), (None, None))

    def test_classify_android_legacy_and_modern_section_aliases(self):
        cases = {
            "schedcls/ingress": ("BPF_PROG_TYPE_SCHED_CLS", None),
            "schedcls/egress": ("BPF_PROG_TYPE_SCHED_CLS", None),
            "skfilter/ingress": ("BPF_PROG_TYPE_SOCKET_FILTER", None),
            "raw_tp/sched_switch": ("BPF_PROG_TYPE_RAW_TRACEPOINT", None),
            "tp_btf/sched_switch": ("BPF_PROG_TYPE_TRACING", "BPF_TRACE_RAW_TP"),
            "iter/dmabuf": ("BPF_PROG_TYPE_TRACING", "BPF_TRACE_ITER"),
            "connect4/create": ("BPF_PROG_TYPE_CGROUP_SOCK_ADDR", "BPF_CGROUP_INET4_CONNECT"),
            "sendmsg6/create": ("BPF_PROG_TYPE_CGROUP_SOCK_ADDR", "BPF_CGROUP_UDP6_SENDMSG"),
            "recvmsg4/translate": ("BPF_PROG_TYPE_CGROUP_SOCK_ADDR", "BPF_CGROUP_UDP4_RECVMSG"),
            "fuse/media": ("BPF_PROG_TYPE_FUSE", None),
            "syscall": ("BPF_PROG_TYPE_SYSCALL", None),
            "tp/lock/contention": ("BPF_PROG_TYPE_TRACEPOINT", None),
        }
        for section, expected in cases.items():
            with self.subTest(section=section):
                self.assertEqual(MOD.classify_program_section(section), expected)

    def test_parse_btf_maps_binary_without_bpftool(self):
        strings=b"\0map_one\0bpf_map_def\0type\0"
        name_map=strings.index(b"map_one")
        name_struct=strings.index(b"bpf_map_def")
        name_member=strings.index(b"type")
        def rec(name,kind,vlen,size_type,extra=b""):
            return struct.pack("<III",name,(kind<<24)|vlen,size_type)+extra
        types=b""
        types+=rec(0,1,0,4,struct.pack("<I",32))
        types+=rec(0,3,0,0,struct.pack("<III",1,1,1))
        types+=rec(0,2,0,2)
        types+=rec(name_struct,4,1,8,struct.pack("<III",name_member,3,0))
        types+=rec(name_map,14,0,4,struct.pack("<I",1))
        header=struct.pack("<HBBIIIII",0xEB9F,1,0,24,0,len(types),len(types),len(strings))
        raw=header+types+strings
        parsed=MOD.parse_btf_maps_binary(raw,{"BPF_MAP_TYPE_HASH":1})
        self.assertEqual(parsed,[{"name":"map_one","map_type_id":1,"map_type":"BPF_MAP_TYPE_HASH"}])

    def test_parse_btf_maps_binary_rejects_truncated_input(self):
        self.assertEqual(MOD.parse_btf_maps_binary(b"short",{"BPF_MAP_TYPE_HASH":1}),[])

    def test_classify_netbpfload_program_sections(self):
        cases = {
            "bind4/foo": ("BPF_PROG_TYPE_CGROUP_SOCK_ADDR","BPF_CGROUP_INET4_BIND"),
            "cgroupskb/foo": ("BPF_PROG_TYPE_CGROUP_SKB",None),
            "cgroupsockcreate/foo": ("BPF_PROG_TYPE_CGROUP_SOCK","BPF_CGROUP_INET_SOCK_CREATE"),
            "cgroupsockrelease/foo": ("BPF_PROG_TYPE_CGROUP_SOCK","BPF_CGROUP_INET_SOCK_RELEASE"),
            "egress/foo": ("BPF_PROG_TYPE_CGROUP_SKB","BPF_CGROUP_INET_EGRESS"),
            "getsockopt/foo": ("BPF_PROG_TYPE_CGROUP_SOCKOPT","BPF_CGROUP_GETSOCKOPT"),
            "postbind6/foo": ("BPF_PROG_TYPE_CGROUP_SOCK","BPF_CGROUP_INET6_POST_BIND"),
            "schedact/foo": ("BPF_PROG_TYPE_SCHED_ACT",None),
            "setsockopt/foo": ("BPF_PROG_TYPE_CGROUP_SOCKOPT","BPF_CGROUP_SETSOCKOPT"),
            "sysctl": ("BPF_PROG_TYPE_CGROUP_SYSCTL","BPF_CGROUP_SYSCTL"),
            "xdp/foo": ("BPF_PROG_TYPE_XDP",None),
        }
        for section, expected in cases.items():
            with self.subTest(section=section):
                self.assertEqual(MOD.classify_program_section(section), expected)

    def test_modern_android_map_metadata_is_not_parsed_as_legacy_maps(self):
        status, defs = MOD.classify_object_map_metadata(True, b"legacy-sized", [], {"BPF_MAP_TYPE_HASH": 1})
        self.assertEqual(status, "modern_android_maps_unparsed")
        self.assertEqual(defs, [])
        legacy = struct.pack("<IIIIIIII", 1, 4, 8, 256, 0, 0, 0, 0)
        legacy += struct.pack("<IIII", 42, 0x10000, 0x05040000, 0x06000000)
        legacy += b"fs_bpf_tethering\0".ljust(32, b"\0")
        legacy += b"tethering/\0".ljust(32, b"\0")
        legacy += bytes([1, 0, 0, 0]) + struct.pack("<I", 0)
        status, defs = MOD.classify_object_map_metadata(False, legacy, ["map_one"], {"BPF_MAP_TYPE_HASH": 1})
        self.assertEqual(status, "parsed")
        self.assertEqual(defs[0]["map_type"], "BPF_MAP_TYPE_HASH")

    def test_modern_android_metadata_is_not_misreported_as_missing(self):
        self.assertEqual(MOD.classify_object_loader_metadata(None, None, True, True),
                         "modern_android_metadata_unparsed")
        self.assertEqual(MOD.classify_object_loader_metadata(None, None, True, False),
                         "modern_android_metadata_unparsed")
        self.assertEqual(MOD.classify_object_loader_metadata(42, 0x10000, True, True), "parsed")
        self.assertEqual(MOD.classify_object_loader_metadata(None, None, False, False),
                         "missing_global_loader_version")

    def test_parse_loader_version_section(self):
        self.assertEqual(MOD.parse_loader_version_section(struct.pack("<I",47)),47)
        self.assertIsNone(MOD.parse_loader_version_section(None))
        self.assertIsNone(MOD.parse_loader_version_section(b"bad"))

    def test_parse_current_netbpfload_map_definitions(self):
        raw=struct.pack("<IIIIIIII",1,4,8,256,0,0,0,0)
        raw+=struct.pack("<IIII",42,0x10000,0x05040000,0x06000000)
        raw+=b"fs_bpf_tethering\0".ljust(32,b"\0")
        raw+=b"tethering/\0".ljust(32,b"\0")
        raw+=bytes([1,0,0,0])+struct.pack("<I",0)
        status,defs=MOD.parse_bpf_map_defs(raw,["map_one"],{"BPF_MAP_TYPE_HASH":1},target_kver=0x050400BA)
        self.assertEqual(status,"parsed")
        self.assertEqual(defs[0]["map_type"],"BPF_MAP_TYPE_HASH")
        self.assertTrue(defs[0]["active_for_target_kernel_loader"])
        self.assertTrue(defs[0]["shared"])
        self.assertEqual(defs[0]["min_kver_text"],"5.4.0")

    def test_parse_netbpfload_map_definitions_respects_kernel_range(self):
        raw=struct.pack("<IIIIIIII",999,4,8,256,0,0,0,0)
        raw+=struct.pack("<IIII",42,0x10000,0x05060000,0x06000000)
        raw+=b"".ljust(32,b"\0")+b"".ljust(32,b"\0")
        raw+=bytes([0,0,0,0])+struct.pack("<I",0)
        status,defs=MOD.parse_bpf_map_defs(raw,["future_map"],{"BPF_MAP_TYPE_HASH":1},target_kver=0x050400BA)
        self.assertEqual(status,"parsed")
        self.assertFalse(defs[0]["active_for_target_kernel_loader"])
        self.assertEqual(defs[0]["map_type"],"UNKNOWN")
        self.assertIn("kernel_below_min",defs[0]["skip_reasons"])

    def test_parse_current_netbpfload_program_definitions(self):
        raw=struct.pack("<IIII",0,0,0x05040000,0x06000000)+bytes([1,0x00,0,0])
        raw+=struct.pack("<II",42,0x10000)+b"fs_bpf_tethering\0".ljust(32,b"\0")
        raw+=b"tethering/\0".ljust(32,b"\0")
        status,defs=MOD.parse_bpf_prog_defs(raw,["foo_def"],[{"section":"connect4/foo","program_type":"BPF_PROG_TYPE_CGROUP_SOCK_ADDR","attach_type":"BPF_CGROUP_INET4_CONNECT"}],target_kver=0x050400BA)
        self.assertEqual(status,"parsed")
        self.assertTrue(defs[0]["active_for_target_kernel_loader"])
        self.assertTrue(defs[0]["optional"])
        self.assertFalse(defs[0]["ignore_on_aarch64"])
        self.assertEqual(defs[0]["section"],"connect4/foo")
        self.assertEqual(defs[0]["min_kver_text"],"5.4.0")

    def test_parse_netbpfload_program_definitions_respects_arch_ignore_flag(self):
        raw=struct.pack("<IIII",0,0,0x05040000,0x06000000)+bytes([0,0x10,0,0])
        raw+=struct.pack("<II",42,0x10000)+b"".ljust(32,b"\0")+b"".ljust(32,b"\0")
        status,defs=MOD.parse_bpf_prog_defs(raw,["foo_def"],[{"section":"connect4/foo","program_type":"BPF_PROG_TYPE_CGROUP_SOCK_ADDR","attach_type":"BPF_CGROUP_INET4_CONNECT"}])
        self.assertEqual(status,"parsed")
        self.assertTrue(defs[0]["ignore_on_aarch64"])
        self.assertFalse(defs[0]["active_for_target_kernel_loader"])
        self.assertIn("ignored_on_aarch64",defs[0]["skip_reasons"])

    def test_parse_netbpfload_program_definitions_rejects_wrong_record_size(self):
        self.assertEqual(MOD.parse_bpf_prog_defs(b"short",[],[])[0],"invalid_progs_record_size")

    def test_unknown_program_section_is_not_misclassified(self):
        self.assertEqual(MOD.classify_program_section("vendor_custom/unknown"), (None, None))

    def test_parse_kernel_version_from_a31_makefile(self):
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            (root / "Makefile").write_text("VERSION = 4\nPATCHLEVEL = 14\nSUBLEVEL = 186\n")
            encoded = MOD.parse_kernel_version_from_makefile(root)
            self.assertEqual(encoded, 0x040E00BA)
            self.assertEqual(MOD.format_kver(encoded), "4.14.186")

    def test_android_17_bpf_kernel_policy_rejects_a31_414(self):
        policy = MOD.android_bpf_kernel_policy(37, 0x040E00BA)
        self.assertEqual(policy["status"], "UNSUPPORTED_KERNEL_VERSION")
        self.assertEqual(policy["target_kernel_version"], "4.14.186")
        self.assertIn("Linux 5.4", policy["reason"])

    def test_android_vplus_bpf_policy_checks_lts_patch_floor(self):
        self.assertEqual(MOD.android_bpf_kernel_policy(37, 0x050400B9)["status"],
                         "UNSUPPORTED_KERNEL_VERSION")
        self.assertEqual(MOD.android_bpf_kernel_policy(37, 0x050400BA)["status"],
                         "AOSP_VPLUS_LTS_POLICY_PASS")
        self.assertEqual(MOD.android_bpf_kernel_policy(37, 0x050400BA)["target_kernel_version"],
                         "5.4.186")

    def test_parse_android_sdk_from_system_build_prop(self):
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            (root / "system").mkdir()
            (root / "system/build.prop").write_text("ro.build.version.sdk=37\\n")
            self.assertEqual(MOD.parse_android_sdk(root), 37)

    def test_parse_kernel_config_distinguishes_enabled_disabled_and_unknown(self):
        with tempfile.TemporaryDirectory() as td:
            cfg=pathlib.Path(td)/".config"
            cfg.write_text("CONFIG_BPF_SYSCALL=y\n# CONFIG_KPROBES is not set\n")
            parsed=MOD.parse_kernel_config(cfg)
            self.assertEqual(parsed["CONFIG_BPF_SYSCALL"],"y")
            self.assertEqual(parsed["CONFIG_KPROBES"],"n")
            self.assertNotIn("CONFIG_DEBUG_INFO_BTF",parsed)

    def test_parse_alu32_jmp32_and_helper_calls(self):
        disassembly = """
        0000000000000000 <prog>:
           0: w1 += 1
           1: if w0 == 0x0 goto +2
           2: call 1
           3: call 0x2
           4: exit
        """
        self.assertEqual(MOD.parse_objdump(disassembly), {
            "helper_ids": [1, 2], "uses_jmp32": True, "uses_alu32": True
        })

    def test_collect_helper_proto_symbols_and_references(self):
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            (root / "kernel/bpf").mkdir(parents=True)
            (root / "net/core").mkdir(parents=True)
            (root / "kernel/bpf/helpers.c").write_text(
                "const struct bpf_func_proto bpf_map_lookup_elem_proto = { };\n"
            )
            (root / "net/core/filter.c").write_text(
                "static const struct bpf_func_proto bpf_skb_load_bytes_proto = { };\n"
                "return &bpf_skb_load_bytes_proto;\n"
            )
            self.assertEqual(MOD.collect_helper_proto_symbols(root), [
                "bpf_map_lookup_elem_proto", "bpf_skb_load_bytes_proto"
            ])
            self.assertEqual(MOD.collect_helper_proto_references(root), [
                "bpf_skb_load_bytes_proto"
            ])

    def test_helper_proto_status_detects_missing_implementation_not_missing_uapi_id(self):
        names = {1: "map_lookup_elem", 2: "skb_load_bytes", 3: "get_socket_cookie"}
        available = {
            "bpf_map_lookup_elem_proto",
            "bpf_get_socket_cookie_sock_addr_proto",
        }
        references = {"bpf_map_lookup_elem_proto"}
        records, missing = MOD.helper_proto_status([1, 2, 3], names, available, references)
        self.assertEqual([x["id"] for x in missing], [2])
        self.assertEqual(records[0]["present_symbols"], ["bpf_map_lookup_elem_proto"])
        self.assertEqual(records[2]["present_symbols"], ["bpf_get_socket_cookie_sock_addr_proto"])

    def test_btf_map_type_resolution(self):
        btf = """
        [1] INT 'int' size=4 bits_offset=0 nr_bits=32 encoding=SIGNED
        [2] ARRAY '(anon)' type_id=1 index_type_id=3 nr_elems=27
        [3] PTR '(anon)' type_id=2
        [4] STRUCT 'map_def' size=8 vlen=1
            [1] 'type' type_id=3 bits_offset=0
        [5] VAR 'events' type_id=4 linkage=global
        """
        self.assertEqual(MOD.parse_btf_maps(btf, {"BPF_MAP_TYPE_RINGBUF": 27}), [
            {"name": "events", "map_type_id": 27, "map_type": "BPF_MAP_TYPE_RINGBUF"}
        ])


if __name__ == "__main__":
    unittest.main()
