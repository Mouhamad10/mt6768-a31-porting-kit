#!/usr/bin/env python3
"""Remove only platform.xml <group gid=...> entries absent from all supplied group databases.

This is an evidence-gated, reversible System-tree patch. It never edits vendor.
If no usable group database exists, or XML is malformed, it fails closed.
"""
import argparse, hashlib, json, os, pathlib, re, shutil, tempfile, xml.etree.ElementTree as ET

def sha(data): return hashlib.sha256(data).hexdigest()

def safe_file(root, rel):
    p = root / rel
    cur = root
    for part in pathlib.PurePosixPath(rel).parts:
        if part in ("", ".", ".."): raise ValueError("unsafe relative path")
        cur = cur / part
        if cur.is_symlink(): raise ValueError("symlink path refused: " + rel)
    if not cur.is_file(): raise ValueError("not a regular file: " + rel)
    if not cur.resolve().is_relative_to(root): raise ValueError("path escapes tree")
    return cur

def known_groups(paths):
    names, ids = set(), set()
    for path in paths:
        if not path.is_file() or path.is_symlink(): continue
        for line in path.read_text(errors="strict").splitlines():
            if not line or line.startswith("#"): continue
            fields=line.split(":")
            if len(fields) >= 3 and fields[2].isdigit():
                names.add(fields[0]); ids.add(fields[2])
    return names, ids

def transform(data, names, ids):
    text=data.decode("utf-8")
    ET.fromstring(text)  # refuse malformed or non-XML content
    removed=[]
    pattern=re.compile(r'<group\b[^>]*\bgid\s*=\s*["\']([^"\']+)["\'][^>]*/\s*>')
    def repl(m):
        gid=m.group(1)
        if gid in names or gid in ids: return m.group(0)
        removed.append(gid)
        return ""
    out=pattern.sub(repl,text)
    ET.fromstring(out)
    return out.encode("utf-8"), removed

def atomic_write(path,data):
    st=path.stat(follow_symlinks=False)
    fd,tmp=tempfile.mkstemp(prefix=".platform-gid-",dir=path.parent)
    try:
        with os.fdopen(fd,"wb") as f:
            f.write(data); f.flush(); os.fsync(f.fileno())
        os.chmod(tmp,st.st_mode & 0o7777); os.chown(tmp,st.st_uid,st.st_gid)
        os.replace(tmp,path)
    except Exception:
        try: os.unlink(tmp)
        except OSError: pass
        raise

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("system_root",type=pathlib.Path)
    ap.add_argument("--vendor-root",type=pathlib.Path,help="read-only group database reference; never modified")
    ap.add_argument("--report",type=pathlib.Path,default=pathlib.Path("platform-gid-patch.json"))
    ap.add_argument("--backup-dir",type=pathlib.Path,default=pathlib.Path("platform-gid-backup"))
    ap.add_argument("--apply",action="store_true")
    a=ap.parse_args(); root=a.system_root.resolve(strict=True)
    if not root.is_dir(): ap.error("system_root must be a directory")
    candidates=["etc/group","system/etc/group"]
    groups=[root/x for x in candidates]
    if a.vendor_root:
        vr=a.vendor_root.resolve(strict=True)
        groups += [vr/x for x in ("etc/group","vendor/etc/group")]
    names,ids=known_groups(groups)
    report={"schema":"a31-platform-gid-patch-v1","mode":"apply" if a.apply else "dry-run",
            "status":"needs-review","group_databases":[str(p) for p in groups if p.is_file()],
            "known_group_names":len(names),"known_numeric_gids":len(ids),"files":[],"errors":[]}
    try:
        if not names and not ids: raise ValueError("no usable group database found; refusing to infer validity")
        rels=["etc/permissions/platform.xml","system/etc/permissions/platform.xml"]
        targets=[(rel,safe_file(root,rel)) for rel in rels if (root/rel).exists() or (root/rel).is_symlink()]
        if len(targets)!=1: raise ValueError("expected exactly one platform.xml in supported locations; found "+str(len(targets)))
        rel,path=targets[0]; before=path.read_bytes(); after,removed=transform(before,names,ids)
        row={"path":rel,"before_sha256":sha(before),"after_sha256":sha(after),
             "removed_gids":removed,"changed":before!=after}
        report["files"].append(row)
        if not a.apply or before==after:
            report["status"]="dry_run_ready" if not a.apply else "no_change"
        else:
            a.backup_dir.mkdir(parents=True,exist_ok=True)
            backup=a.backup_dir/rel;backup.parent.mkdir(parents=True,exist_ok=True)
            shutil.copy2(path,backup)
            if sha(backup.read_bytes())!=row["before_sha256"]: raise ValueError("backup hash mismatch")
            atomic_write(path,after)
            if sha(path.read_bytes())!=row["after_sha256"]:
                atomic_write(path,before); raise ValueError("post-write hash mismatch; original restored")
            row["backup"]=str(backup); report["status"]="applied"
    except Exception as exc:
        report["errors"].append(str(exc)); report["status"]="preflight_failed"
    a.report.write_text(json.dumps(report,indent=2)+"\n")
    print(json.dumps(report,indent=2))
    return 0 if report["status"] in ("dry_run_ready","no_change","applied") else 2
if __name__=="__main__": raise SystemExit(main())
