#!/usr/bin/env python3
"""Read-only structural audit of Android APEX/CAPEX containers; never rewrites payloads."""
import argparse, hashlib, json, pathlib, zipfile

def digest_file(path):
    h=hashlib.sha256()
    with open(path,'rb') as stream:
        for chunk in iter(lambda:stream.read(1024*1024),b''):h.update(chunk)
    return h.hexdigest()

def digest(data):
    return hashlib.sha256(data).hexdigest()

def member_digest(z, info, cap=4*1024*1024):
    if info.file_size>cap:return None
    h=hashlib.sha256();total=0
    with z.open(info) as stream:
        for chunk in iter(lambda:stream.read(1024*1024),b""):
            total+=len(chunk)
            if total>cap:return None
            h.update(chunk)
    return h.hexdigest()

def inspect_one(path):
    path=pathlib.Path(path)
    item={"path":str(path),"size":path.stat().st_size,"sha256":None,"container":"unknown","status":"opaque","members":[],"errors":[]}
    item["sha256"]=digest_file(path)
    if not zipfile.is_zipfile(path):
        item["errors"].append("not a readable ZIP-based APEX/CAPEX container")
        return item
    try:
        with zipfile.ZipFile(path) as z:
            infos=[i for i in z.infolist() if not i.is_dir()]
            names=[i.filename for i in infos]
            item["members"]=[{"name":i.filename,"size":i.file_size,"sha256":member_digest(z,i) if pathlib.PurePosixPath(i.filename).name in ("apex_manifest.pb","apex_pubkey","apex_build_info.pb","AndroidManifest.xml","original_apex") else None} for i in infos[:500]]
            if path.suffix.lower()==".capex" or "original_apex" in names:
                item["container"]="capex"
                original=[i for i in infos if pathlib.PurePosixPath(i.filename).name=="original_apex"]
                item["status"]="compressed-apex-wrapper" if len(original)==1 else "malformed-capex"
                if len(original)!=1:item["errors"].append("CAPEX must contain exactly one original_apex member")
            else:
                item["container"]="apex"
                manifest=[i for i in infos if pathlib.PurePosixPath(i.filename).name=="apex_manifest.pb"]
                payload=[i for i in infos if pathlib.PurePosixPath(i.filename).name=="apex_payload.img"]
                pubkey=[i for i in infos if pathlib.PurePosixPath(i.filename).name=="apex_pubkey"]
                item["apex_manifest_present"]=len(manifest)==1
                item["payload_present"]=len(payload)==1
                item["public_key_present"]=len(pubkey)==1
                item["status"]="structurally-complete" if len(manifest)==len(payload)==len(pubkey)==1 else "incomplete-apex"
                if len(manifest)!=1:item["errors"].append("expected exactly one apex_manifest.pb")
                if len(payload)!=1:item["errors"].append("expected exactly one apex_payload.img")
                if len(pubkey)!=1:item["errors"].append("expected exactly one apex_pubkey")
    except (OSError,zipfile.BadZipFile,RuntimeError) as exc:
        item["errors"].append(str(exc))
    return item

def audit_tree(root):
    root=pathlib.Path(root).resolve()
    if not root.is_dir():raise ValueError("APEX audit root must be a directory")
    paths=sorted(p for p in root.rglob("*") if p.is_file() and (p.suffix.lower() in (".apex",".capex") or p.name.endswith("_compressed.apex")))
    items=[inspect_one(p) for p in paths]
    return {"schema":"a31-apex-audit-v1","root":str(root),"count":len(items),"items":items,
            "limitations":["Container structure only; cryptographic signature verification is not performed.",
                           "Payload filesystem and ELF dependencies are not extracted or inferred.",
                           "No APEX is copied, replaced, decompressed to disk, or modified."]}

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("tree");p.add_argument("--report",default="apex-audit.json");a=p.parse_args()
    result=audit_tree(a.tree);pathlib.Path(a.report).write_text(json.dumps(result,indent=2)+"\n");print(json.dumps(result,indent=2))
if __name__=="__main__":main()
