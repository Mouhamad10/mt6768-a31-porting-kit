#!/usr/bin/env python3
"""Inventory Android BPF ELF objects and compare their requirements with kernel UAPI/JIT sources.

Read-only with respect to the system tree. APEX payloads are extracted into a separate
work directory solely for inspection. Unknown metadata is reported as unknown, never as
proof of compatibility.
"""
from __future__ import annotations
import argparse
import hashlib
import json
import re
import shutil
import subprocess
import tempfile
import struct
import zipfile
from pathlib import Path

MAX_APEX_PAYLOAD = 2 * 1024 * 1024 * 1024
APEX_RE = re.compile(r"(tethering|networkstack|resolv|connectivity|ipsec|wifi)", re.I)
NON_PROGRAM_SECTIONS = {
    ".text", ".maps", ".BTF", ".BTF.ext", ".rodata", ".data", ".bss",
    ".strtab", ".symtab", ".shstrtab", ".debug_info", ".debug_abbrev",
    ".debug_line", ".debug_str", ".note.GNU-stack",
}


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def run_cmd(args: list[str], timeout: int = 90) -> tuple[int, str, str]:
    try:
        p = subprocess.run(args, capture_output=True, text=True, timeout=timeout)
        return p.returncode, p.stdout, p.stderr
    except (OSError, subprocess.TimeoutExpired) as exc:
        return 127, "", str(exc)


def parse_enum(header: str, enum_name: str) -> dict[str, int]:
    m = re.search(r"enum\s+" + re.escape(enum_name) + r"\s*\{(.*?)\};", header, re.S)
    if not m:
        return {}
    body = re.sub(r"/\*.*?\*/|//[^\n]*", "", m.group(1), flags=re.S)
    result: dict[str, int] = {}
    value = -1
    for item in body.split(","):
        item = item.strip()
        if not item:
            continue
        item = re.sub(r"\s+", " ", item)
        name, sep, expr = item.partition("=")
        name = name.strip()
        if not re.fullmatch(r"[A-Za-z_]\w*", name):
            continue
        if sep:
            expr = expr.strip()
            try:
                value = int(expr, 0)
            except ValueError:
                continue
        else:
            value += 1
        result[name] = value
    return result


def parse_helper_ids(header: str) -> dict[int, str]:
    marker = re.search(r"#define\s+__BPF_FUNC_MAPPER\(FN\)(.*?)(?=\n\s*\n|\n\s*#define|$)", header, re.S)
    if not marker:
        return {}
    names = re.findall(r"FN\((\w+)\)", marker.group(1))
    return {idx: name for idx, name in enumerate(names)}

def collect_helper_proto_symbols(source: Path) -> list[str]:
    """Return helper-prototype symbols that have actual C definitions."""
    pattern = re.compile(
        r"\b(?:static\s+)?const\s+struct\s+bpf_func_proto\s+"
        r"(bpf_[A-Za-z0-9_]+_proto)\s*=\s*\{"
    )
    found = set()
    for root_name in ("kernel", "net", "drivers"):
        root = source / root_name
        if not root.is_dir():
            continue
        for path in root.rglob("*.c"):
            try:
                text = path.read_text(errors="replace")
            except OSError:
                continue
            found.update(pattern.findall(text))
    return sorted(found)


def collect_helper_proto_references(source: Path) -> list[str]:
    """Return helper-prototype symbols referenced by kernel C source."""
    pattern = re.compile(r"&\s*(bpf_[A-Za-z0-9_]+_proto)\b")
    found = set()
    for root_name in ("kernel", "net", "drivers"):
        root = source / root_name
        if not root.is_dir():
            continue
        for path in root.rglob("*.c"):
            try:
                text = path.read_text(errors="replace")
            except OSError:
                continue
            found.update(pattern.findall(text))
    return sorted(found)


def helper_proto_candidates(helper_name: str) -> list[str]:
    """Map UAPI helper names to their kernel prototype symbol(s)."""
    variants = {
        "get_socket_cookie": [
            "bpf_get_socket_cookie_proto",
            "bpf_get_socket_cookie_sock_addr_proto",
            "bpf_get_socket_cookie_sock_ops_proto",
        ],
        "sk_lookup_tcp": [
            "bpf_skc_lookup_tcp_proto",
            "bpf_sock_addr_skc_lookup_tcp_proto",
            "bpf_sock_ops_skc_lookup_tcp_proto",
            "bpf_xdp_skc_lookup_tcp_proto",
        ],
    }
    return variants.get(helper_name, [f"bpf_{helper_name}_proto"])


def helper_proto_status(required_ids, helper_names, available, references):
    """Report required helper prototypes; UAPI IDs alone do not prove support."""
    records = []
    missing = []
    for helper_id in sorted(required_ids):
        helper_name = helper_names.get(helper_id)
        if not helper_name or helper_name == "unspec":
            continue
        candidates = helper_proto_candidates(helper_name)
        present = [symbol for symbol in candidates if symbol in available]
        registered = [symbol for symbol in candidates if symbol in references]
        row = {
            "id": helper_id,
            "name": helper_name,
            "candidate_symbols": candidates,
            "present_symbols": present,
            "referenced_symbols": registered,
        }
        records.append(row)
        if not present:
            missing.append(row)
    return records, missing



