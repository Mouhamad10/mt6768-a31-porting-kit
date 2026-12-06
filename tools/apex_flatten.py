#!/usr/bin/env python3
"""Safely flatten compressed APEX containers to their embedded signed original_apex payloads."""
import argparse, hashlib, json, os, pathlib, shutil, tempfile, zipfile
MAX_APEX_BYTES=2*1024*1024*1024
def sha256(path):
 h=hashlib.sha256()
 with pathlib.Path(path).open("rb") as f:
  for chunk in iter(lambda:f.read(1024*1024),b""): h.update(chunk)
 return h.hexdigest()
def candidate(p):
 n=p.name.lower(); return n.endswith(".capex") or n.endswith("_compressed.apex")
def target_name(p):
 n=p.name
 return n[:-6]+".apex" if n.lower().endswith(".capex") else n[:-16]+".apex"
def extract_original(src,dst):
 if not zipfile.is_zipfile(src): raise ValueError("compressed APEX is not a ZIP container")
 with zipfile.ZipFile(src) as z:
  infos={i.filename.lower():i for i in z.infolist() if not i.is_dir()}
  info=infos.get("original_apex")
  if info is None: raise ValueError("container has no original_apex member")
  if not 0<info.file_size<=MAX_APEX_BYTES: raise ValueError("original_apex size outside allowed range")
  total=0
  with z.open(info) as inp,dst.open("wb") as out:
   while True:
    chunk=inp.read(1024*1024)
    if not chunk: break
    total+=len(chunk)
    if total>MAX_APEX_BYTES: raise ValueError("original_apex exceeded size limit")
    out.write(chunk)
  if total!=info.file_size: raise ValueError("extracted size differs from ZIP directory")
 if not zipfile.is_zipfile(dst): raise ValueError("embedded original_apex is not a valid APEX ZIP")
 with zipfile.ZipFile(dst) as z:
  names={n.lower() for n in z.namelist()}
  missing=sorted({"apex_manifest.pb","apex_payload.img","apex_pubkey"}-names)
  if missing: raise ValueError("embedded APEX missing: "+", ".join(missing))
  bad=z.testzip()
  if bad: raise ValueError("embedded APEX CRC failure: "+bad)
 return {"bytes":total,"sha256":sha256(dst),"validated_members":["apex_manifest.pb","apex_payload.img","apex_pubkey"]}
def main():
 ap=argparse.ArgumentParser(description=__doc__); ap.add_argument("tree",type=pathlib.Path)
 ap.add_argument("--backup-dir",type=pathlib.Path,required=True); ap.add_argument("--output",type=pathlib.Path,default=pathlib.Path("apex-flatten-report.json"))
 ap.add_argument("--apply",action="store_true",help="apply after complete preflight; default is dry-run"); a=ap.parse_args()
 root=a.tree.resolve(strict=True)
 if not root.is_dir(): ap.error("tree must be a directory")
 report={"schema":"a31-apex-flatten-v1","tree":str(root),"mode":"apply" if a.apply else "dry-run","status":"preflight","candidates":[],"skipped":[],"applied":[],"errors":[]}
 staged=[]
 try:
  for src in sorted(p for p in root.rglob("*") if p.is_file() and not p.is_symlink() and candidate(p)):
   rel=src.relative_to(root); dst=src.with_name(target_name(src))
   # Some OEM/GSI trees use the descriptive suffix "_compressed.apex"
   # for an ordinary, already-uncompressed APEX. Do not rename or rewrite it.
   # A real Android CAPEX is identified by the original_apex ZIP member.
   if not zipfile.is_zipfile(src):
    raise ValueError(f"compressed APEX candidate is not a ZIP container: {rel}")
   with zipfile.ZipFile(src) as outer:
    names={i.filename.lower() for i in outer.infolist() if not i.is_dir()}
   if "original_apex" not in names:
    if src.name.lower().endswith("_compressed.apex") and "apex_payload.img" in names:
     report["skipped"].append({"source":rel.as_posix(),"reason":"ordinary APEX ZIP contains apex_payload.img and no original_apex; already uncompressed, preserved byte-for-byte","sha256":sha256(src)})
     continue
    raise ValueError(f"{rel}: compressed APEX container has no original_apex member")
   if dst.exists() or dst.is_symlink(): raise ValueError(f"refusing to overwrite existing APEX: {rel.parent/dst.name}")
   fd,tmpname=tempfile.mkstemp(prefix=".a31-apex-",dir=src.parent); os.close(fd); tmp=pathlib.Path(tmpname)
   try:
    payload=extract_original(src,tmp); shutil.copystat(src,tmp,follow_symlinks=False)
    st=src.stat(follow_symlinks=False); os.chown(tmp,st.st_uid,st.st_gid,follow_symlinks=False)
    payload.update({"source":rel.as_posix(),"target":(rel.parent/dst.name).as_posix(),"source_sha256":sha256(src)})
    staged.append((src,dst,tmp,payload)); report["candidates"].append(payload)
   except Exception: tmp.unlink(missing_ok=True); raise
 except Exception as exc:
  for _,_,tmp,_ in staged: tmp.unlink(missing_ok=True)
  report["status"]="preflight_failed"; report["errors"].append(str(exc))
  a.output.write_text(json.dumps(report,indent=2)+"\n"); print(json.dumps(report,indent=2)); return 2
 if not a.apply:
  for _,_,tmp,_ in staged: tmp.unlink(missing_ok=True)
  report["status"]="dry_run_ready"; a.output.write_text(json.dumps(report,indent=2)+"\n"); print(json.dumps(report,indent=2)); return 0
 backup_root=a.backup_dir.resolve(); backup_root.mkdir(parents=True,exist_ok=True); touched=[]
 try:
  for src,dst,tmp,payload in staged:
   rel=src.relative_to(root); backup=backup_root/rel; backup.parent.mkdir(parents=True,exist_ok=True)
   shutil.copy2(src,backup,follow_symlinks=False)
   if sha256(backup)!=payload["source_sha256"]: raise RuntimeError("backup hash mismatch: "+str(rel))
   os.replace(tmp,dst); touched.append((src,dst,backup))
   if sha256(dst)!=payload["sha256"]: raise RuntimeError("post-write hash mismatch: "+str(rel))
   src.unlink()
   report["applied"].append({"source":rel.as_posix(),"target":dst.relative_to(root).as_posix(),"backup":backup.relative_to(backup_root).as_posix(),"sha256":payload["sha256"]})
  report["status"]="applied" if staged else ("skipped_uncompressed_candidates" if report["skipped"] else "no_candidates")
 except Exception as exc:
  rollback=[]
  for src,dst,backup in reversed(touched):
   try:
    dst.unlink(missing_ok=True)
    if backup.exists():
     shutil.copy2(backup,src)
     if sha256(src)!=sha256(backup): raise RuntimeError("restore hash mismatch")
   except Exception as e: rollback.append(str(src)+": "+str(e))
  for _,_,tmp,_ in staged: tmp.unlink(missing_ok=True)
  report["status"]="rolled_back" if not rollback else "rollback_failed"; report["errors"]=[str(exc)]+rollback
  a.output.write_text(json.dumps(report,indent=2)+"\n"); print(json.dumps(report,indent=2)); return 3
 a.output.write_text(json.dumps(report,indent=2)+"\n"); print(json.dumps(report,indent=2)); return 0
if __name__=="__main__": raise SystemExit(main())
