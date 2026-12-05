#!/usr/bin/env python3
"""Evidence-driven system port triage with guarded, recipe-backed property edits only."""
import argparse, hashlib, json, pathlib, re, subprocess, sys
def sha(b): return hashlib.sha256(b).hexdigest()
def load_json(p): return json.loads(pathlib.Path(p).read_text(encoding="utf-8"))
def scan(text,db):
 hits=[];ids=set()
 for s in db.get("signatures",[]):
  try: matches=list(re.finditer(s["regex"],text,re.I|re.M))
  except (KeyError,re.error) as e: raise ValueError("invalid signature entry/regex: "+str(e))
  if matches:
   sid=s.get("id")
   if sid: ids.add(sid)
   hits.append({"id":sid,"name":s.get("name",sid),"severity":s.get("severity","info"),"count":len(matches),"samples":[text[m.start():text.find("\n",m.start()) if text.find("\n",m.start())>=0 else len(text)][:240] for m in matches[:3]],"meaning":s.get("meaning",""),"action":s.get("action",""),"fix":s.get("fix")})
 correlations=[c for c in db.get("correlations",[]) if all(i in ids for i in c.get("all",[]))]
 return hits,correlations,ids
def knowledge_candidates(db,ids):
 if not isinstance(db,dict) or db.get("schema")!="a31-gsi-patch-knowledge-v1" or not isinstance(db.get("patches"),list):
  raise ValueError("unsupported or malformed A31 patch knowledge base")
 target_model=db.get("target_context",{}).get("repository_target_model")
 found=[]
 for entry in db["patches"]:
  triggers=set(entry.get("trigger_signatures",[]))
  if not triggers:continue
  matched=triggers.issubset(ids) if entry.get("trigger_mode")=="all" else bool(triggers.intersection(ids))
  if not matched:continue
  source_model=entry.get("source_device_model")
  variant_match=(source_model is None or target_model is None or source_model==target_model)
  found.append({
   "id":entry.get("id"),"name":entry.get("name"),"subsystem":entry.get("subsystem"),
   "scope":entry.get("scope"),"status":"requires_human_evidence" if variant_match else "requires_target_variant_revalidation",
   "source_device_model":source_model,"target_device_model":target_model,"variant_match":variant_match,
   "automation_class":entry.get("automation_class","manual_review_only"),
   "matched_signatures":sorted(triggers.intersection(ids)),
   "conditions":entry.get("conditions",[]),
   "required_evidence":entry.get("required_evidence",[]),
   "validation":entry.get("validation",[]),
   "source_file":entry.get("source_file"),"source_section":entry.get("source_section"),
   "offsets":entry.get("offsets",[]),"security_note":entry.get("security_note"),
   "conflict_note":entry.get("conflict_note"),"auto_apply":False
  })
 return found
def recipe_ops(root,recipes,ids):
 ops=[];rejected=[];seen=set();root=root.resolve()
 for r in recipes.get("recipes",[]):
  rid=r.get("id","unnamed")
  try:
   if not set(r.get("trigger_signatures",[])).intersection(ids):continue
   path=r.get("path","");key=r.get("key","")
   typ=r.get("type")
   valid=(typ=="set_property" and re.fullmatch(r"[A-Za-z0-9_.-]+",key) and "value" in r) or (typ=="replace_exact" and isinstance(r.get("before_text"),str) and isinstance(r.get("after_text"),str) and r.get("before_text") and r.get("before_text")!=r.get("after_text"))
   if not valid or not path or not r.get("expected_sha256"):
    rejected.append({"recipe":rid,"reason":"malformed/unsupported; requires supported operation, relative path, SHA, trigger and operation fields"});continue
   p=(root/path).resolve()
   if not p.is_relative_to(root) or not p.is_file():
    rejected.append({"recipe":rid,"reason":"target missing or path escapes tree"});continue
   if p in seen:
    rejected.append({"recipe":rid,"reason":"duplicate target file; combine property operations in one recipe to avoid ambiguous preconditions"});continue
   before=p.read_bytes()
   if sha(before)!=r["expected_sha256"]:
    rejected.append({"recipe":rid,"reason":"SHA precondition mismatch"});continue
   seen.add(p);
   if typ=="set_property": op={"op":typ,"path":path,"key":key,"value":str(r["value"])}
   else:
    count=p.read_text(encoding="utf-8").count(r["before_text"])
    if count!=1:
     rejected.append({"recipe":rid,"reason":f"before_text must occur exactly once (found {count})"});continue
    op={"op":typ,"path":path,"before_text":r["before_text"],"after_text":r["after_text"]}
   op["expected_sha256"]=sha(before);op["recipe_id"]=rid;op["why"]=r.get("why","");ops.append(op)
  except (TypeError,ValueError,KeyError) as e: rejected.append({"recipe":rid,"reason":"invalid recipe data: "+str(e)})
 return ops,rejected