def classify_program_section(section: str) -> tuple[str | None, str | None]:
    s = section.lower().lstrip(".")
    # Android and libbpf use several historical section aliases. Keep this table
    # explicit: silently ignoring an unknown prefix would under-report kernel needs.
    rules = [
        (r"^(sched_cls|schedcls|classifier|tc)(?:/|$)", "BPF_PROG_TYPE_SCHED_CLS", None),
        (r"^(sched_act|action)(?:/|$)", "BPF_PROG_TYPE_SCHED_ACT", None),
        (r"^bind4/", "BPF_PROG_TYPE_CGROUP_SOCK_ADDR", "BPF_CGROUP_INET4_BIND"),
        (r"^bind6/", "BPF_PROG_TYPE_CGROUP_SOCK_ADDR", "BPF_CGROUP_INET6_BIND"),
        (r"^cgroupskb/", "BPF_PROG_TYPE_CGROUP_SKB", None),
        (r"^cgroupsock/", "BPF_PROG_TYPE_CGROUP_SOCK", None),
        (r"^cgroupsockcreate/", "BPF_PROG_TYPE_CGROUP_SOCK", "BPF_CGROUP_INET_SOCK_CREATE"),
        (r"^cgroupsockrelease/", "BPF_PROG_TYPE_CGROUP_SOCK", "BPF_CGROUP_INET_SOCK_RELEASE"),
        (r"^egress/", "BPF_PROG_TYPE_CGROUP_SKB", "BPF_CGROUP_INET_EGRESS"),
        (r"^getsockopt/", "BPF_PROG_TYPE_CGROUP_SOCKOPT", "BPF_CGROUP_GETSOCKOPT"),
        (r"^ingress/", "BPF_PROG_TYPE_CGROUP_SKB", "BPF_CGROUP_INET_INGRESS"),
        (r"^postbind4/", "BPF_PROG_TYPE_CGROUP_SOCK", "BPF_CGROUP_INET4_POST_BIND"),
        (r"^postbind6/", "BPF_PROG_TYPE_CGROUP_SOCK", "BPF_CGROUP_INET6_POST_BIND"),
        (r"^schedact/", "BPF_PROG_TYPE_SCHED_ACT", None),
        (r"^setsockopt/", "BPF_PROG_TYPE_CGROUP_SOCKOPT", "BPF_CGROUP_SETSOCKOPT"),
        (r"^sysctl$", "BPF_PROG_TYPE_CGROUP_SYSCTL", "BPF_CGROUP_SYSCTL"),
        (r"^xdp(?:/|$)", "BPF_PROG_TYPE_XDP", None),
        (r"^(socket|skfilter)(?:/|$)", "BPF_PROG_TYPE_SOCKET_FILTER", None),
        (r"^cgroup_skb/(ingress|egress)", "BPF_PROG_TYPE_CGROUP_SKB", None),
        (r"^cgroup/connect4", "BPF_PROG_TYPE_CGROUP_SOCK_ADDR", "BPF_CGROUP_INET4_CONNECT"),
        (r"^cgroup/connect6", "BPF_PROG_TYPE_CGROUP_SOCK_ADDR", "BPF_CGROUP_INET6_CONNECT"),
        (r"^cgroup/sendmsg4", "BPF_PROG_TYPE_CGROUP_SOCK_ADDR", "BPF_CGROUP_UDP4_SENDMSG"),
        (r"^cgroup/sendmsg6", "BPF_PROG_TYPE_CGROUP_SOCK_ADDR", "BPF_CGROUP_UDP6_SENDMSG"),
        (r"^cgroup/recvmsg4", "BPF_PROG_TYPE_CGROUP_SOCK_ADDR", "BPF_CGROUP_UDP4_RECVMSG"),
        (r"^cgroup/recvmsg6", "BPF_PROG_TYPE_CGROUP_SOCK_ADDR", "BPF_CGROUP_UDP6_RECVMSG"),
        (r"^cgroup/bind4", "BPF_PROG_TYPE_CGROUP_SOCK_ADDR", "BPF_CGROUP_INET4_BIND"),
        (r"^cgroup/bind6", "BPF_PROG_TYPE_CGROUP_SOCK_ADDR", "BPF_CGROUP_INET6_BIND"),
        (r"^cgroup/sock_create", "BPF_PROG_TYPE_CGROUP_SOCK", "BPF_CGROUP_INET_SOCK_CREATE"),
        (r"^cgroup/sock_ops", "BPF_PROG_TYPE_SOCK_OPS", "BPF_CGROUP_SOCK_OPS"),
        (r"^sockops(?:/|$)", "BPF_PROG_TYPE_SOCK_OPS", "BPF_CGROUP_SOCK_OPS"),
        (r"^connect4(?:/|$)", "BPF_PROG_TYPE_CGROUP_SOCK_ADDR", "BPF_CGROUP_INET4_CONNECT"),
        (r"^connect6(?:/|$)", "BPF_PROG_TYPE_CGROUP_SOCK_ADDR", "BPF_CGROUP_INET6_CONNECT"),
        (r"^sendmsg4(?:/|$)", "BPF_PROG_TYPE_CGROUP_SOCK_ADDR", "BPF_CGROUP_UDP4_SENDMSG"),
        (r"^sendmsg6(?:/|$)", "BPF_PROG_TYPE_CGROUP_SOCK_ADDR", "BPF_CGROUP_UDP6_SENDMSG"),
        (r"^recvmsg4(?:/|$)", "BPF_PROG_TYPE_CGROUP_SOCK_ADDR", "BPF_CGROUP_UDP4_RECVMSG"),
        (r"^recvmsg6(?:/|$)", "BPF_PROG_TYPE_CGROUP_SOCK_ADDR", "BPF_CGROUP_UDP6_RECVMSG"),
        (r"^sk_skb/stream_parser", "BPF_PROG_TYPE_SK_SKB", "BPF_SK_SKB_STREAM_PARSER"),
        (r"^sk_skb/stream_verdict", "BPF_PROG_TYPE_SK_SKB", "BPF_SK_SKB_STREAM_VERDICT"),
        (r"^sk_msg", "BPF_PROG_TYPE_SK_MSG", "BPF_SK_MSG_VERDICT"),
        (r"^(tracepoint|tp)(?:/|$)", "BPF_PROG_TYPE_TRACEPOINT", None),
        (r"^(raw_tracepoint|raw_tp)(?:/|$)", "BPF_PROG_TYPE_RAW_TRACEPOINT", None),
        (r"^tp_btf/", "BPF_PROG_TYPE_TRACING", "BPF_TRACE_RAW_TP"),
        (r"^iter/", "BPF_PROG_TYPE_TRACING", "BPF_TRACE_ITER"),
        (r"^fuse/", "BPF_PROG_TYPE_FUSE", None),
        (r"^syscall$", "BPF_PROG_TYPE_SYSCALL", None),
        (r"^kprobe(?:/|$)", "BPF_PROG_TYPE_KPROBE", None),
        (r"^perf_event(?:/|$)", "BPF_PROG_TYPE_PERF_EVENT", None),
        (r"^flow_dissector(?:/|$)", "BPF_PROG_TYPE_FLOW_DISSECTOR", "BPF_FLOW_DISSECTOR"),
        (r"^lwt_in(?:/|$)", "BPF_PROG_TYPE_LWT_IN", "BPF_LWT_IN"),
        (r"^lwt_out(?:/|$)", "BPF_PROG_TYPE_LWT_OUT", "BPF_LWT_OUT"),
        (r"^lwt_xmit(?:/|$)", "BPF_PROG_TYPE_LWT_XMIT", "BPF_LWT_XMIT"),
    ]
    for pattern, prog, attach in rules:
        if re.search(pattern, s):
            return prog, attach
    return None, None


def parse_objdump(text: str) -> dict:
    calls = set()
    for m in re.finditer(r"\bcall\s+(?:0x)?(-?(?:0x[0-9a-fA-F]+|[0-9]+))", text):
        raw = m.group(1)
        try:
            value = int(raw, 0)
        except ValueError:
            continue
        if value >= 0:
            calls.add(value)
    jmp32 = bool(re.search(r"\bif\s+w[0-9]+\b", text))
    alu32 = bool(re.search(r"(?m)^.*\bw[0-9]+\s*(?:=|\+=|-=|\*=|/=|%=|&=|\|=|\^=|<<=|>>=)", text))
    return {"helper_ids": sorted(calls), "uses_jmp32": jmp32, "uses_alu32": alu32}


def parse_btf_maps(raw: str, map_type_enum: dict[str, int]) -> list[dict]:
    types: dict[int, dict] = {}
    current = None
    for line in raw.splitlines():
        m = re.match(r"^\s*\[(\d+)\]\s+(\w+)\s+'([^']*)'(.*)", line)
        if m:
            current = int(m.group(1))
            types[current] = {"kind": m.group(2), "name": m.group(3), "raw": m.group(4), "members": []}
            continue
        if current is not None:
            mm = re.match(r"^\s+\[\d+\]\s+'([^']+)'\s+type_id=(\d+)", line)
            if mm:
                types[current]["members"].append({"name": mm.group(1), "type_id": int(mm.group(2))})
    reverse = {v: k for k, v in map_type_enum.items()}
    results = []
    for var in types.values():
        if var["kind"] != "VAR":
            continue
        mt = re.search(r"type_id=(\d+)", var["raw"])
        if not mt:
            continue
        struct = types.get(int(mt.group(1)))
        if not struct or struct["kind"] != "STRUCT":
            continue
        type_member = next((x for x in struct["members"] if x["name"] == "type"), None)
        if not type_member:
            continue
        ptr = types.get(type_member["type_id"])
        if not ptr or ptr["kind"] != "PTR":
            continue
        arr_id = re.search(r"type_id=(\d+)", ptr["raw"])
        arr = types.get(int(arr_id.group(1))) if arr_id else None
        if not arr or arr["kind"] != "ARRAY":
            continue
        nr = re.search(r"nr_elems=(\d+)", arr["raw"])
        if not nr:
            continue
        value = int(nr.group(1))
        results.append({"name": var["name"], "map_type_id": value, "map_type": reverse.get(value, "UNKNOWN")})
    return results


