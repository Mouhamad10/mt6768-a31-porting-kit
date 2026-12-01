#!/usr/bin/env python3
"""Read-only audit of property_contexts, init services and duplicate ELF library names."""
import pathlib,re,json,sys,hashlib,subprocess
root=pathlib.Path(sys.argv[1])
out=pathlib.Path(sys.argv[2])
files=[]; rules=[]; services=[]; libs={}
for p in root.rglob('*'):
 if not p.is_file(): continue
 n=p.name.lower()
 if 'property_context' in n:
  files.append(str(p))
  for ln,line in enumerate(p.read_text(errors='replace').splitlines(),1):
   s=line.strip()
   if s and not s.startswith('#'): rules.append({'file':str(p),'line':ln,'text':s})
 if p.suffix=='.rc':
  for ln,line in enumerate(p.read_text(errors='replace').splitlines(),1):
   m=re.match(r'\s*service\s+(\S+)\s+(.*)',line)
   if m: services.append({'name':m.group(1),'file':str(p),'line':ln,'command':m.group(2)})
 if p.suffix=='.so':
  libs.setdefault(p.name,[]).append(str(p))
# Conservative exact duplicate rule-text detection; overlaps/prefixes flagged separately for manual review.
dups={}
for r in rules: dups.setdefault(r['text'],[]).append(r)
dup_rules={k:v for k,v in dups.items() if len(v)>1}
service_groups={}
for s in services: service_groups.setdefault(s['name'],[]).append(s)
dup_services={k:v for k,v in service_groups.items() if len(v)>1}
dup_libs={k:v for k,v in libs.items() if len(v)>1}
report={'property_context_files':files,'property_context_rule_count':len(rules),'exact_duplicate_property_context_lines':dup_rules,'property_context_rules_for_manual_overlap_review':rules,'duplicate_init_service_names':dup_services,'duplicate_library_basenames':dup_libs,'note':'Read-only inventory. Property-context prefix/regex overlap semantics are not auto-resolved; no files modified.'}
out.write_text(json.dumps(report,indent=2))
print(f"Audit written: {out}; property-context files={len(files)}, rules={len(rules)}, exact duplicate rules={len(dup_rules)}, duplicate service names={len(dup_services)}, duplicate library basenames={len(dup_libs)}")
