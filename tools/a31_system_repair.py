#!/usr/bin/env python3
"""Evidence-gated A31 system repair and compatibility rounds."""
from __future__ import annotations
import argparse, hashlib, json, os, pathlib, re, shutil, stat, subprocess, tempfile, zipfile
import xml.etree.ElementTree as ET
ROOT_KEYS=("system/etc/permissions/platform.xml","etc/permissions/platform.xml")
def sha256(path):
 h=hashlib.sha256()
 with pathlib.Path(path).open('rb') as f:
  for chunk in iter(lambda:f.read(1024*1024),b''): h.update(chunk)
 return h.hexdigest()
def find_platform_xml(root):
 found=[]
 for rel in ROOT_KEYS:
  p=root/rel
  if p.is_file(): found.append(p)
 if not found:
  for p in root.rglob('platform.xml'):
   if p.is_file() and p.parent.name=='permissions' and p.parent.parent.name=='etc': found.append(p)
 return sorted(set(found))
def ensure_inet_mapping(path,backup_dir=None):
 path=pathlib.Path(path); raw=path.read_bytes(); before=hashlib.sha256(raw).hexdigest()
 try: ET.fromstring(raw)
 except ET.ParseError as exc: return {"path":str(path),"status":"blocked-invalid-xml","error":str(exc),"before_sha256":before}
 text=raw.decode('utf-8')
 matches=list(re.finditer(r'<permission\b(?=[^>]*\bname\s*=\s*["\']android\.permission\.INTERNET["\'])[^>]*>(.*?)</permission\s*>',text,re.S))
 if len(matches)>1: return {"path":str(path),"status":"blocked-ambiguous-internet-blocks","count":len(matches),"before_sha256":before}
 if matches:
  block=matches[0]
  if re.search(r'<group\b(?=[^>]*\bgid\s*=\s*["\']inet["\'])[^>]*/?>',block.group(1)):
   return {"path":str(path),"status":"already-correct","before_sha256":before,"after_sha256":before}
  body=block.group(1); m=re.search(r'\n([ \t]*)<',body); indent=m.group(1) if m else '        '
  patched=text[:block.start(1)]+body.rstrip()+f'\n{indent}<group gid="inet"/>'+text[block.end(1):]
  action='added-inet-group-to-existing-internet-permission'
 else:
  close=list(re.finditer(r'</permissions\s*>',text))
  if len(close)!=1: return {"path":str(path),"status":"blocked-no-unique-permissions-root","before_sha256":before}
  tag=close[0]; m=re.search(r'\n([ \t]*)<',text[:tag.start()]); indent=m.group(1) if m else '    '
  add=f'{indent}<permission name="android.permission.INTERNET">\n{indent}    <group gid="inet"/>\n{indent}</permission>\n'
  patched=text[:tag.start()]+add+text[tag.start():]
  action='created-internet-permission-with-inet-group'
 try: ET.fromstring(patched.encode())
 except ET.ParseError as exc: return {"path":str(path),"status":"blocked-patch-invalid-xml","error":str(exc),"before_sha256":before}
 after=hashlib.sha256(patched.encode()).hexdigest()
 backup=None
 if backup_dir:
  backup_dir=pathlib.Path(backup_dir); backup_dir.mkdir(parents=True,exist_ok=True)
  backup=backup_dir/(path.name+'.'+before[:12]+'.bak'); shutil.copy2(path,backup)
 mode=stat.S_IMODE(path.stat().st_mode); fd,tmp=tempfile.mkstemp(prefix='.platform.xml.',dir=str(path.parent))
 try:
  with os.fdopen(fd,'wb') as out: out.write(patched.encode()); out.flush(); os.fsync(out.fileno())
  os.chmod(tmp,mode); os.replace(tmp,path)
 finally:
  if os.path.exists(tmp): os.unlink(tmp)
 return {"path":str(path),"status":"patched","action":action,"before_sha256":before,"after_sha256":after,"backup":str(backup) if backup else None}