def parse_btf_maps_binary(raw: bytes, map_type_enum: dict[str, int]) -> list[dict]:
    """Decode BTF map declarations directly; no host-kernel bpftool dependency."""
    if len(raw) < 24:
        return []
    try:
        magic, version, _flags, hdr_len, type_off, type_len, str_off, str_len = struct.unpack_from("<HBBIIIII", raw, 0)
        if magic != 0xEB9F or version != 1 or hdr_len < 24:
            return []
        type_start, type_end = hdr_len + type_off, hdr_len + type_off + type_len
        str_start, str_end = hdr_len + str_off, hdr_len + str_off + str_len
        if type_end > len(raw) or str_end > len(raw) or str_start > str_end:
            return []
        strings = raw[str_start:str_end]
        def get_string(offset: int) -> str:
            if offset < 0 or offset >= len(strings):
                return ""
            end = strings.find(b"\0", offset)
            if end < 0:
                return ""
            return strings[offset:end].decode("utf-8", errors="replace")
        types: dict[int, dict] = {}
        pos, type_id = type_start, 1
        while pos < type_end:
            if pos + 12 > type_end:
                return []
            name_off, info, size_type = struct.unpack_from("<III", raw, pos)
            kind, vlen = (info >> 24) & 0x1F, info & 0xFFFF
            extra_pos = pos + 12
            extra_size = {
                1: 4,                 # INT
                3: 12,                # ARRAY
                4: vlen * 12,         # STRUCT
                5: vlen * 12,         # UNION
                6: vlen * 8,          # ENUM
                13: vlen * 8,         # FUNC_PROTO
                14: 4,                # VAR
                15: vlen * 12,        # DATASEC
                17: 4,                # DECL_TAG
                19: vlen * 12,        # ENUM64
            }.get(kind, 0)
            if extra_pos + extra_size > type_end:
                return []
            item = {"kind": kind, "name": get_string(name_off), "type": size_type, "members": []}
            if kind == 3:
                item["array"] = struct.unpack_from("<III", raw, extra_pos)
            elif kind in (4, 5):
                for n in range(vlen):
                    mname, mtype, moffset = struct.unpack_from("<III", raw, extra_pos + n * 12)
                    item["members"].append({"name": get_string(mname), "type": mtype, "offset": moffset})
            types[type_id] = item
            pos = extra_pos + extra_size
            type_id += 1
        def unwrap(tid: int) -> dict | None:
            seen=set()
            while tid in types and tid not in seen:
                seen.add(tid); item=types[tid]
                if item["kind"] in (8, 9, 10, 11, 18):  # typedef/const/volatile/restrict/type_tag
                    tid=item["type"]
                    continue
                return item
            return None
        reverse = {value: name for name, value in map_type_enum.items()}
        results=[]
        for var in types.values():
            if var["kind"] != 14:  # VAR
                continue
            struct_type=unwrap(var["type"])
            if not struct_type or struct_type["kind"] != 4:
                continue
            member=next((x for x in struct_type["members"] if x["name"]=="type"),None)
            if not member:
                continue
            ptr=unwrap(member["type"])
            if not ptr or ptr["kind"] != 2:  # PTR
                continue
            array=unwrap(ptr["type"])
            if not array or array["kind"] != 3:
                continue
            map_type_id=array["array"][2]
            results.append({"name":var["name"],"map_type_id":map_type_id,
                            "map_type":reverse.get(map_type_id,"UNKNOWN")})
        return results
    except (ValueError, struct.error, IndexError):
        return []


def extract_elf_section(path: Path, section: str, objcopy: str) -> bytes | None:
    with tempfile.TemporaryDirectory() as td:
        target=Path(td)/"section.bin"
        rc, _out, _err=run_cmd([objcopy,"--dump-section",f"{section}={target}",str(path)],30)
        if rc != 0 or not target.is_file():
            return None
        try:
            return target.read_bytes()
        except OSError:
            return None


def parse_loader_version_section(raw: bytes | None) -> int | None:
    if raw is None or len(raw) < 4:
        return None
    return struct.unpack_from("<I",raw,0)[0]


def classify_object_loader_metadata(loader_min: int | None, loader_max: int | None,
                                    android_progs_present: bool, android_maps_present: bool) -> str:
    if loader_min is not None and loader_max is not None:
        return "parsed"
    if android_progs_present or android_maps_present:
        return "modern_android_metadata_unparsed"
    return "missing_global_loader_version"


def classify_object_map_metadata(android_maps_present: bool, legacy_raw: bytes | None,
                                 symbols: list[str], map_type_enum: dict[str, int],
                                 target_kver: int = 0x040E00BA) -> tuple[str, list[dict]]:
    if android_maps_present:
        return "modern_android_maps_unparsed", []
    return parse_bpf_map_defs(legacy_raw, symbols, map_type_enum, target_kver=target_kver)


def parse_bpf_map_defs(raw: bytes | None, symbols: list[str],
                        map_type_enum: dict[str, int], target_kver: int = 0x040E00BA,
                        loader_version: int = 47) -> tuple[str, list[dict]]:
    """Parse the AOSP NetBpfLoad v47 bpf_map_def ABI (120 bytes)."""
    if raw is None:
        return "missing_maps_section", []
    record_size=120
    if len(raw) % record_size:
        return "invalid_maps_record_size", []
    count=len(raw)//record_size
    if count != len(symbols):
        return "maps_symbol_count_mismatch", []
    reverse={value:name for name,value in map_type_enum.items()}
    defs=[]
    for i in range(count):
        off=i*record_size
        map_type,key_size,value_size,max_entries,map_flags,zero,gid,mode=struct.unpack_from("<IIIIIIII",raw,off)
        loader_min,loader_max,min_kver,max_kver=struct.unpack_from("<IIII",raw,off+32)
        selinux=raw[off+48:off+80].split(b"\0",1)[0].decode("utf-8",errors="replace")
        pin=raw[off+80:off+112].split(b"\0",1)[0].decode("utf-8",errors="replace")
        shared=bool(raw[off+112])
        flags=raw[off+113]
        uid=struct.unpack_from("<I",raw,off+116)[0]
        active=(min_kver<=target_kver<max_kver and loader_min<=loader_version<loader_max and not(flags&0x10))
        reason=[]
        if target_kver<min_kver: reason.append("kernel_below_min")
        if target_kver>=max_kver: reason.append("kernel_at_or_above_max")
        if loader_version<loader_min: reason.append("loader_below_min")
        if loader_version>=loader_max: reason.append("loader_at_or_above_max")
        if flags&0x10: reason.append("ignored_on_aarch64")
        defs.append({
            "symbol":symbols[i],"map_type_id":map_type,"map_type":reverse.get(map_type,"UNKNOWN"),
            "key_size":key_size,"value_size":value_size,"max_entries":max_entries,
            "map_flags":map_flags,"zero":zero,"gid":gid,"mode":mode,"uid":uid,
            "bpfloader_min_ver":loader_min,"bpfloader_max_ver":loader_max,
            "min_kver":min_kver,"max_kver":max_kver,
            "min_kver_text":format_kver(min_kver),"max_kver_text":format_kver(max_kver),
            "selinux_context":selinux,"pin_subdir":pin,"shared":shared,
            "ignore_flags":flags,"ignore_on_aarch64":bool(flags&0x10),
            "active_for_target_kernel_loader":active,"skip_reasons":reason,
        })
    return "parsed",defs


