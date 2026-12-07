#!/usr/bin/env python3
"""Evidence-gated A31 system repair and compatibility rounds."""
from __future__ import annotations
import argparse, hashlib, io, json, os, pathlib, re, shutil, stat, subprocess, tempfile, zipfile
import xml.etree.ElementTree as ET
ROOT_KEYS=("system/etc/permissions/platform.xml","etc/permissions/platform.xml")
def sha256(path):
 h=hashlib.sha256()
 with pathlib.Path(path).open('rb') as f:
  for chunk in iter(lambda:f.read(1024*1024),b''): h.update(chunk)
 return h.hexdigest()
_APEX_PAYLOAD_CACHE={}
def scan_apex_payloads(root):
 root=pathlib.Path(root).resolve(); key=str(root)
 if key in _APEX_PAYLOAD_CACHE: return _APEX_PAYLOAD_CACHE[key]
 providers={}; configs=[]; linker_sections=[]; errors=[]; scanned=0; candidates=0
 def add_mounted_payload(apex_name,payload_stream):
  nonlocal scanned
  with tempfile.TemporaryDirectory(prefix='a31-apex-payload-') as td:
   td=pathlib.Path(td); payload=td/'apex_payload.img'; mountpoint=td/'mnt'; mountpoint.mkdir()
   with payload.open('wb') as out:
    shutil.copyfileobj(payload_stream,out)
   mounted=False; mount_errors=[]; mounted_fs=None
   for fs,opts in (('ext4','loop,ro,noload,nosuid,nodev,noexec'),('erofs','loop,ro,nosuid,nodev,noexec')):
    q=subprocess.run(['mount','-t',fs,'-o',opts,str(payload),str(mountpoint)],capture_output=True,text=True,timeout=60)
    if q.returncode==0:
     mounted=True; mounted_fs=fs; break
    mount_errors.append({'fs':fs,'stderr':q.stderr[-300:]})
   if not mounted:
    if len(errors)<100: errors.append({'apex':apex_name,'status':'payload-mount-failed','attempts':mount_errors})
    return
   scanned+=1
   try:
    seen_mount=set(); has_linker_config=False
    for current,dirs,files in os.walk(mountpoint,followlinks=True):
     real=os.path.realpath(current)
     if real in seen_mount:
      dirs[:]=[]
      continue
     seen_mount.add(real)
     for name in files:
      p=pathlib.Path(current)/name
      rel=p.relative_to(mountpoint).as_posix()
      if name.endswith('.so') and p.is_file():
       parts=set(p.relative_to(mountpoint).parts)
       abi='64-bit' if 'lib64' in parts else '32-bit' if 'lib' in parts else 'unknown'
       providers.setdefault(abi,set()).add(name)
      if name.startswith('ld.config') or name in ('linker.config','linker.config.json'):
       has_linker_config=True
       configs.append({'apex':apex_name,'path':rel,'filesystem':mounted_fs})
    if has_linker_config:
     try:
      from linker_namespace_audit import scan
      parsed=scan(mountpoint)
      for sec in parsed.get('sections',[]):
       item=dict(sec); item['source_apex']=apex_name; linker_sections.append(item)
     except Exception as exc:
      if len(errors)<100: errors.append({'apex':apex_name,'status':'linker-parser-failed','error':str(exc)})
   finally:
    try:
     um=subprocess.run(['umount',str(mountpoint)],capture_output=True,text=True,timeout=30)
     if um.returncode!=0:
      lazy=subprocess.run(['umount','-l',str(mountpoint)],capture_output=True,text=True,timeout=30)
      if lazy.returncode!=0 and len(errors)<100:
       errors.append({'apex':apex_name,'status':'payload-unmount-failed','stderr':(um.stderr+' '+lazy.stderr)[-500:]})
    except (OSError,subprocess.SubprocessError) as exc:
     if len(errors)<100: errors.append({'apex':apex_name,'status':'payload-unmount-failed','error':str(exc)})
 seen_root=set()
 for current,dirs,files in os.walk(root,followlinks=True):
  real=os.path.realpath(current)
  if real in seen_root:
   dirs[:]=[]
   continue
  seen_root.add(real)
  for name in files:
   if not (name.endswith('.apex') or name.endswith('.capex')): continue
   p=pathlib.Path(current)/name
   try:
    with zipfile.ZipFile(p) as outer:
     names=set(outer.namelist())
     if 'apex_payload.img' in names:
      candidates+=1
      with outer.open('apex_payload.img') as src:
       add_mounted_payload(name,src)
     elif 'original_apex' in names:
      with outer.open('original_apex') as original:
       with tempfile.SpooledTemporaryFile(max_size=32*1024*1024) as inner_data:
        shutil.copyfileobj(original,inner_data); inner_data.seek(0)
        with zipfile.ZipFile(inner_data) as inner:
         if 'apex_payload.img' in inner.namelist():
          candidates+=1
          with inner.open('apex_payload.img') as src:
           add_mounted_payload(name,src)
   except (OSError,zipfile.BadZipFile,RuntimeError,subprocess.SubprocessError) as exc:
    if len(errors)<100: errors.append({'apex':name,'status':'payload-read-failed','error':str(exc)})
 result={'candidate_payloads':candidates,'mounted_payloads':scanned,
  'providers_by_abi':{abi:sorted(names) for abi,names in providers.items()},
  'linker_config_files':configs,'runtime_linker_sections':linker_sections,'errors':errors}
 _APEX_PAYLOAD_CACHE[key]=result
 return result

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
 root=pathlib.Path(root)
 try:
  from linker_namespace_audit import scan
  result=scan(root)
 except Exception as exc:
  result={"schema":"a31-linker-namespace-audit-v1","config_files":[],"sections":[],"namespaces":[],"limitations":[f"Parser unavailable: {exc}"]}
 # The system/vendor roots can contain symlinked etc/ directories. Discover configs
 # through a symlink-aware walk even when the parser's pathlib traversal misses them.
 discovered=[]; seen=set()
 for current,dirs,files in os.walk(root,followlinks=True):
  real=os.path.realpath(current)
  if real in seen:
   dirs[:]=[]
   continue
  seen.add(real)
  for name in files:
   if name.startswith("ld.config") or name=="linker.config.json":
    p=pathlib.Path(current)/name
    if p.is_file(): discovered.append(str(p.relative_to(root)))
 apex=scan_apex_payloads(root)
 apex_config_paths=[f"apex/{x['apex']}/{x['path']}" for x in apex.get('linker_config_files',[])]
 result["config_files"]=sorted(set(result.get("config_files",[]))|set(discovered)|set(apex_config_paths))
 result["sections"]=list(result.get("sections",[]))+[dict(x,source='runtime-apex') for x in apex.get('runtime_linker_sections',[])]
 result["apex_payload_scan"]={'candidate_payloads':apex.get('candidate_payloads',0),'mounted_payloads':apex.get('mounted_payloads',0),
  'linker_config_files':apex.get('linker_config_files',[]),'runtime_linker_sections':apex.get('runtime_linker_sections',[]),'errors':apex.get('errors',[])}
 result["assessment"]="read-only extracted-tree plus mounted APEX payload linker inventory; no namespace search paths or links were rewritten"
 return result