def round1_linker(root):
 try:
  from linker_namespace_audit import scan
  result=scan(root)
 except Exception:
  configs=[str(p.relative_to(root)) for p in sorted(root.rglob('*')) if p.is_file() and (p.name.startswith('ld.config') or p.name=='linker.config.json')]
  result={"schema":"a31-linker-namespace-audit-v1","config_files":configs,"sections":[],"namespaces":[],"limitations":["Parser unavailable; inventory only."]}
 result['assessment']='review-only; no namespace search paths or links were rewritten'
 return result
def round2_hal(root,vendor_root=None):
 def read_vintf(base):
  entries=[]; errors=[]
  for p in sorted(base.rglob('*.xml')):
   rel=p.relative_to(base).as_posix()
   if 'vintf' not in rel.lower() and not p.name.lower().startswith(('manifest','compatibility_matrix')): continue
   kind='manifest' if 'manifest' in p.name.lower() else 'matrix' if 'compatibility_matrix' in p.name.lower() else 'unknown'
   try:
    doc=ET.parse(p).getroot()
    for h in doc.iter():
     if h.tag.split('}')[-1]!='hal': continue
     name=h.attrib.get('name') or next(((x.text or '').strip() for x in h if x.tag.split('}')[-1]=='name' and (x.text or '').strip()),None)
     if not name: continue
     versions=[(x.text or '').strip() for x in h if x.tag.split('}')[-1]=='version' and (x.text or '').strip()]
     fqnames=[(x.text or '').strip() for x in h if x.tag.split('}')[-1]=='fqname' and (x.text or '').strip()]
     tr=h.attrib.get('transport') or next(((x.text or '').strip() for x in h if x.tag.split('}')[-1]=='transport'),None)
     interfaces=[]
     for it in h:
      if it.tag.split('}')[-1]=='interface':
       interfaces.append({'name':it.attrib.get('name'),'instances':[(q.text or '').strip() for q in it if q.tag.split('}')[-1]=='instance']})
     entries.append({'file':rel,'package':h.attrib['name'],'format':h.attrib.get('format'),'transport':tr,'versions':versions,'fqnames':fqnames,'interfaces':interfaces})
   except (ET.ParseError,OSError) as exc: errors.append({'file':rel,'error':str(exc)})
  return entries,errors
 def relevant_so(base):
  rx=re.compile(r'(?i)(hal|vendor|audio|camera|radio|bluetooth|composer|sensor|power|light|gatekeeper|keymaster|gralloc|allocator|mapper|thermal|health|biometrics|fingerprint|gnss|vibrator|usb|wifi|wlan|drm|media|codec|graphics|egl|vulkan|hardware|@\d)')
  found=[]
  for p in sorted(base.rglob('*.so')):
   if not rx.search(p.name): continue
   item={'path':str(p.relative_to(base)),'basename':p.name,'sha256':None,'size':None,'elf_class':None,'machine':None,'soname':None,'needed':[],'readelf_status':'not-run'}
   # Android system images can contain dangling symlinks. Record them as evidence;
   # do not dereference/hash them and do not abort the complete audit.
   if p.is_symlink():
    item['symlink_target']=os.readlink(p)
    if not p.exists():
     item['readelf_status']='broken-symlink'
     found.append(item)
     continue
   try:
    if not p.is_file():
     item['readelf_status']='not-a-regular-file'
     found.append(item)
     continue
    item['sha256']=sha256(p); item['size']=p.stat().st_size
    r=subprocess.run(['readelf','-h','-d',str(p)],capture_output=True,text=True,timeout=20)
    if r.returncode==0:
     m=re.search(r'^\s*Class:\s*(.+)$',r.stdout,re.M); item['elf_class']=m.group(1).strip() if m else None
     m=re.search(r'^\s*Machine:\s*(.+)$',r.stdout,re.M); item['machine']=m.group(1).strip() if m else None
     m=re.search(r'\(SONAME\).*\[(.*?)\]',r.stdout); item['soname']=m.group(1) if m else None
     item['needed']=re.findall(r'\(NEEDED\).*\[(.*?)\]',r.stdout); item['readelf_status']='ok'
    else:
     item['readelf_status']='not-elf-or-readelf-error'; item['readelf_error']=r.stderr[-500:]
   except (OSError,subprocess.SubprocessError) as exc:
    item['readelf_status']='file-read-error'; item['readelf_error']=str(exc)
   found.append(item)
  return found

 root=pathlib.Path(root)
 target_vintf,target_vintf_errors=read_vintf(root)
 target_rc=[]
 for p in root.rglob('*.rc'):
  try:
   for n,line in enumerate(p.read_text(errors='replace').splitlines(),1):
    m=re.match(r'\s*service\s+(\S+)\s+(.*)',line)
    if m and re.search(r'(?i)(hal|vendor|audio|camera|radio|bluetooth|composer|sensor|power|light|gatekeeper|keymaster|thermal|health|fingerprint|gnss|vibrator|wifi)',m.group(1)+' '+m.group(2)):
     target_rc.append({'file':str(p.relative_to(root)),'line':n,'service':m.group(1),'command':m.group(2)})
  except OSError: pass
 target_so=relevant_so(root)
 result={'schema':'a31-hal-compat-evidence-v2','target_vintf':target_vintf,'target_vintf_errors':target_vintf_errors,'target_hal_elf':target_so,'target_init_services':target_rc,'vendor_comparison':None,'linker_comparison':None,'actions_taken':[],'assessment':'read-only system/vendor evidence; no HAL binary was copied or replaced'}
 if vendor_root:
  vendor_root=pathlib.Path(vendor_root).resolve()
  if not vendor_root.is_dir(): raise ValueError('--vendor-tree must be an extracted directory')
  vendor_vintf,vendor_vintf_errors=read_vintf(vendor_root)
  vendor_so=relevant_so(vendor_root)
  target_manifest=[x for x in target_vintf if x.get('kind')=='manifest']
  vendor_manifest=[x for x in vendor_vintf if x.get('kind')=='manifest']
  def vintf_key(x): return (x['package'],tuple(x['versions']),x.get('transport'),tuple(x['fqnames']))
  target_keys={vintf_key(x) for x in target_manifest}
  vendor_keys={vintf_key(x) for x in vendor_manifest}
  target_names={x['basename'] for x in target_so}; vendor_names={x['basename'] for x in vendor_so}
  target_sonames={x['soname'] for x in target_so if x['soname']}; vendor_sonames={x['soname'] for x in vendor_so if x['soname']}
  providers={p.name for p in root.rglob('*.so')}|{p.name for p in vendor_root.rglob('*.so')}
  unresolved=[]
  for scope,libs in (('system',target_so),('vendor',vendor_so)):
   for lib in libs:
    for needed in lib['needed']:
     if needed not in providers: unresolved.append({'object':lib['path'],'needed':needed,'scope':scope,'status':'basename-not-found-in-either-tree'})
  result['vendor_comparison']={'vendor_vintf':vendor_vintf,'vendor_vintf_errors':vendor_vintf_errors,'vendor_hal_elf':vendor_so,
   'system_only_vintf':[{'package':x[0],'versions':list(x[1]),'transport':x[2],'fqnames':list(x[3])} for x in sorted(target_keys-vendor_keys,key=repr)],
   'vendor_only_manifest_hal':[{'package':x[0],'versions':list(x[1]),'transport':x[2],'fqnames':list(x[3])} for x in sorted(vendor_keys-target_keys,key=repr)],
   'system_hal_library_basenames_missing_from_vendor':sorted(target_names-vendor_names),
   'vendor_hal_library_basenames_missing_from_system':sorted(vendor_names-target_names),
   'system_sonames_missing_from_vendor':sorted(target_sonames-vendor_sonames),
   'vendor_sonames_missing_from_system':sorted(vendor_sonames-target_sonames),
   'needed_basename_unresolved':unresolved[:1000],'needed_basename_unresolved_count':len(unresolved)}
  sys_link=round1_linker(root); ven_link=round1_linker(vendor_root)
  result['linker_comparison']={'system_config_files':sys_link.get('config_files',[]),'vendor_config_files':ven_link.get('config_files',[]),
   'system_namespace_sections':[x.get('section') for x in sys_link.get('sections',[]) if str(x.get('section','')).startswith('namespace.')],
   'vendor_namespace_sections':[x.get('section') for x in ven_link.get('sections',[]) if str(x.get('section','')).startswith('namespace.')],
   'limitations':['Static section comparison only; namespace selection, properties and runtime linker visibility are not resolved.']}
 result['limitations']=['ELF DT_NEEDED matching is basename-only and does not prove namespace visibility, symbol-version compatibility or loadability.','VINTF is a static declaration comparison, not a full compatibility-matrix solver.','No HAL binary, init service, SELinux rule or linker directive was changed. A runtime fix requires exact boot logs and interface-specific evidence.']
 return result