def parse_bpf_prog_defs(raw: bytes | None, symbols: list[str],
                        program_sections: list[dict], target_kver: int = 0x040E00BA,
                        loader_version: int = 47) -> tuple[str, list[dict]]:
    """Parse the current AOSP NetBpfLoad v47 bpf_prog_def ABI (92 bytes)."""
    if raw is None:
        return "missing_progs_section", []
    record_size=92
    if not raw or len(raw) % record_size:
        return "invalid_progs_record_size", []
    count=len(raw)//record_size
    if len(symbols) != count:
        return "progs_symbol_count_mismatch", []
    defs=[]
    for i in range(count):
        off=i*record_size
        uid,gid,min_kver,max_kver=struct.unpack_from("<IIII",raw,off)
        optional=bool(raw[off+16])
        flags=raw[off+17]
        loader_min,loader_max=struct.unpack_from("<II",raw,off+20)
        selinux=raw[off+28:off+60].split(b"\0",1)[0].decode("utf-8",errors="replace")
        pin=raw[off+60:off+92].split(b"\0",1)[0].decode("utf-8",errors="replace")
        symbol=symbols[i]
        function=symbol[:-4] if symbol.endswith("_def") else symbol
        match=next((p for p in program_sections if p["section"].split("/")[-1]==function),None)
        active=(min_kver <= target_kver < max_kver and
                loader_min <= loader_version < loader_max and not (flags & 0x10))
        reason=[]
        if target_kver < min_kver: reason.append("kernel_below_min")
        if target_kver >= max_kver: reason.append("kernel_at_or_above_max")
        if loader_version < loader_min: reason.append("loader_below_min")
        if loader_version >= loader_max: reason.append("loader_at_or_above_max")
        if flags & 0x10: reason.append("ignored_on_aarch64")
        defs.append({
            "symbol":symbol,"function":function,
            "section":match["section"] if match else None,
            "program_type":match["program_type"] if match else None,
            "attach_type":match["attach_type"] if match else None,
            "uid":uid,"gid":gid,"min_kver":min_kver,"max_kver":max_kver,
            "min_kver_text":format_kver(min_kver),"max_kver_text":format_kver(max_kver),
            "optional":optional,"ignore_flags":flags,
            "ignore_on_aarch64":bool(flags & 0x10),
            "bpfloader_min_ver":loader_min,"bpfloader_max_ver":loader_max,
            "selinux_context":selinux,"pin_subdir":pin,
            "active_for_target_kernel_loader":active,
            "skip_reasons":reason,
        })
    if any(not d["section"] for d in defs):
        return "progs_symbol_section_mismatch", defs
    return "parsed", defs


def format_kver(value: int) -> str:
    if value in (0,0xFFFFFFFF):
        return "0" if value==0 else "INF"
    return f"{(value>>16)&0xFFFF}.{(value>>8)&0xFF}.{value&0xFF}"


def parse_android_sdk(system_root: Path) -> int | None:
    candidates = (system_root / "system/build.prop", system_root / "build.prop",
                  system_root / "system/product/etc/build.prop")
    for path in candidates:
        if not path.is_file():
            continue
        match = re.search(r"(?m)^ro\\.build\\.version\\.sdk=(\\d+)",
                          path.read_text(errors="replace"))
        if match:
            return int(match.group(1))
    return None


def android_bpf_kernel_policy(target_sdk: int | None, target_kver: int | None) -> dict:
    supported_lts = {(4, 19): 236, (5, 4): 186, (5, 10): 199,
                     (5, 15): 136, (6, 1): 57, (6, 6): 0, (6, 12): 0}
    result = {
        "target_sdk": target_sdk,
        "target_kernel_version": format_kver(target_kver) if target_kver is not None else None,
        "supported_lts_minimums": {f"{a}.{b}": patch for (a, b), patch in supported_lts.items()},
        "status": "REVIEW_REQUIRED_MISSING_TARGET_VERSION",
        "reason": "Android SDK or kernel source version is unavailable.",
    }
    if target_sdk is None or target_kver is None:
        return result
    major, minor, patch = (target_kver >> 24) & 0xFF, (target_kver >> 16) & 0xFF, target_kver & 0xFFFF
    if target_sdk >= 36 and (major, minor) < (5, 4):
        result.update(status="UNSUPPORTED_KERNEL_VERSION",
                      reason="Android 25Q2+ requires Linux 5.4 or newer; A31 source is older.")
    elif target_sdk >= 35 and ((major, minor) not in supported_lts or
                               patch < supported_lts.get((major, minor), 0)):
        result.update(status="UNSUPPORTED_KERNEL_VERSION",
                      reason="Android V+ requires a supported LTS kernel at or above its minimum patch level.")
    else:
        result.update(status="AOSP_VPLUS_LTS_POLICY_PASS",
                      reason="Kernel release matches the checked AOSP Android V+ LTS minimum policy; this does not certify BPF features or runtime loading.")
    return result


def parse_kernel_version_from_makefile(source: Path | None) -> int | None:
    if source is None:
        return None
    makefile = source / "Makefile"
    if not makefile.is_file():
        return None
    text = makefile.read_text(errors="replace")
    values = {}
    for key in ("VERSION", "PATCHLEVEL", "SUBLEVEL"):
        match = re.search(rf"(?m)^{key}\s*=\s*(\d+)", text)
        if not match:
            return None
        values[key] = int(match.group(1))
    return (values["VERSION"] << 24) | (values["PATCHLEVEL"] << 16) | values["SUBLEVEL"]


def parse_section_symbols(readelf_text: str, section_index: int | None, suffix: str | None = None) -> list[str]:
    if section_index is None:
        return []
    rows=[]
    for line in readelf_text.splitlines():
        m=re.match(r"^\s*\d+:\s+([0-9a-fA-F]+)\s+\d+\s+\S+\s+\S+\s+\S+\s+(\d+)\s+(\S+)\s*$",line)
        if m and int(m.group(2))==section_index and (suffix is None or m.group(3).endswith(suffix)):
            rows.append((int(m.group(1),16),m.group(3)))
    return [name for _value,name in sorted(set(rows))]


def parse_progs_symbols(readelf_text: str, section_index: int | None) -> list[str]:
    return parse_section_symbols(readelf_text, section_index, "_def")


def extract_btf_section(path: Path, objcopy: str) -> bytes | None:
    with tempfile.TemporaryDirectory() as td:
        target=Path(td)/"object.btf"
        rc, out, err=run_cmd([objcopy,"--dump-section",f".BTF={target}",str(path)],30)
        if rc != 0 or not target.is_file():
            return None
        try:
            return target.read_bytes()
        except OSError:
            return None


def parse_kernel_config(path: Path | None) -> dict[str, str]:
    if path is None or not path.is_file():
        return {}
    result={}
    for line in path.read_text(errors="replace").splitlines():
        m=re.match(r"^(CONFIG_[A-Z0-9_]+)=(.*)$",line)
        if m:
            result[m.group(1)]=m.group(2)
            continue
        m=re.match(r"^# (CONFIG_[A-Z0-9_]+) is not set$",line)
        if m:
            result[m.group(1)]="n"
    return result


def kernel_features(source: Path | None, config_path: Path | None = None) -> dict:
    if source is None:
        return {}
    header = source / "include/uapi/linux/bpf.h"
    if not header.is_file():
        return {"error": "include/uapi/linux/bpf.h not found"}
    text = header.read_text(errors="replace")
    helpers = parse_helper_ids(text)
    map_types = parse_enum(text, "bpf_map_type")
    prog_types = parse_enum(text, "bpf_prog_type")
    attach_types = parse_enum(text, "bpf_attach_type")
    def has(path: str, token: str) -> bool:
        p = source / path
        return p.is_file() and token in p.read_text(errors="replace")
    return {
        "kernel_release": format_kver(parse_kernel_version_from_makefile(source)) if parse_kernel_version_from_makefile(source) is not None else None,
        "kernel_version": parse_kernel_version_from_makefile(source),
        "helper_ids": {str(k): v for k, v in helpers.items()},
        "helper_proto_symbols": collect_helper_proto_symbols(source),
        "helper_proto_references": collect_helper_proto_references(source),
        "map_types": {str(k): v for k, v in map_types.items()},
        "program_types": {str(k): v for k, v in prog_types.items()},
        "attach_types": {str(k): v for k, v in attach_types.items()},
        "supports_jmp32_uapi": "#define BPF_JMP32" in text,
        "supports_jmp32_verifier": has("kernel/bpf/verifier.c", "BPF_JMP32"),
        "supports_jmp32_interpreter": has("kernel/bpf/core.c", "BPF_JMP32"),
        "supports_jmp32_arm64_jit": has("arch/arm64/net/bpf_jit_comp.c", "BPF_JMP32"),
        "supports_ringbuf": "BPF_MAP_TYPE_RINGBUF" in text and (source / "kernel/bpf/ringbuf.c").is_file(),
        "supports_trampoline": (source / "kernel/bpf/trampoline.c").is_file(),
        "supports_iterators": (source / "kernel/bpf/bpf_iter.c").is_file(),
        "supports_struct_ops": "BPF_MAP_TYPE_STRUCT_OPS" in text,
        "supports_btf": (source / "kernel/bpf/btf.c").is_file(),
        "config_path": str(config_path.resolve()) if config_path and config_path.is_file() else None,
        "config_options": parse_kernel_config(config_path),
    }


