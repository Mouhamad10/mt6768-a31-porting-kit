#!/usr/bin/env python3
"""Evidence-gated boot stopgap: prevent init rebooting solely because bpfloader failed.

This does NOT repair eBPF or restore tethering/CLAT. It only removes the fatal
reboot_on_failure policy from the exact bpfloader service stanza, allowing boot
to continue with degraded networking on legacy kernels. Default is dry-run.
"""
import argparse, hashlib, json, os, pathlib, re, shutil, tempfile

def digest(data): return hashlib.sha256(data).hexdigest()

def transform(data):
    text=data.decode("utf-8")
    lines=text.splitlines(keepends=True)
    starts=[i for i,line in enumerate(lines) if re.match(r"^\s*service\s+bpfloader(?:\s|$)",line)]
    if len(starts)!=1:
        raise ValueError(f"expected exactly one service bpfloader declaration, found {len(starts)}")
    start=starts[0]; end=len(lines)
    for i in range(start+1,len(lines)):
        line=lines[i]
        if line.strip() and not line.lstrip().startswith("#") and not line[0].isspace():
            end=i; break
    hits=[]
    for i in range(start+1,end):
        if re.match(r"^\s+reboot_on_failure(?:\s*(?:#.*)?)?(?:\r?\n)?$",lines[i]):
            hits.append(i)
    if len(hits)>1:
        raise ValueError(f"multiple reboot_on_failure directives in bpfloader stanza: {len(hits)}")
    if not hits:
        return data, {"service_found":True,"directive_found":False,"changed":False}
    i=hits[0]; old=lines[i]
    newline="\r\n" if old.endswith("\r\n") else ("\n" if old.endswith("\n") else "")
    indent=re.match(r"^\s*",old).group(0)
    lines[i]=indent+"# a31-boot-compat: reboot_on_failure disabled; eBPF/networking may be degraded"+newline
    out="".join(lines).encode("utf-8")
    return out, {"service_found":True,"directive_found":True,"changed":out!=data,"line":i+1}

def atomic_write(path,data):
    st=path.stat()
    fd,tmp=tempfile.mkstemp(prefix=".bpfloader-bootpatch-",dir=path.parent)
    try:
        with os.fdopen(fd,"wb") as f: f.write(data); f.flush(); os.fsync(f.fileno())
        os.chmod(tmp,st.st_mode & 0o7777)
        os.chown(tmp,st.st_uid,st.st_gid)
        os.replace(tmp,path)
    except Exception:
        try: os.unlink(tmp)
        except OSError: pass
        raise

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("system_root",type=pathlib.Path)
    ap.add_argument("--apply",action="store_true")
    ap.add_argument("--backup-dir",type=pathlib.Path,default=pathlib.Path("boot-patch-backups"))
    ap.add_argument("--report",type=pathlib.Path,default=pathlib.Path("bpfloader-boot-patch.json"))
    a=ap.parse_args(); root=a.system_root.resolve(strict=True)
    if not root.is_dir(): ap.error("system_root must be a directory")
    candidates=[]
    for base in (root/"etc/init",root/"system/etc/init"):
        if base.is_dir():
            candidates.extend(p for p in base.rglob("*.rc") if p.is_file() and not p.is_symlink())
    results=[]; changed=[]
    try:
        matches=[]
        for p in candidates:
            raw=p.read_bytes()
            if re.search(rb"^\s*service\s+bpfloader(?:\s|$)",raw,re.M):
                matches.append((p,raw))
        if len(matches)!=1:
            raise ValueError(f"expected exactly one init rc defining service bpfloader, found {len(matches)}")
        path,raw=matches[0]
        rel=path.relative_to(root).as_posix()
        out,detail=transform(raw)
        row={"path":rel,"before_sha256":digest(raw),"after_sha256":digest(out),**detail}
        results.append(row)
        if not a.apply: status="dry_run_ready"
        elif out==raw: status="no_change"
        else:
            backup=a.backup_dir/rel; backup.parent.mkdir(parents=True,exist_ok=True)
            shutil.copy2(path,backup)
            if digest(backup.read_bytes())!=row["before_sha256"]: raise ValueError("backup hash mismatch")
            atomic_write(path,out)
            if digest(path.read_bytes())!=row["after_sha256"]:
                atomic_write(path,raw); raise ValueError("post-write hash mismatch; original restored")
            row["backup"]=str(backup); status="applied"
    except Exception as exc:
        status="preflight_failed"; results.append({"error":str(exc)})
    report={"schema":"a31-bpfloader-boot-stopgap-v1","status":status,"mode":"apply" if a.apply else "dry-run","effect":"boot may continue after bpfloader failure; eBPF-backed tethering/CLAT may be unavailable","files":results}
    a.report.write_text(json.dumps(report,indent=2)+"\n")
    print(json.dumps(report,indent=2))
    return 0 if status in ("dry_run_ready","no_change","applied") else 2
if __name__=="__main__": raise SystemExit(main())