def round3_apex_bpf(root,kernel_config=None,kernel_defconfig=None):
 apex=[]
 for p in sorted(root.rglob('*')):
  if p.is_file() and (p.suffix.lower() in ('.apex','.capex') or p.name.endswith('_compressed.apex')):
   item={'path':str(p.relative_to(root)),'size':p.stat().st_size,'sha256':sha256(p),'container':'unknown','status':'opaque'}
   if zipfile.is_zipfile(p):
    try:
     with zipfile.ZipFile(p) as z:
      names=z.namelist(); item['members']=[n for n in names if n in ('apex_manifest.pb','apex_payload.img','apex_pubkey','original_apex')]
      if p.suffix.lower()=='.capex' or 'original_apex' in names:
       item['container']='capex'; item['status']='wrapper-present' if names.count('original_apex')==1 else 'malformed-wrapper'
      else:
       item['container']='apex'; need=('apex_manifest.pb','apex_payload.img','apex_pubkey')
       item['status']='structurally-complete' if all(names.count(n)==1 for n in need) else 'incomplete'
    except (OSError,zipfile.BadZipFile,RuntimeError) as exc: item['error']=str(exc)
   apex.append(item)
 bpf=[]
 for p in sorted(root.rglob('*')):
  if not p.is_file(): continue
  rel=p.relative_to(root).as_posix().lower()
  if p.suffix.lower() in ('.o','.bpf') and ('bpf' in rel or '/bpf/' in '/'+rel):
   item={'path':str(p.relative_to(root)),'extension':p.suffix.lower(),'size':p.stat().st_size,'sha256':sha256(p),'elf':False,'machine':None,'elf_class':None,'sections':[]}
   try:
    with p.open('rb') as f: item['elf']=f.read(4)==b'\x7fELF'
    if item['elf']:
     r=subprocess.run(['readelf','-h','-S',str(p)],capture_output=True,text=True,timeout=20)
     m=re.search(r'^\s*Machine:\s*(.+)
   except (OSError,subprocess.SubprocessError) as exc: item['error']=str(exc)
   bpf.append(item)
 keys=('CONFIG_BPF','CONFIG_BPF_SYSCALL','CONFIG_BPF_JIT','CONFIG_BPF_JIT_ALWAYS_ON','CONFIG_CGROUP_BPF','CONFIG_NET_CLS_BPF','CONFIG_NET_ACT_BPF','CONFIG_BPF_EVENTS','CONFIG_BPF_LSM','CONFIG_DEBUG_INFO_BTF','CONFIG_HAVE_EBPF_JIT','CONFIG_NETFILTER_XT_MATCH_BPF')
 def parse_config(path,missing):
  data=pathlib.Path(path).read_text(errors='replace'); values={}
  for k in keys:
   m=re.search(rf'(?m)^{re.escape(k)}=(.*)$',data)
   values[k]=m.group(1) if m else ('not-set' if f'# {k} is not set' in data else missing)
  return values
 config={}; defconfig={}; blockers=[]; reference_gaps=[]
 if kernel_config:
  cfg=pathlib.Path(kernel_config)
  if not cfg.is_file(): raise ValueError('--kernel-config does not exist')
  config=parse_config(cfg,'unknown')
  if config.get('CONFIG_BPF')!='y' or config.get('CONFIG_BPF_SYSCALL')!='y': blockers.append('exact kernel config does not explicitly enable CONFIG_BPF and CONFIG_BPF_SYSCALL')
 if kernel_defconfig:
  cfg=pathlib.Path(kernel_defconfig)
  if not cfg.is_file(): raise ValueError('--kernel-defconfig does not exist')
  defconfig={'path':str(cfg),'sha256':sha256(cfg),'values':parse_config(cfg,'not-present-in-defconfig'),'is_final_build_config':False}
  if defconfig['values'].get('CONFIG_NET_ACT_BPF')=='not-set': reference_gaps.append('CONFIG_NET_ACT_BPF is disabled in the selected A31 defconfig')
  if defconfig['values'].get('CONFIG_DEBUG_INFO_BTF')=='not-present-in-defconfig': reference_gaps.append('CONFIG_DEBUG_INFO_BTF is not present in the selected A31 defconfig')
 assessment=('exact built config inspected; runtime verifier/helper/map compatibility still requires booted-kernel evidence' if kernel_config else
  'A31 build defconfig reference inspected; not the final generated .config and not proof of booted-kernel features' if kernel_defconfig else
  'BLOCKED: neither exact target .config nor reference defconfig supplied')
 return {'schema':'a31-apex-bpf-compat-evidence-v2','apex_capex':apex,'bpf_objects':bpf,'kernel_config':config,'kernel_config_supplied':bool(kernel_config),
  'kernel_defconfig':defconfig,'kernel_defconfig_supplied':bool(kernel_defconfig),'reference_defconfig_gaps':reference_gaps,
  'bpf_assessment':assessment,'apex_assessment':'container structure only; signatures, payload ABI, activation and rollback are not verified','blockers':blockers,
  'limitations':['Signed APEX/CAPEX payloads are never rewritten; changing them invalidates signature/AVB trust.','A defconfig is only the input to Kconfig; the generated .config may differ after dependency resolution, fragments and build flags.','BPF objects require exact booted kernel verifier features, helper IDs, map types, BTF/CO-RE and SELinux policy; a GSI system image cannot patch the kernel.','No kernel object, APEX or CAPEX was modified.']}
,r.stdout,re.M); item['machine']=m.group(1).strip() if m else None
     m=re.search(r'^\s*Class:\s*(.+)
   except (OSError,subprocess.SubprocessError) as exc: item['error']=str(exc)
   bpf.append(item)
 keys=('CONFIG_BPF','CONFIG_BPF_SYSCALL','CONFIG_BPF_JIT','CONFIG_BPF_JIT_ALWAYS_ON','CONFIG_CGROUP_BPF','CONFIG_NET_CLS_BPF','CONFIG_NET_ACT_BPF','CONFIG_BPF_EVENTS','CONFIG_BPF_LSM','CONFIG_DEBUG_INFO_BTF','CONFIG_HAVE_EBPF_JIT','CONFIG_NETFILTER_XT_MATCH_BPF')
 def parse_config(path,missing):
  data=pathlib.Path(path).read_text(errors='replace'); values={}
  for k in keys:
   m=re.search(rf'(?m)^{re.escape(k)}=(.*)$',data)
   values[k]=m.group(1) if m else ('not-set' if f'# {k} is not set' in data else missing)
  return values
 config={}; defconfig={}; blockers=[]; reference_gaps=[]
 if kernel_config:
  cfg=pathlib.Path(kernel_config)
  if not cfg.is_file(): raise ValueError('--kernel-config does not exist')
  config=parse_config(cfg,'unknown')
  if config.get('CONFIG_BPF')!='y' or config.get('CONFIG_BPF_SYSCALL')!='y': blockers.append('exact kernel config does not explicitly enable CONFIG_BPF and CONFIG_BPF_SYSCALL')
 if kernel_defconfig:
  cfg=pathlib.Path(kernel_defconfig)
  if not cfg.is_file(): raise ValueError('--kernel-defconfig does not exist')
  defconfig={'path':str(cfg),'sha256':sha256(cfg),'values':parse_config(cfg,'not-present-in-defconfig'),'is_final_build_config':False}
  if defconfig['values'].get('CONFIG_NET_ACT_BPF')=='not-set': reference_gaps.append('CONFIG_NET_ACT_BPF is disabled in the selected A31 defconfig')
  if defconfig['values'].get('CONFIG_DEBUG_INFO_BTF')=='not-present-in-defconfig': reference_gaps.append('CONFIG_DEBUG_INFO_BTF is not present in the selected A31 defconfig')
 assessment=('exact built config inspected; runtime verifier/helper/map compatibility still requires booted-kernel evidence' if kernel_config else
  'A31 build defconfig reference inspected; not the final generated .config and not proof of booted-kernel features' if kernel_defconfig else
  'BLOCKED: neither exact target .config nor reference defconfig supplied')
 return {'schema':'a31-apex-bpf-compat-evidence-v2','apex_capex':apex,'bpf_objects':bpf,'kernel_config':config,'kernel_config_supplied':bool(kernel_config),
  'kernel_defconfig':defconfig,'kernel_defconfig_supplied':bool(kernel_defconfig),'reference_defconfig_gaps':reference_gaps,
  'bpf_assessment':assessment,'apex_assessment':'container structure only; signatures, payload ABI, activation and rollback are not verified','blockers':blockers,
  'limitations':['Signed APEX/CAPEX payloads are never rewritten; changing them invalidates signature/AVB trust.','A defconfig is only the input to Kconfig; the generated .config may differ after dependency resolution, fragments and build flags.','BPF objects require exact booted kernel verifier features, helper IDs, map types, BTF/CO-RE and SELinux policy; a GSI system image cannot patch the kernel.','No kernel object, APEX or CAPEX was modified.']}
,r.stdout,re.M); item['elf_class']=m.group(1).strip() if m else None
     item['sections']=re.findall(r'\]\s+(\S+)\s+(?:PROGBITS|NOBITS|SYMTAB|STRTAB|RELA|REL|NOTE|NULL)',r.stdout)
     item['is_ebpf_elf']=bool(item['machine'] and 'BPF' in item['machine'].upper())
   except (OSError,subprocess.SubprocessError) as exc: item['error']=str(exc)
   bpf.append(item)
 keys=('CONFIG_BPF','CONFIG_BPF_SYSCALL','CONFIG_BPF_JIT','CONFIG_BPF_JIT_ALWAYS_ON','CONFIG_CGROUP_BPF','CONFIG_NET_CLS_BPF','CONFIG_NET_ACT_BPF','CONFIG_BPF_EVENTS','CONFIG_BPF_LSM','CONFIG_DEBUG_INFO_BTF','CONFIG_HAVE_EBPF_JIT','CONFIG_NETFILTER_XT_MATCH_BPF')
 def parse_config(path,missing):
  data=pathlib.Path(path).read_text(errors='replace'); values={}
  for k in keys:
   m=re.search(rf'(?m)^{re.escape(k)}=(.*)$',data)
   values[k]=m.group(1) if m else ('not-set' if f'# {k} is not set' in data else missing)
  return values
 config={}; defconfig={}; blockers=[]; reference_gaps=[]
 if kernel_config:
  cfg=pathlib.Path(kernel_config)
  if not cfg.is_file(): raise ValueError('--kernel-config does not exist')
  config=parse_config(cfg,'unknown')
  if config.get('CONFIG_BPF')!='y' or config.get('CONFIG_BPF_SYSCALL')!='y': blockers.append('exact kernel config does not explicitly enable CONFIG_BPF and CONFIG_BPF_SYSCALL')
 if kernel_defconfig:
  cfg=pathlib.Path(kernel_defconfig)
  if not cfg.is_file(): raise ValueError('--kernel-defconfig does not exist')
  defconfig={'path':str(cfg),'sha256':sha256(cfg),'values':parse_config(cfg,'not-present-in-defconfig'),'is_final_build_config':False}
  if defconfig['values'].get('CONFIG_NET_ACT_BPF')=='not-set': reference_gaps.append('CONFIG_NET_ACT_BPF is disabled in the selected A31 defconfig')
  if defconfig['values'].get('CONFIG_DEBUG_INFO_BTF')=='not-present-in-defconfig': reference_gaps.append('CONFIG_DEBUG_INFO_BTF is not present in the selected A31 defconfig')
 assessment=('exact built config inspected; runtime verifier/helper/map compatibility still requires booted-kernel evidence' if kernel_config else
  'A31 build defconfig reference inspected; not the final generated .config and not proof of booted-kernel features' if kernel_defconfig else
  'BLOCKED: neither exact target .config nor reference defconfig supplied')
 return {'schema':'a31-apex-bpf-compat-evidence-v2','apex_capex':apex,'bpf_objects':bpf,'kernel_config':config,'kernel_config_supplied':bool(kernel_config),
  'kernel_defconfig':defconfig,'kernel_defconfig_supplied':bool(kernel_defconfig),'reference_defconfig_gaps':reference_gaps,
  'bpf_assessment':assessment,'apex_assessment':'container structure only; signatures, payload ABI, activation and rollback are not verified','blockers':blockers,
  'limitations':['Signed APEX/CAPEX payloads are never rewritten; changing them invalidates signature/AVB trust.','A defconfig is only the input to Kconfig; the generated .config may differ after dependency resolution, fragments and build flags.','BPF objects require exact booted kernel verifier features, helper IDs, map types, BTF/CO-RE and SELinux policy; a GSI system image cannot patch the kernel.','No kernel object, APEX or CAPEX was modified.']}