def extract_apex_payload(apex: Path, dest: Path) -> dict:
    if not zipfile.is_zipfile(apex):
        return {"status": "not_zip", "path": str(apex)}
    with zipfile.ZipFile(apex) as z:
        names = {x.filename for x in z.infolist() if not x.is_dir()}
        if "apex_payload.img" not in names:
            return {"status": "no_payload", "path": str(apex)}
        info = z.getinfo("apex_payload.img")
        if not 0 < info.file_size <= MAX_APEX_PAYLOAD:
            return {"status": "payload_size_rejected", "path": str(apex), "bytes": info.file_size}
        dest.mkdir(parents=True, exist_ok=True)
        image = dest / "apex_payload.img"
        with z.open("apex_payload.img") as src, image.open("wb") as out:
            shutil.copyfileobj(src, out, 1024 * 1024)
    rc, out, err = run_cmd(["blkid", "-p", "-o", "value", "-s", "TYPE", str(image)], 20)
    fs = out.strip() if rc == 0 else "unknown"
    tree = dest / "root"
    tree.mkdir(exist_ok=True)
    if fs == "ext4":
        rc, out, err = run_cmd(["debugfs", "-R", f"rdump / {tree}", str(image)], 120)
    elif fs == "erofs":
        rc, out, err = run_cmd(["fsck.erofs", f"--extract={tree}", str(image)], 120)
    else:
        return {"status": "unsupported_payload_fs", "path": str(apex), "filesystem": fs, "image": str(image)}
    if rc != 0:
        return {"status": "extract_failed", "path": str(apex), "filesystem": fs, "error": (err or out)[-2000:]}
    return {"status": "extracted", "path": str(apex), "filesystem": fs, "tree": str(tree), "payload_sha256": sha256(image)}