def main():
 a=argparse.ArgumentParser(description=__doc__);a.add_argument("log");a.add_argument("--tree");a.add_argument("--signatures",default=str(pathlib.Path(__file__).with_name("boot-signatures.json")));a.add_argument("--recipes");a.add_argument("--knowledge-base",default=str(pathlib.Path(__file__).resolve().parents[1]/"gsi"/"patch_knowledge.json"));a.add_argument("--target-profiles",default=str(pathlib.Path(__file__).resolve().parents[1]/"gsi"/"target_profiles.json"));a.add_argument("--report",default="port-engine-report.json");a.add_argument("--patch",default="port-engine-proposal.json");a.add_argument("--apply",action="store_true");a.add_argument("--rollback-manifest",default="port-engine-rollback.json");x=a.parse_args()
 if x.apply and (not x.tree or not x.recipes):a.error("--apply requires --tree and --recipes")
 text=pathlib.Path(x.log).read_text(encoding="utf-8",errors="replace");db=load_json(x.signatures);hits,corr,ids=scan(text,db);kb=load_json(x.knowledge_base);kb_hits=knowledge_candidates(kb,ids);profile_db=load_json(x.target_profiles);target_model=kb.get("target_context",{}).get("repository_target_model");target_profile=profile_db.get("profiles",{}).get(target_model,{});root=pathlib.Path(x.tree).resolve() if x.tree else None
 ops,rejected=recipe_ops(root,load_json(x.recipes),ids) if root and x.recipes else ([],[])
 patch={"schema":"a31-system-patch-v1","operations":[{k:v for k,v in o.items() if k in ("op","path","key","value","before_text","after_text","expected_sha256")} for o in ops]}
 report={"schema":"a31-port-engine-report-v1","log":str(pathlib.Path(x.log)),"target_profile":{"model":target_model,"soc":target_profile.get("soc"),"vendor_base":target_profile.get("vendor_base"),"kernel_baseline":target_profile.get("kernel_baseline"),"system_ext_layout":target_profile.get("system_ext_layout"),"system_partition_limit_bytes":target_profile.get("system_partition_limit_bytes"),"capacity_verified":target_profile.get("capacity_verified",False),"capacity_verification_scope":target_profile.get("capacity_verification_scope"),"capacity_source":target_profile.get("capacity_source"),"required_runtime_evidence":target_profile.get("required_runtime_evidence",[]),"flash_ready":False},"matched_signature_ids":sorted(ids),"diagnoses":hits,"correlations":corr,"repair_candidates":ops,"rejected_recipes":rejected,"patch_knowledge":{"schema":kb.get("schema"),"entry_count":len(kb.get("patches",[])),"rom_outcome_count":len(kb.get("rom_outcomes",[])),"known_failure_count":len(kb.get("known_failures",[])),"known_failure_notes":[{k:v for k,v in item.items() if k in ("id","symptom","result","source")} for item in kb.get("known_failures",[])],"rom_outcome_notes":[{k:v for k,v in item.items() if k in ("rom","result","notes")} for item in kb.get("rom_outcomes",[])],"target_model":kb.get("target_context",{}).get("repository_target_model"),"historical_source_model":kb.get("target_context",{}).get("historical_patch_source_model"),"matched_candidates":kb_hits,"policy":"review-only; knowledge-base entries never become patch operations"},"status":"REPAIR_CANDIDATES_READY" if ops else "DIAGNOSIS_ONLY","guardrails":["Unknown signatures remain diagnostic-only.","Knowledge-base matches are advisory and never auto-applied.","Recipes must explicitly match and hash-lock files.","Supported edits: property set and unique literal text replacement; both SHA-locked.","Review generated reports/proposals before applying.","system_ext layout comes from the selected target profile; do not infer a separate partition."]}
 pathlib.Path(x.report).write_text(json.dumps(report,indent=2)+"\n")
 if ops:pathlib.Path(x.patch).write_text(json.dumps(patch,indent=2)+"\n")
 print(f"Diagnoses: {len(hits)}; correlations: {len(corr)}; guarded candidates: {len(ops)}; rejected recipes: {len(rejected)}")
 if x.apply and ops:subprocess.run([sys.executable,str(pathlib.Path(__file__).with_name("system_patch.py")),"apply",str(root),x.patch,"--rollback-manifest",x.rollback_manifest],check=True)
 elif x.apply:print("Nothing eligible; tree unchanged.")
if __name__=="__main__":main()