def main():
 ap=argparse.ArgumentParser(description=__doc__); ap.add_argument('tree'); ap.add_argument('--apply-safe-inet',action='store_true'); ap.add_argument('--backup-dir'); ap.add_argument('--vendor-tree'); ap.add_argument('--kernel-config'); ap.add_argument('--kernel-defconfig'); ap.add_argument('--report-dir',default='a31-repair-reports'); args=ap.parse_args()
 root=pathlib.Path(args.tree).resolve()
 if not root.is_dir(): raise SystemExit('tree must be an extracted directory')
 out=pathlib.Path(args.report_dir); out.mkdir(parents=True,exist_ok=True)
 inet=[]
 for p in find_platform_xml(root):
  inet.append(ensure_inet_mapping(p,args.backup_dir) if args.apply_safe_inet else {'path':str(p),'status':'dry-run-not-applied','sha256':sha256(p)})
 if not inet: inet=[{'status':'blocked-platform-xml-not-found','searched':list(ROOT_KEYS)}]
 linker=round1_linker(root); hal=round2_hal(root,args.vendor_tree); ab=round3_apex_bpf(root,args.kernel_config,args.kernel_defconfig)
 reports={'01-inet-linker.json':{'schema':'a31-round1-inet-linker-v1','inet':inet,'linker':linker,'changes':sum(x.get('status')=='patched' for x in inet)},'02-hal-vintf.json':hal,'03-apex-bpf.json':ab}
 for name,data in reports.items(): (out/name).write_text(json.dumps(data,indent=2)+'\n')
 summary={'schema':'a31-system-repair-rounds-v1','rounds':[{'round':1,'scope':['INET permission mapping','linker namespaces'],'status':'patched' if any(x.get('status')=='patched' for x in inet) else 'audit-only-or-already-correct','report':'01-inet-linker.json'},{'round':2,'scope':['HAL','VINTF','ELF/vendor evidence'],'status':'evidence-only-no-binary-copy','report':'02-hal-vintf.json'},{'round':3,'scope':['APEX/CAPEX','BPF system objects/kernel config'],'status':'evidence-only-no-signed-payload-or-kernel-modification','report':'03-apex-bpf.json'}],'inet':inet,'linker_config_count':len(linker.get('config_files',[])),'hal_vintf_entries':len(hal.get('target_vintf',[])),'apex_capex_count':len(ab['apex_capex']),'bpf_object_count':len(ab['bpf_objects']),'kernel_config_supplied':bool(args.kernel_config),'kernel_defconfig_supplied':bool(args.kernel_defconfig),'reference_defconfig_gaps':ab.get('reference_defconfig_gaps',[]),'safety':'Only idempotent INTERNET -> inet platform.xml mapping may be modified. HAL libraries, linker namespace directives, signed APEX/CAPEX payloads and kernel/BPF code are not changed without matching donor/kernel evidence.'}
 (out/'summary.json').write_text(json.dumps(summary,indent=2)+'\n'); print(json.dumps(summary,indent=2))
if __name__=='__main__': main()