def round2_hal(root,vendor_root=None):
 def walk_files(base):
  seen=set()
  for current,dirs,files in os.walk(base,followlinks=True):
   real=os.path.realpath(current)
   if real in seen:
    dirs[:]=[]
    continue
   seen.add(real)
   for name in files:
    yield pathlib.Path(current)/name
 def read_vintf(base):
  entries=[]; errors=[]
  for p in sorted((p for p in walk_files(base) if p.suffix.lower()=='.xml'),key=lambda x:str(x)):
   try:
    doc=ET.parse(p).getroot()
    root_tag=doc.tag.split('}')[-1].lower()
    kind='matrix' if 'matrix' in root_tag or 'compatibility_matrix' in p.name.lower() else 'manifest'
    for h in doc.iter():
     if h.tag.split('}')[-1]!='hal': continue
     package=h.attrib.get('name') or next(((x.text or '').strip() for x in h if x.tag.split('}')[-1]=='name' and (x.text or '').strip()),None)
     if not package: continue
     rel=p.relative_to(base).as_posix()
     versions=[(x.text or '').strip() for x in h if x.tag.split('}')[-1]=='version' and (x.text or '').strip()]
     fqnames=[(x.text or '').strip() for x in h if x.tag.split('}')[-1]=='fqname' and (x.text or '').strip()]
     tr=h.attrib.get('transport') or next(((x.text or '').strip() for x in h if x.tag.split('}')[-1]=='transport'),None)
     interfaces=[]
     for it in h:
      if it.tag.split('}')[-1]=='interface':
       iname=it.attrib.get('name') or next(((q.text or '').strip() for q in it if q.tag.split('}')[-1]=='name' and (q.text or '').strip()),None)
       interfaces.append({'name':iname,'instances':[(q.text or '').strip() for q in it if q.tag.split('}')[-1]=='instance']})
     entries.append({'kind':kind,'file':rel,'root_attributes':dict(doc.attrib),'package':package,'format':h.attrib.get('format'),'transport':tr,'versions':versions,'fqnames':fqnames,'interfaces':interfaces})
   except (ET.ParseError,OSError) as exc:
    if p.name.lower().startswith(('manifest','compatibility_matrix')) or 'vintf' in str(p).lower():
     errors.append({'file':str(p),'error':str(exc)})
  return entries,errors

 def abi_of(p):
  parts=p.parts
  if 'lib64' in parts: return '64-bit'
  if 'lib' in parts: return '32-bit'
  return 'unknown'
 def relevant_so(base):
  rx=re.compile(r'(?i)(hal|vendor|audio|camera|radio|bluetooth|composer|sensor|power|light|gatekeeper|keymaster|gralloc|allocator|mapper|thermal|health|biometrics|fingerprint|gnss|vibrator|usb|wifi|wlan|drm|media|codec|graphics|egl|vulkan|hardware|@\d)')
  found=[]
  for p in sorted((p for p in walk_files(base) if p.name.endswith('.so')),key=lambda x:str(x)):
   if not rx.search(p.name): continue
   item={'path':str(p.relative_to(base)),'basename':p.name,'abi':abi_of(p.relative_to(base)),'sha256':None,'size':None,'elf_class':None,'machine':None,'soname':None,'needed':[],'readelf_status':'not-run'}
   if p.is_symlink():
    item['symlink_target']=os.readlink(p)
    if not p.exists():
     item['readelf_status']='broken-symlink'; found.append(item); continue
   try:
    if not p.is_file():
     item['readelf_status']='not-a-regular-file'; found.append(item); continue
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
 for p in walk_files(root):
  if p.suffix.lower()!='.rc': continue
  try:
   for n,line in enumerate(p.read_text(errors='replace').splitlines(),1):
    m=re.match(r'\s*service\s+(\S+)\s+(.*)',line)
    if m and re.search(r'(?i)(hal|vendor|audio|camera|radio|bluetooth|composer|sensor|power|light|gatekeeper|keymaster|thermal|health|fingerprint|gnss|vibrator|wifi)',m.group(1)+' '+m.group(2)):
     target_rc.append({'file':str(p.relative_to(root)),'line':n,'service':m.group(1),'command':m.group(2)})
  except OSError: pass
 def by_abi(items,key):
  out={}
  for item in items:
   if item.get('readelf_status')=='ok' and item.get(key): out.setdefault(item.get('abi','unknown'),set()).add(item[key])
  return out
 target_so=relevant_so(root)
 result={'schema':'a31-hal-compat-evidence-v3','target_vintf':target_vintf,'target_vintf_errors':target_vintf_errors,'target_hal_elf':target_so,'target_init_services':target_rc,'vendor_comparison':None,'linker_comparison':None,'actions_taken':[],'assessment':'read-only system/vendor evidence; no HAL binary was copied or replaced'}
 if vendor_root:
  vendor_root=pathlib.Path(vendor_root).resolve()
  if not vendor_root.is_dir(): raise ValueError('--vendor-tree must be an extracted directory')
  vendor_vintf,vendor_vintf_errors=read_vintf(vendor_root)
  vendor_so=relevant_so(vendor_root)
  def vintf_key(x):
   interfaces=tuple(sorted((i.get('name') or '',tuple(sorted(i.get('instances',[])))) for i in x.get('interfaces',[])))
   return (x.get('kind','manifest'),x['package'],tuple(x['versions']),x.get('transport'),tuple(x['fqnames']),interfaces)
  target_keys={vintf_key(x) for x in target_vintf}
  vendor_keys={vintf_key(x) for x in vendor_vintf}
  target_names=by_abi(target_so,'basename'); vendor_names=by_abi(vendor_so,'basename')
  target_sonames=by_abi(target_so,'soname'); vendor_sonames=by_abi(vendor_so,'soname')
  def diff_by_abi(left,right):
   return {abi:sorted(left.get(abi,set())-right.get(abi,set())) for abi in sorted(set(left)|set(right))}
  providers={}
  for base in (root,vendor_root):
   for p in walk_files(base):
    if p.name.endswith('.so') and p.exists():
     providers.setdefault(abi_of(p.relative_to(base)),set()).add(p.name)
  apex_index=scan_apex_payloads(root)
  for abi,names in apex_index.get('providers_by_abi',{}).items():
   providers.setdefault(abi,set()).update(names)
  unresolved=[]
  for scope,libs in (('system',target_so),('vendor',vendor_so)):
   for lib in libs:
    if lib['readelf_status']!='ok': continue
    for needed in lib['needed']:
     if needed not in providers.get(lib['abi'],set()):
      unresolved.append({'object':lib['path'],'needed':needed,'scope':scope,'abi':lib['abi'],'status':'not-found-in-extracted-system-vendor-or-mounted-apex-payloads'})
  def display_keys(keys,kind=None):
   return [{'kind':x[0],'package':x[1],'versions':list(x[2]),'transport':x[3],'fqnames':list(x[4]),
    'interfaces':[{'name':i[0],'instances':list(i[1])} for i in x[5]]} for x in sorted(keys,key=repr) if kind is None or x[0]==kind]
  manifest_system_only=target_keys-vendor_keys
  manifest_vendor_only=vendor_keys-target_keys
  system_vintf_roots={x['file']:x.get('root_attributes',{}) for x in target_vintf}
  vendor_vintf_roots={x['file']:x.get('root_attributes',{}) for x in vendor_vintf}
  device_manifest_attrs=vendor_vintf_roots.get('etc/vintf/manifest.xml',{})
  target_level=device_manifest_attrs.get('target-level')
  framework_matrix_levels={f:str(attrs['level']) for f,attrs in system_vintf_roots.items() if attrs.get('type')=='framework' and attrs.get('level') is not None}
  matching_fcm_files=[f for f,level in framework_matrix_levels.items() if target_level is not None and level==str(target_level)]
  fcm_assessment={'device_manifest':'etc/vintf/manifest.xml','device_target_level':target_level,'available_framework_matrix_levels':framework_matrix_levels,'matching_framework_matrix_files':matching_fcm_files,'status':'exact-framework-matrix-found' if matching_fcm_files else 'no-exact-framework-matrix','severity':'none' if matching_fcm_files else 'high','rule':'AOSP VINTF requires manifest.target-level to exactly equal a framework compatibility-matrix level'}
  result['vendor_comparison']={'vintf_fcm_match':fcm_assessment,'system_vintf_roots':system_vintf_roots,'vendor_vintf_roots':vendor_vintf_roots,'vendor_vintf':vendor_vintf,'vendor_vintf_errors':vendor_vintf_errors,'vendor_hal_elf':vendor_so,
   'system_only_vintf':display_keys(manifest_system_only),'vendor_only_vintf':display_keys(manifest_vendor_only),
   'system_only_manifest_hal':display_keys(manifest_system_only,'manifest'),
   'vendor_only_manifest_hal':display_keys(manifest_vendor_only,'manifest'),
   'system_only_matrix_hal':display_keys(manifest_system_only,'matrix'),
   'vendor_only_matrix_hal':display_keys(manifest_vendor_only,'matrix'),
   'system_candidate_library_basenames_absent_from_vendor_tree_by_abi':diff_by_abi(target_names,vendor_names),
   'vendor_candidate_library_basenames_absent_from_system_tree_by_abi':diff_by_abi(vendor_names,target_names),
   'system_candidate_sonames_absent_from_vendor_tree_by_abi':diff_by_abi(target_sonames,vendor_sonames),
   'vendor_candidate_sonames_absent_from_system_tree_by_abi':diff_by_abi(vendor_sonames,target_sonames),
   'needed_basename_not_found_in_extracted_trees':unresolved[:1000],'needed_basename_not_found_in_extracted_trees_count':len(unresolved),'apex_payload_provider_counts':{abi:len(names) for abi,names in apex_index.get('providers_by_abi',{}).items()},'apex_payload_scan_errors':apex_index.get('errors',[]),'dependency_search_scope':'extracted system/vendor trees plus successfully mounted APEX payload images'}

  sys_link=round1_linker(root); ven_link=round1_linker(vendor_root)
  result['linker_comparison']={'system_config_files':sys_link.get('config_files',[]),'vendor_config_files':ven_link.get('config_files',[]),
   'system_namespace_sections':[x.get('section') for x in sys_link.get('sections',[]) if str(x.get('section','')).startswith('namespace.')],
   'vendor_namespace_sections':[x.get('section') for x in ven_link.get('sections',[]) if str(x.get('section','')).startswith('namespace.')],
   'limitations':['Static section comparison only; namespace selection, properties and runtime linker visibility are not resolved.']}
 result['limitations']=['ELF dependency presence is basename/ABI-level only and does not prove namespace visibility, symbol-version compatibility or loadability; APEX payloads are mounted read-only when supported, and mount failures are listed rather than treated as scanned.','Library basename/SONAME set differences are inventory-only, not compatibility failures; system and vendor legitimately expose different APIs. VINTF is a static declaration comparison, not a full compatibility-matrix solver.','No HAL binary, init service, SELinux rule or linker directive was changed. A runtime fix requires exact boot logs and interface-specific evidence.']
 return result

