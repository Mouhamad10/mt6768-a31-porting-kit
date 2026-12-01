#!/usr/bin/env python3
"""Read-only audit of property contexts, init services and duplicate shared-library basenames."""
import pathlib,re,json,sys
root=pathlib.Path(sys.argv[1]); out=pathlib.Path(sys.argv[2])
files=[]; rules=[]; services=[]; libs={}
for p in root.rglob('*'):
 if not p.is_file(): continue
 n=p.name.lower()
 if 'property_context' in n:
  files.append(str(p))
  for ln,line in enumerate(p.read_text(errors='replace').splitlines(),1):
   s=line.strip()
   if s and not s.startswith('#'):
    cols=s.split()
    rules.append({'file':str(p),'line':ln,'text':s,'key':cols[0],'context':cols[1] if len(cols)>1 else None,'extra':cols[2:]})
 if p.suffix=='.rc':
  for ln,line in enumerate(p.read_text(errors='replace').splitlines(),1):
   m=re.match(r'\s*service\s+(\S+)\s+(.*)',line)
   if m: services.append({'name':m.group(1),'file':str(p),'line':ln,'command':m.group(2)})
 if p.suffix=='.so': libs.setdefault(p.name,[]).append(str(p))
# Exact line duplicates and repeated property keys are reported separately.
line_groups={}; key_groups={}
for r in rules:
 line_groups.setdefault(r['text'],[]).append(r)
 key_groups.setdefault(r['key'],[]).append(r)
exact_dup_lines={k:v for k,v in line_groups.items() if len(v)>1}
duplicate_keys={k:v for k,v in key_groups.items() if len(v)>1}
conflicting_keys={k:v for k,v in duplicate_keys.items() if len({x['context'] for x in v})>1}
service_groups={}
for s in services: service_groups.setdefault(s['name'],[]).append(s)
dup_services={k:v for k,v in service_groups.items() if len(v)>1}
dup_libs={k:v for k,v in libs.items() if len(v)>1}
report={'property_context_files':files,'property_context_rule_count':len(rules),'exact_duplicate_property_context_lines':exact_dup_lines,'repeated_property_context_keys':duplicate_keys,'repeated_keys_with_different_contexts':conflicting_keys,'property_context_rules_for_manual_overlap_review':rules,'duplicate_init_service_names':dup_services,'duplicate_library_basenames':dup_libs,'note':'Read-only inventory. Prefix/regex semantic overlaps and ELF SONAME/NEEDED resolution are not inferred; no files modified.'}
out.write_text(json.dumps(report,indent=2))
print(f'Audit written: {out}; property-context files={len(files)}, rules={len(rules)}, exact duplicate lines={len(exact_dup_lines)}, repeated keys={len(duplicate_keys)}, conflicting key contexts={len(conflicting_keys)}, duplicate services={len(dup_services)}, duplicate library basenames={len(dup_libs)}')