def inspect_bpf_object(path: Path, root: Path, objdump: str, readelf: str, objcopy: str,
                        map_enum: dict[str, int], helper_ids: dict[int, str],
                        target_kver: int = 0x040E00BA) -> dict:
    rc, hdr, err = run_cmd([readelf, "-W", "-h", "-S", "-n", str(path)], 30)
    if rc != 0:
        return {"path": path.relative_to(root).as_posix(), "status": "readelf_failed", "error": err[-1000:]}
    machine = re.search(r"Machine:\s*(.+)", hdr)
    if not machine or "BPF" not in machine.group(1).upper():
        return {"path": path.relative_to(root).as_posix(), "status": "not_bpf_elf",
                "machine": machine.group(1).strip() if machine else None}
    sections = re.findall(r"\[\s*\d+\]\s+([^\s]+)", hdr)
    prog_sections = [s for s in sections if s not in NON_PROGRAM_SECTIONS and
                     not s.startswith((".rel", ".rela", ".debug", ".llvm"))]
    rc, dis, derr = run_cmd([objdump, "-d", "--no-show-raw-insn", str(path)], 60)
    parsed = parse_objdump(dis) if rc == 0 else {
        "helper_ids": [], "uses_jmp32": None, "uses_alu32": None
    }
    build_id = re.search(r"Build ID:\s*([0-9a-fA-F]+)", hdr)
    sym_rc, sym_text, _sym_err = run_cmd([readelf, "-W", "-s", str(path)], 30)

    loader_min = parse_loader_version_section(extract_elf_section(path, "bpfloader_min_ver", objcopy))
    loader_max = parse_loader_version_section(extract_elf_section(path, "bpfloader_max_ver", objcopy))
    android_progs_present = ".android_progs" in sections
    android_maps_present = ".android_maps" in sections
    object_loader_status = classify_object_loader_metadata(
        loader_min, loader_max, android_progs_present, android_maps_present)
    object_active_for_loader_47 = (
        loader_min is not None and loader_max is not None and loader_min <= 47 < loader_max
    )

    maps_section_name = "maps" if "maps" in sections else ".maps" if ".maps" in sections else None
    maps_index = None
    if maps_section_name:
        for line in hdr.splitlines():
            m = re.match(r"^\s*\[\s*(\d+)\]\s+" + re.escape(maps_section_name) + r"\s+", line)
            if m:
                maps_index = int(m.group(1))
                break
    maps_raw = extract_elf_section(path, maps_section_name, objcopy) if maps_section_name else None
    map_symbols = parse_section_symbols(sym_text, maps_index) if sym_rc == 0 else []
    maps_status, map_definitions = classify_object_map_metadata(
        android_maps_present, maps_raw, map_symbols, map_enum, target_kver=target_kver)

    btf_maps = []
    btf_status = "absent"
    if ".BTF" in sections:
        btf_raw = extract_btf_section(path, objcopy)
        if btf_raw is not None:
            btf_status = "parsed"
            btf_maps = parse_btf_maps_binary(btf_raw, map_enum)
        else:
            btf_status = "present_but_unparsed"

    programs = []
    for section in prog_sections:
        prog, attach = classify_program_section(section)
        if prog:
            programs.append({"section": section, "program_type": prog, "attach_type": attach})

    progs_index = None
    for line in hdr.splitlines():
        m = re.match(r"^\s*\[\s*(\d+)\]\s+\.progs\s+", line)
        if m:
            progs_index = int(m.group(1))
            break
    progs_raw = extract_elf_section(path, ".progs", objcopy) if ".progs" in sections else None
    prog_symbols = parse_progs_symbols(sym_text, progs_index) if sym_rc == 0 else []
    progs_status, program_definitions = parse_bpf_prog_defs(
        progs_raw, prog_symbols, programs, target_kver=target_kver)
    if progs_raw is None and android_progs_present:
        # Newer Android connectivity objects use .android_progs/.android_maps.
        # Their records are not the legacy 92/120-byte ABI parsed above. Preserve
        # the evidence as unknown instead of falsely calling the metadata absent.
        progs_status = "modern_android_progs_unparsed"

    helpers = [{"id": x, "name": helper_ids.get(x, "UNKNOWN")} for x in parsed["helper_ids"]]
    return {
        "path": path.relative_to(root).as_posix(),
        "status": "bpf_elf",
        "sha256": sha256(path),
        "size": path.stat().st_size,
        "build_id": build_id.group(1) if build_id else None,
        "sections": sections,
        "program_sections": programs,
        "progs_section_present": ".progs" in sections,
        "android_progs_section_present": android_progs_present,
        "android_maps_section_present": android_maps_present,
        "progs_status": progs_status,
        "program_definitions": program_definitions,
        "global_bpfloader_min_ver": loader_min,
        "global_bpfloader_max_ver": loader_max,
        "object_loader_status": object_loader_status,
        "active_for_netbpfload_v47": object_active_for_loader_47,
        "maps_section_present": maps_section_name is not None,
        "maps_loader_section_present": maps_section_name == "maps",
        "maps_status": maps_status,
        "map_definitions": map_definitions,
        "btf_status": btf_status,
        "maps": btf_maps,
        "helper_calls": helpers,
        "uses_jmp32": parsed["uses_jmp32"],
        "uses_alu32": parsed["uses_alu32"],
        "disassembly_error": derr[-1000:] if rc != 0 else None,
    }


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("system_root", type=Path)
    ap.add_argument("--kernel-source", type=Path)
    ap.add_argument("--kernel-config", type=Path, help="Exact build .config or target defconfig; reported separately from source capability")
    ap.add_argument("--donor-source", type=Path)
    ap.add_argument("--workdir", type=Path, default=Path("bpf-system-audit-work"))
    ap.add_argument("--output", type=Path, default=Path("bpf-system-audit.json"))
    ap.add_argument("--objdump", default="llvm-objdump")
    ap.add_argument("--readelf", default="readelf")
    ap.add_argument("--objcopy", default="objcopy")
    a = ap.parse_args()
    root = a.system_root.resolve(strict=True)
    work = a.workdir.resolve()
    work.mkdir(parents=True, exist_ok=True)
    apex_results = []
    scan_roots = [(root, "system")]
    # A mounted Android root can contain an empty /apex mountpoint alongside
    # the actual APEX container files under /system/apex. Scan both: preferring
    # root/apex merely because the mountpoint exists silently skipped every
    # on-disk APEX payload in the GSI.
    apex_dirs = []
    seen_apex_dirs = set()
    for candidate in (root / "apex", root / "system/apex"):
        if candidate.is_dir():
            resolved = candidate.resolve()
            if resolved not in seen_apex_dirs:
                seen_apex_dirs.add(resolved)
                apex_dirs.append(candidate)
    seen_apex_files = set()
    for apex_dir in apex_dirs:
        for apex in sorted(apex_dir.iterdir()):
            if not apex.is_file() or apex.suffix != ".apex" or not APEX_RE.search(apex.name):
                continue
            resolved_apex = apex.resolve()
            if resolved_apex in seen_apex_files:
                continue
            seen_apex_files.add(resolved_apex)
            result = extract_apex_payload(apex, work / apex.stem)
            apex_results.append(result)
            if result.get("status") == "extracted":
                origin = apex.stem.removesuffix("_compressed")
                scan_roots.append((Path(result["tree"]), origin))
    kfeatures = kernel_features(a.kernel_source.resolve() if a.kernel_source else None,
                                a.kernel_config.resolve() if a.kernel_config else None)
    target_kver = kfeatures.get("kernel_version") if kfeatures else None
    if target_kver is None:
        target_kver = 0x040E00BA  # A31 SM-A315F source baseline: Linux 4.14.186
    target_sdk = parse_android_sdk(root)
    kernel_policy = android_bpf_kernel_policy(target_sdk, target_kver)
    dfeatures = kernel_features(a.donor_source.resolve() if a.donor_source else None)
    objects = []
    seen = set()
    for scan, origin in scan_roots:
        for p in sorted(scan.rglob("*")):
            if p.is_symlink() or not p.is_file() or p.suffix.lower() not in (".o", ".bpf"):
                continue
            key = (p.stat().st_dev, p.stat().st_ino)
            if key in seen:
                continue
            seen.add(key)
            item=inspect_bpf_object(p, scan, a.objdump, a.readelf, a.objcopy,
                                     parse_enum((a.kernel_source / "include/uapi/linux/bpf.h").read_text(errors="replace"), "bpf_map_type") if a.kernel_source else {},
                                     parse_helper_ids((a.kernel_source / "include/uapi/linux/bpf.h").read_text(errors="replace")) if a.kernel_source else {},
                                     target_kver=target_kver)
            item["origin"]=origin
            objects.append(item)
    bpf_objects = [x for x in objects if x.get("status") == "bpf_elf"]
    required_helpers = sorted({h["id"] for o in bpf_objects for h in o.get("helper_calls", [])})
    required_programs = sorted({p["program_type"] for o in bpf_objects for p in o.get("program_sections", [])})
    required_attach = sorted({p["attach_type"] for o in bpf_objects for p in o.get("program_sections", []) if p.get("attach_type")})
    required_maps = sorted({m["map_type"] for o in bpf_objects for m in o.get("maps", []) if m.get("map_type") != "UNKNOWN"})
    helper_names = parse_helper_ids((a.kernel_source / "include/uapi/linux/bpf.h").read_text(errors="replace")) if a.kernel_source else {}
    missing_helpers = [x for x in required_helpers if x not in helper_names]
    helper_proto_records, missing_helper_protos = ([], [])
    if kfeatures:
        helper_proto_records, missing_helper_protos = helper_proto_status(
            required_helpers,
            helper_names,
            set(kfeatures.get("helper_proto_symbols", [])),
            set(kfeatures.get("helper_proto_references", [])),
        )
    prog_enum = parse_enum((a.kernel_source / "include/uapi/linux/bpf.h").read_text(errors="replace"), "bpf_prog_type") if a.kernel_source else {}
    map_enum = parse_enum((a.kernel_source / "include/uapi/linux/bpf.h").read_text(errors="replace"), "bpf_map_type") if a.kernel_source else {}
    attach_enum = parse_enum((a.kernel_source / "include/uapi/linux/bpf.h").read_text(errors="replace"), "bpf_attach_type") if a.kernel_source else {}
    missing_programs = [x for x in required_programs if x not in prog_enum]
    missing_attach = [x for x in required_attach if x not in attach_enum]
    missing_maps = [x for x in required_maps if x not in map_enum]
    config = kfeatures.get("config_options", {}) if kfeatures else {}
    config_requirements = {
        "BPF_PROG_TYPE_KPROBE": ("CONFIG_KPROBES",),
        "BPF_PROG_TYPE_TRACEPOINT": ("CONFIG_BPF_EVENTS",),
        "BPF_PROG_TYPE_RAW_TRACEPOINT": ("CONFIG_BPF_EVENTS",),
        "BPF_PROG_TYPE_PERF_EVENT": ("CONFIG_BPF_EVENTS",),
        "BPF_PROG_TYPE_SCHED_CLS": ("CONFIG_NET_CLS_BPF",),
        "BPF_PROG_TYPE_SCHED_ACT": ("CONFIG_NET_ACT_BPF",),
        "BPF_PROG_TYPE_CGROUP_SOCK": ("CONFIG_CGROUP_BPF",),
        "BPF_PROG_TYPE_CGROUP_SOCK_ADDR": ("CONFIG_CGROUP_BPF",),
        "BPF_PROG_TYPE_CGROUP_SOCKOPT": ("CONFIG_CGROUP_BPF",),
        "BPF_PROG_TYPE_CGROUP_SYSCTL": ("CONFIG_CGROUP_BPF",),
        "BPF_PROG_TYPE_CGROUP_SKB": ("CONFIG_CGROUP_BPF",),
        "BPF_PROG_TYPE_SOCK_OPS": ("CONFIG_CGROUP_BPF",),
        "BPF_PROG_TYPE_FUSE": ("CONFIG_FUSE_BPF",),
    }
    missing_program_configs = ([
        {"program_type": ptype, "required_config": option, "actual": config.get(option, "UNKNOWN")}
        for ptype in required_programs for option in config_requirements.get(ptype, ())
        if config.get(option) != "y"
    ] if a.kernel_config else [])
    uses_jmp32 = any(x.get("uses_jmp32") for x in bpf_objects)
    uses_ringbuf = "BPF_MAP_TYPE_RINGBUF" in required_maps or any(
        h["name"].startswith("ringbuf_") for o in bpf_objects for h in o.get("helper_calls", []))
    compatibility = {
        "required_helper_ids": required_helpers,
        "missing_helper_ids_from_a31_uapi": missing_helpers if a.kernel_source else None,
        "required_helper_prototypes": helper_proto_records if a.kernel_source else None,
        "missing_helper_prototypes": missing_helper_protos if a.kernel_source else None,
        "available_helper_prototype_count": len(kfeatures.get("helper_proto_symbols", [])) if kfeatures else None,
        "required_program_types": required_programs,
        "missing_program_types_from_a31_uapi": missing_programs if a.kernel_source else None,
        "missing_program_types_by_config": missing_program_configs if a.kernel_config else None,
        "kernel_config_debug_info_btf": config.get("CONFIG_DEBUG_INFO_BTF", "UNKNOWN") if a.kernel_config else None,
        "required_attach_types": required_attach,
        "missing_attach_types_from_a31_uapi": missing_attach if a.kernel_source else None,
        "required_map_types": required_maps,
        "missing_map_types_from_a31_uapi": missing_maps if a.kernel_source else None,
        "uses_jmp32": uses_jmp32,
        "a31_jmp32_support": {k: kfeatures.get(k) for k in (
            "supports_jmp32_uapi", "supports_jmp32_verifier", "supports_jmp32_interpreter", "supports_jmp32_arm64_jit"
        )} if kfeatures else None,
        "uses_ringbuf": uses_ringbuf,
        "a31_ringbuf_support": kfeatures.get("supports_ringbuf") if kfeatures else None,
        "donor_feature_matrix": dfeatures or None,
    }
    unresolved_maps = [o["path"] for o in bpf_objects if o.get("maps_section_present") and not o.get("maps")]
    static_missing = bool(missing_helpers or missing_helper_protos or missing_programs or missing_attach or missing_maps or missing_program_configs)
    if not kfeatures:
        compatibility_status = "REVIEW_REQUIRED_NO_KERNEL_SOURCE"
    elif static_missing:
        compatibility_status = "INCOMPATIBLE_STATIC_REQUIREMENTS"
    elif uses_jmp32 and not all(kfeatures.get(x) for x in ("supports_jmp32_uapi", "supports_jmp32_verifier", "supports_jmp32_interpreter", "supports_jmp32_arm64_jit")):
        compatibility_status = "INCOMPATIBLE_JMP32_PATH"
    elif uses_ringbuf and not kfeatures.get("supports_ringbuf"):
        compatibility_status = "INCOMPATIBLE_RINGBUF"
    elif unresolved_maps:
        compatibility_status = "REVIEW_REQUIRED_MAP_METADATA"
    else:
        compatibility_status = "STATIC_FEATURES_PRESENT_RUNTIME_UNPROVEN"
    if kernel_policy.get("status") == "UNSUPPORTED_KERNEL_VERSION":
        compatibility_status = "INCOMPATIBLE_ANDROID_BPF_KERNEL_POLICY"
    compatibility["android_kernel_policy"] = kernel_policy
    compatibility["status"] = compatibility_status
    compatibility["objects_with_unresolved_map_metadata"] = unresolved_maps

    # System platform BPF and networking APEX BPF are separate boot paths.
    # Keep their compatibility conclusions separate.
    apex_bpf_objects=[o for o in bpf_objects if o.get("origin") == "com.android.tethering" and "etc/bpf/" in o.get("path","") and o.get("path","").endswith(".o")]
    apex_other_bpf_objects=[o for o in bpf_objects if o.get("origin") != "system" and o not in apex_bpf_objects]
    apex_objects_missing_global_loader_version=[o["path"] for o in apex_bpf_objects if o.get("object_loader_status")=="missing_global_loader_version"]
    apex_objects_with_unparsed_modern_android_metadata=[o["path"] for o in apex_bpf_objects if o.get("object_loader_status")=="modern_android_metadata_unparsed"]
    apex_active_loader_objects=[o for o in apex_bpf_objects if o.get("active_for_netbpfload_v47")]
    apex_skipped_loader_objects=[o for o in apex_bpf_objects if o.get("object_loader_status")=="parsed" and not o.get("active_for_netbpfload_v47")]
    apex_helpers=sorted({h["id"] for o in apex_active_loader_objects for h in o.get("helper_calls",[])})
    apex_programs=sorted({p["program_type"] for o in apex_active_loader_objects for p in o.get("program_sections",[])})
    apex_attach=sorted({p["attach_type"] for o in apex_active_loader_objects for p in o.get("program_sections",[]) if p.get("attach_type")})
    apex_maps=sorted({m["map_type"] for o in apex_active_loader_objects for m in o.get("maps",[]) if m.get("map_type")!="UNKNOWN"})
    apex_missing_helpers=[x for x in apex_helpers if x not in helper_names]
    apex_helper_proto_records,apex_missing_helper_protos=([],[])
    if kfeatures:
        apex_helper_proto_records,apex_missing_helper_protos=helper_proto_status(
            apex_helpers,helper_names,set(kfeatures.get("helper_proto_symbols",[])),
            set(kfeatures.get("helper_proto_references",[])))
    apex_missing_programs=[x for x in apex_programs if x not in prog_enum]
    apex_missing_attach=[x for x in apex_attach if x not in attach_enum]
    apex_missing_maps=[x for x in apex_maps if x not in map_enum]
    apex_missing_program_configs=([
        {"program_type":ptype,"required_config":option,"actual":config.get(option,"UNKNOWN")}
        for ptype in apex_programs for option in config_requirements.get(ptype,())
        if config.get(option)!="y"
    ] if a.kernel_config else [])
    apex_uses_jmp32=any(x.get("uses_jmp32") for x in apex_active_loader_objects)
    apex_uses_ringbuf="BPF_MAP_TYPE_RINGBUF" in apex_maps or any(
        h["name"].startswith("ringbuf_") for o in apex_active_loader_objects for h in o.get("helper_calls",[]))
    apex_unresolved_maps=[o["path"] for o in apex_active_loader_objects if o.get("maps_section_present") and not o.get("maps")]
    apex_objects_missing_progs=[o["path"] for o in apex_active_loader_objects if o.get("progs_status")!="parsed"]
    apex_objects_invalid_maps=[o["path"] for o in apex_active_loader_objects if o.get("maps_loader_section_present") and o.get("maps_status")!="parsed"]
    apex_objects_missing_maps_section=[o["path"] for o in apex_active_loader_objects if o.get("maps") and not o.get("maps_loader_section_present")]
    apex_map_defs=[d for o in apex_active_loader_objects for d in o.get("map_definitions",[])]
    apex_active_map_defs=[d for d in apex_map_defs if d.get("active_for_target_kernel_loader")]
    apex_skipped_map_defs=[d for d in apex_map_defs if not d.get("active_for_target_kernel_loader")]
    apex_active_missing_map_types=[d for d in apex_active_map_defs if d.get("map_type")=="UNKNOWN"]
    apex_active_bad_maps=[d for d in apex_active_map_defs if d.get("zero")!=0]
    apex_program_defs=[d for o in apex_active_loader_objects for d in o.get("program_definitions",[])]
    apex_active_program_defs=[d for d in apex_program_defs if d.get("active_for_target_kernel_loader")]
    apex_version_skipped_program_defs=[d for d in apex_program_defs if not d.get("active_for_target_kernel_loader")]
    apex_active_unsupported_mandatory=[
        d for d in apex_active_program_defs if not d["optional"] and (
            d.get("program_type") in apex_missing_programs or
            (d.get("attach_type") and d.get("attach_type") in apex_missing_attach) or
            (d.get("program_type") and any(x["program_type"]==d["program_type"] for x in apex_missing_program_configs)))
    ]
    apex_active_unsupported_optional=[
        d for d in apex_active_program_defs if d["optional"] and (
            d.get("program_type") in apex_missing_programs or
            (d.get("attach_type") and d.get("attach_type") in apex_missing_attach) or
            (d.get("program_type") and any(x["program_type"]==d["program_type"] for x in apex_missing_program_configs)))
    ]
    # Keep an unfiltered potential-requirements view for newer Android metadata
    # formats whose per-program version/option records are not decoded yet.
    apex_potential_helpers=sorted({h["id"] for o in apex_bpf_objects for h in o.get("helper_calls",[])})
    apex_potential_programs=sorted({p["program_type"] for o in apex_bpf_objects for p in o.get("program_sections",[])})
    apex_potential_attach=sorted({p["attach_type"] for o in apex_bpf_objects for p in o.get("program_sections",[]) if p.get("attach_type")})
    apex_potential_maps=sorted({m["map_type"] for o in apex_bpf_objects for m in o.get("maps",[]) if m.get("map_type")!="UNKNOWN"})
    apex_potential_missing_programs=[x for x in apex_potential_programs if x not in prog_enum]
    apex_potential_missing_attach=[x for x in apex_potential_attach if x not in attach_enum]
    apex_potential_missing_maps=[x for x in apex_potential_maps if x not in map_enum]
    apex_potential_missing_helpers=[x for x in apex_potential_helpers if x not in helper_names]
    apex_potential_helper_proto_records,apex_potential_missing_helper_protos=([],[])
    if kfeatures:
        apex_potential_helper_proto_records,apex_potential_missing_helper_protos=helper_proto_status(
            apex_potential_helpers,helper_names,set(kfeatures.get("helper_proto_symbols",[])),
            set(kfeatures.get("helper_proto_references",[])))
    apex_potential_missing_program_configs=([
        {"program_type":ptype,"required_config":option,"actual":config.get(option,"UNKNOWN")}
        for ptype in apex_potential_programs for option in config_requirements.get(ptype,())
        if config.get(option)!="y"
    ] if a.kernel_config else [])
    apex_static_missing=bool(apex_missing_helpers or apex_missing_helper_protos or
                             apex_active_unsupported_mandatory or apex_active_missing_map_types or
                             apex_active_bad_maps or apex_objects_invalid_maps or
                             apex_objects_missing_maps_section or apex_objects_missing_progs or
                             apex_objects_missing_global_loader_version)
    if not apex_bpf_objects:
        apex_status="REVIEW_REQUIRED_NO_NETWORK_APEX_BPF_OBJECTS"
    elif apex_objects_missing_global_loader_version:
        apex_status="INCOMPATIBLE_NETBPFLOAD_OBJECT_VERSION_METADATA"
    elif apex_objects_with_unparsed_modern_android_metadata:
        apex_status="REVIEW_REQUIRED_MODERN_ANDROID_METADATA_UNPARSED"
    elif not apex_active_loader_objects:
        apex_status="REVIEW_REQUIRED_NO_OBJECTS_ACTIVE_FOR_LOADER_47"
    elif apex_objects_missing_progs:
        apex_status="INCOMPATIBLE_NETBPFLOAD_PROGS_METADATA"
    elif not kfeatures:
        apex_status="REVIEW_REQUIRED_NO_KERNEL_SOURCE"
    elif apex_static_missing:
        apex_status="INCOMPATIBLE_STATIC_REQUIREMENTS"
    elif apex_uses_jmp32 and not all(kfeatures.get(x) for x in (
        "supports_jmp32_uapi","supports_jmp32_verifier","supports_jmp32_interpreter","supports_jmp32_arm64_jit")):
        apex_status="INCOMPATIBLE_JMP32_PATH"
    elif apex_uses_ringbuf and not kfeatures.get("supports_ringbuf"):
        apex_status="INCOMPATIBLE_RINGBUF"
    elif apex_unresolved_maps:
        apex_status="REVIEW_REQUIRED_MAP_METADATA"
    else:
        apex_status="STATIC_FEATURES_PRESENT_RUNTIME_UNPROVEN"
    if kernel_policy.get("status") == "UNSUPPORTED_KERNEL_VERSION":
        apex_status = "INCOMPATIBLE_ANDROID_BPF_KERNEL_POLICY"
    network_apex_compatibility={
        "status":apex_status,
        "apex_origins":sorted({o.get("origin") for o in apex_bpf_objects}),
        "bpf_object_count":len(apex_bpf_objects),
        "other_apex_bpf_object_count":len(apex_other_bpf_objects),
        "active_netbpfload_v47_object_count":len(apex_active_loader_objects),
        "objects_skipped_by_global_loader_version": [o["path"] for o in apex_skipped_loader_objects],
        "objects_missing_global_loader_version_metadata":apex_objects_missing_global_loader_version,
        "objects_with_unparsed_modern_android_metadata":apex_objects_with_unparsed_modern_android_metadata,
        "potential_program_types_without_loader_filter":apex_potential_programs,
        "potential_missing_program_types_from_a31_uapi":apex_potential_missing_programs if a.kernel_source else None,
        "potential_attach_types_without_loader_filter":apex_potential_attach,
        "potential_missing_attach_types_from_a31_uapi":apex_potential_missing_attach if a.kernel_source else None,
        "potential_helper_ids_without_loader_filter":apex_potential_helpers,
        "potential_missing_helper_ids_from_a31_uapi":apex_potential_missing_helpers if a.kernel_source else None,
        "potential_missing_helper_prototypes":apex_potential_missing_helper_protos if a.kernel_source else None,
        "potential_map_types_without_loader_filter":apex_potential_maps,
        "potential_missing_map_types_from_a31_uapi":apex_potential_missing_maps if a.kernel_source else None,
        "potential_missing_program_configs":apex_potential_missing_program_configs if a.kernel_config else None,
        "required_helper_ids":apex_helpers,
        "missing_helper_ids_from_a31_uapi":apex_missing_helpers if a.kernel_source else None,
        "required_helper_prototypes":apex_helper_proto_records if a.kernel_source else None,
        "missing_helper_prototypes":apex_missing_helper_protos if a.kernel_source else None,
        "required_program_types":apex_programs,
        "missing_program_types_from_a31_uapi":apex_missing_programs if a.kernel_source else None,
        "missing_program_types_by_config":apex_missing_program_configs if a.kernel_config else None,
        "required_attach_types":apex_attach,
        "missing_attach_types_from_a31_uapi":apex_missing_attach if a.kernel_source else None,
        "required_map_types":apex_maps,
        "missing_map_types_from_a31_uapi":apex_missing_maps if a.kernel_source else None,
        "uses_jmp32":apex_uses_jmp32,
        "uses_ringbuf":apex_uses_ringbuf,
        "objects_with_unresolved_map_metadata":apex_unresolved_maps,
        "objects_missing_or_invalid_progs_metadata":apex_objects_missing_progs,
        "program_definitions_count":len(apex_program_defs),
        "active_programs_for_target_kernel_loader":len(apex_active_program_defs),
        "programs_skipped_by_kernel_or_loader_range":apex_version_skipped_program_defs,
        "active_unsupported_mandatory_programs":apex_active_unsupported_mandatory,
        "active_unsupported_optional_programs":apex_active_unsupported_optional,
        "objects_with_invalid_maps_metadata":apex_objects_invalid_maps,
        "objects_with_map_defs_but_no_loader_maps_section":apex_objects_missing_maps_section,
        "map_definitions_count":len(apex_map_defs),
        "active_maps_for_target_kernel_loader":apex_active_map_defs,
        "maps_skipped_by_kernel_or_loader_range":apex_skipped_map_defs,
        "active_map_types_missing_from_kernel_uapi":apex_active_missing_map_types,
        "active_map_definitions_with_nonzero_zero_field":apex_active_bad_maps,
    }
    report = {
        "schema": "a31-android-bpf-system-audit-v1",
        "status": "INVENTORIED" if bpf_objects else "NO_BPF_OBJECTS_FOUND",
        "compatibility_status": compatibility_status,
        "system_root": str(root),
        "kernel_source": str(a.kernel_source.resolve()) if a.kernel_source else None,
        "kernel_config": str(a.kernel_config.resolve()) if a.kernel_config else None,
        "target_kernel_version": format_kver(target_kver),
        "target_kernel_version_encoded": target_kver,
        "target_android_sdk": target_sdk,
        "android_bpf_kernel_policy": kernel_policy,
        "donor_source": str(a.donor_source.resolve()) if a.donor_source else None,
        "apex_payloads": apex_results,
        "bpf_object_count": len(bpf_objects),
        "system_bpf_object_count": sum(1 for o in bpf_objects if o.get("origin") == "system"),
        "apex_bpf_object_count": len(apex_bpf_objects),
        "objects": objects,
        "compatibility": compatibility,
        "network_apex_compatibility": network_apex_compatibility,
        "limitations": [
            "Only ELF objects found in the system tree and selected networking APEX payloads are inventoried.",
            "Unrecognized ELF sections or BTF map definitions remain unknown; unknown is not treated as supported.",
            "Helper prototype symbol presence is necessary but does not prove that a helper is exposed to the specific program type.",
            "Static object analysis does not replace BPF_PROG_LOAD, verifier-log, attach, tethering, IPv4/IPv6, or CLAT runtime tests.",
        ],
    }
    a.output.write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps({"status": report["status"], "bpf_object_count": len(bpf_objects),
                      "system_bpf_object_count": report["system_bpf_object_count"],
                      "apex_bpf_object_count": report["apex_bpf_object_count"],
                      "network_apex_compatibility": network_apex_compatibility["status"],
                      "required_helpers": required_helpers, "required_program_types": required_programs,
                      "required_map_types": required_maps, "uses_jmp32": uses_jmp32, "uses_ringbuf": uses_ringbuf}, indent=2))
    return 0 if bpf_objects else 2


if __name__ == "__main__":
    raise SystemExit(main())