def assess_bpf_config(bpf_objects,config_values):
 prefixes={}
 for obj in bpf_objects:
  for section in obj.get('sections',[]):
   if '/' not in section or section.startswith('.'): continue
   prefix=section.split('/',1)[0]
   prefixes[prefix]=prefixes.get(prefix,0)+1
 used_btf=any('.BTF' in obj.get('sections',[]) or '.BTF.ext' in obj.get('sections',[]) for obj in bpf_objects)
 mismatches=[]
 def disabled(key):
  return config_values.get(key) in ('n','not-set','not-present-in-defconfig')
 if bpf_objects and disabled('CONFIG_BPF'):
  mismatches.append({'feature':'eBPF object loading','config':'CONFIG_BPF','value':config_values.get('CONFIG_BPF'),'evidence_count':len(bpf_objects),'severity':'critical'})
 if bpf_objects and disabled('CONFIG_BPF_SYSCALL'):
  mismatches.append({'feature':'BPF syscall/object loading','config':'CONFIG_BPF_SYSCALL','value':config_values.get('CONFIG_BPF_SYSCALL'),'evidence_count':len(bpf_objects),'severity':'critical'})
 if any(prefixes.get(x) for x in ('sockops','connect4','connect6','sendmsg4','sendmsg6','recvmsg4','recvmsg6')) and disabled('CONFIG_CGROUP_BPF'):
  mismatches.append({'feature':'cgroup/socket BPF program sections','config':'CONFIG_CGROUP_BPF','value':config_values.get('CONFIG_CGROUP_BPF'),'evidence_count':sum(prefixes.get(x,0) for x in ('sockops','connect4','connect6','sendmsg4','sendmsg6','recvmsg4','recvmsg6')),'severity':'high'})
 if prefixes.get('kprobe') and disabled('CONFIG_KPROBES'):
  mismatches.append({'feature':'kprobe program sections','config':'CONFIG_KPROBES','value':config_values.get('CONFIG_KPROBES'),'evidence_count':prefixes['kprobe'],'severity':'high'})
 if (prefixes.get('tp_btf') or prefixes.get('iter') or used_btf) and disabled('CONFIG_DEBUG_INFO_BTF'):
  mismatches.append({'feature':'BTF/tp_btf/iterator object requirements','config':'CONFIG_DEBUG_INFO_BTF','value':config_values.get('CONFIG_DEBUG_INFO_BTF'),'evidence_count':sum(prefixes.get(x,0) for x in ('tp_btf','iter')),'severity':'high'})
 if prefixes.get('fuse') and disabled('CONFIG_FUSE_FS'):
  mismatches.append({'feature':'FUSE BPF program sections','config':'CONFIG_FUSE_FS','value':config_values.get('CONFIG_FUSE_FS'),'evidence_count':prefixes['fuse'],'severity':'high'})
 if prefixes.get('schedcls') and disabled('CONFIG_NET_CLS_BPF'):
  mismatches.append({'feature':'schedcls BPF program sections','config':'CONFIG_NET_CLS_BPF','value':config_values.get('CONFIG_NET_CLS_BPF'),'evidence_count':prefixes['schedcls'],'severity':'high'})
 if (prefixes.get('tracepoint') or prefixes.get('tp_btf') or prefixes.get('raw_tp') or prefixes.get('kprobe')) and disabled('CONFIG_BPF_EVENTS'):
  mismatches.append({'feature':'tracing BPF program sections','config':'CONFIG_BPF_EVENTS','value':config_values.get('CONFIG_BPF_EVENTS'),'evidence_count':sum(prefixes.get(x,0) for x in ('tracepoint','tp_btf','raw_tp','kprobe')),'severity':'high'})
 return {'program_section_prefix_counts':dict(sorted(prefixes.items())),'uses_btf_sections':used_btf,'feature_mismatches':mismatches}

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
 def walk_tree(base):
  seen=set()
  for current,dirs,files in os.walk(base,followlinks=True):
   real=os.path.realpath(current)
   if real in seen:
    dirs[:]=[]
    continue
   seen.add(real)
   for name in files:
    yield pathlib.Path(current)/name
 bpf=[]
 for p in sorted(walk_tree(root),key=lambda x:str(x)):
  rel=p.relative_to(root).as_posix().lower()
  if p.suffix.lower() not in ('.o','.bpf') or ('bpf' not in rel and '/bpf/' not in '/'+rel): continue
  item={'path':str(p.relative_to(root)),'extension':p.suffix.lower(),'size':None,'sha256':None,'elf':False,'machine':None,'elf_class':None,'sections':[]}
  try:
   if not p.is_file():
    item['status']='not-a-regular-file'
   else:
    item['size']=p.stat().st_size; item['sha256']=sha256(p)
    with p.open('rb') as f: item['elf']=f.read(4)==b'\x7fELF'
    if item['elf']:
     q=subprocess.run(['readelf','-h','-S',str(p)],capture_output=True,text=True,timeout=20)
     if q.returncode==0:
      m=re.search(r'^\s*Machine:\s*(.+)$',q.stdout,re.M); item['machine']=m.group(1).strip() if m else None
      m=re.search(r'^\s*Class:\s*(.+)$',q.stdout,re.M); item['elf_class']=m.group(1).strip() if m else None
      item['sections']=re.findall(r'\]\s+(\S+)\s+(?:PROGBITS|NOBITS|SYMTAB|STRTAB|RELA|REL|NOTE|NULL)',q.stdout)
      item['is_ebpf_elf']=bool(item['machine'] and 'BPF' in item['machine'].upper())
     else: item['readelf_error']=q.stderr[-500:]
  except (OSError,subprocess.SubprocessError) as exc: item['error']=str(exc)
  bpf.append(item)
 keys=('CONFIG_BPF','CONFIG_BPF_SYSCALL','CONFIG_BPF_JIT','CONFIG_BPF_JIT_ALWAYS_ON','CONFIG_CGROUP_BPF','CONFIG_NET_CLS_BPF','CONFIG_NET_ACT_BPF','CONFIG_BPF_EVENTS','CONFIG_BPF_LSM','CONFIG_DEBUG_INFO_BTF','CONFIG_DEBUG_INFO_BTF_MODULES','CONFIG_HAVE_EBPF_JIT','CONFIG_NETFILTER_XT_MATCH_BPF','CONFIG_KPROBES','CONFIG_UPROBES','CONFIG_UPROBE_EVENTS','CONFIG_FUSE_FS','CONFIG_FTRACE','CONFIG_FTRACE_SYSCALLS')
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
  'bpf_assessment':assessment,'bpf_feature_assessment':assess_bpf_config(bpf,config if kernel_config else defconfig.get('values',{})),'apex_assessment':'container structure only; signatures, payload ABI, activation and rollback are not verified','blockers':blockers,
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
 summary={'schema':'a31-system-repair-rounds-v1','rounds':[{'round':1,'scope':['INET permission mapping','linker namespaces'],'status':'patched' if any(x.get('status')=='patched' for x in inet) else 'audit-only-or-already-correct','report':'01-inet-linker.json'},{'round':2,'scope':['HAL','VINTF','ELF/vendor evidence'],'status':'evidence-only-no-binary-copy','report':'02-hal-vintf.json'},{'round':3,'scope':['APEX/CAPEX','BPF system objects/kernel config'],'status':'evidence-only-no-signed-payload-or-kernel-modification','report':'03-apex-bpf.json'}],'inet':inet,'linker_config_count':len(linker.get('config_files',[])),'hal_vintf_entries':len(hal.get('target_vintf',[])),'apex_capex_count':len(ab['apex_capex']),'bpf_object_count':len(ab['bpf_objects']),'kernel_config_supplied':bool(args.kernel_config),'kernel_defconfig_supplied':bool(args.kernel_defconfig),'reference_defconfig_gaps':ab.get('reference_defconfig_gaps',[]),'bpf_feature_mismatches':ab.get('bpf_feature_assessment',{}).get('feature_mismatches',[]),'bpf_program_section_prefix_counts':ab.get('bpf_feature_assessment',{}).get('program_section_prefix_counts',{}),'safety':'Only idempotent INTERNET -> inet platform.xml mapping may be modified. HAL libraries, linker namespace directives, signed APEX/CAPEX payloads and kernel/BPF code are not changed without matching donor/kernel evidence.'}
 (out/'summary.json').write_text(json.dumps(summary,indent=2)+'\n'); print(json.dumps(summary,indent=2))
if __name__=='__main__': main()
