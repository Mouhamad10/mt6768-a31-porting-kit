#!/usr/bin/env python3
"""Hash-guarded property edits on an extracted Android tree."""
import argparse, hashlib, json, pathlib, re, tempfile, os, stat
def digest(b): return hashlib.sha256(b).hexdigest()
def safe(root, rel):
 root=pathlib.Path(root).resolve()
 relative=pathlib.Path(rel)
 if relative.is_absolute() or not relative.parts or any(part in ("", ".", "..") for part in relative.parts):
  raise ValueError("patch path must be a clean relative path")
 current=root
 for part in relative.parts:
  current=current/part
  if current.is_symlink():
   raise ValueError("patch path must not traverse symlinks")
 p=current.resolve()
 if not p.is_relative_to(root): raise ValueError("path escapes tree")
 return p
def transform(old,key,value):
 text=old.decode('utf-8'); lines=text.splitlines(keepends=True); found=False; out=[]
 for line in lines:
  stripped=line.lstrip()
  if stripped.startswith(key+'=') and not stripped.startswith('#'):
   if found: continue
   indent=line[:len(line)-len(stripped)]
   ending='\r\n' if line.endswith('\r\n') else '\n' if line.endswith('\n') else ''
   out.append(indent+key+'='+value+ending);found=True
  else:out.append(line)
 if not found:
  ending='\r\n' if any(x.endswith('\r\n') for x in lines) else '\n'
  if out and not out[-1].endswith(('\n','\r')):out[-1]+=ending
  out.append(key+'='+value+ending)
 return ''.join(out).encode()
def atomic_write(p,b):
 p.parent.mkdir(parents=True,exist_ok=True);fd,tmp=tempfile.mkstemp(prefix='.patchtmp-',dir=str(p.parent))
 try:
  with os.fdopen(fd,'wb') as stream:
   stream.write(b);stream.flush();os.fsync(stream.fileno())
   # Replacing an inode must not silently turn Android files into mode 0600
   # or discard ownership, ACLs, SELinux labels, capabilities and timestamps.
   if p.exists() or p.is_symlink():
    st=os.stat(p,follow_symlinks=False)
    if not stat.S_ISREG(st.st_mode):raise ValueError("refusing to replace a non-regular file")
    if st.st_nlink>1:raise ValueError("refusing to break hard-link relationships")
    try:os.fchown(stream.fileno(),st.st_uid,st.st_gid)
    except PermissionError:
     current=os.fstat(stream.fileno())
     if (current.st_uid,current.st_gid)!=(st.st_uid,st.st_gid):raise
    os.fchmod(stream.fileno(),stat.S_IMODE(st.st_mode))
    for name in os.listxattr(p,follow_symlinks=False):
     value=os.getxattr(p,name,follow_symlinks=False)
     os.setxattr(tmp,name,value,follow_symlinks=False)
    os.utime(tmp,ns=(st.st_atime_ns,st.st_mtime_ns),follow_symlinks=False)
   os.fsync(stream.fileno())
  os.replace(tmp,p)
  try:
   dfd=os.open(p.parent,os.O_RDONLY|os.O_DIRECTORY)
   try:os.fsync(dfd)
   finally:os.close(dfd)
  except OSError:pass
 except Exception:
  try:os.unlink(tmp)
  except OSError:pass
  raise
def replace_exact(old,before_text,after_text):
 text=old.decode('utf-8')
 if text.count(before_text)!=1:raise ValueError('before_text must occur exactly once')
 return text.replace(before_text,after_text,1).encode('utf-8')
def apply(root,patch,manifest):
 root=pathlib.Path(root).resolve();data=json.loads(pathlib.Path(patch).read_text())
 if data.get('schema')!='a31-system-patch-v1':raise ValueError('unsupported patch schema')
 ops=data.get('operations',[])
 if not ops:raise ValueError('patch contains no operations')
 staged=[];seen=set()
 for op in ops:
  kind=op.get('op')
  if kind not in ('set_property','replace_exact'):raise ValueError('unsupported operation')
  if kind=='set_property':
   key=op.get('key','')
   if not re.fullmatch(r'[A-Za-z0-9_.-]+',key):raise ValueError('invalid property key')
  elif not isinstance(op.get('before_text'),str) or not isinstance(op.get('after_text'),str) or not op['before_text'] or op['before_text']==op['after_text']:raise ValueError('invalid exact replacement fields')
  p=safe(root,op['path'])
  if p in seen:raise ValueError('multiple operations target same file; combine them')
  seen.add(p);old=p.read_bytes()
  if digest(old)!=op.get('expected_sha256'):raise ValueError('hash precondition failed: '+op['path'])
  after=transform(old,key,str(op['value'])) if kind=='set_property' else replace_exact(old,op['before_text'],op['after_text'])
  staged.append({'path':op['path'],'file':p,'before':old,'after':after})
 written=[]
 try:
  for item in staged:
   atomic_write(item['file'],item['after'])
   written.append(item)
   if digest(item['file'].read_bytes())!=digest(item['after']):
    raise IOError('post-apply SHA-256 verification failed: '+item['path'])
 except Exception as original:
  rollback_errors=[]
  for item in reversed(written):
   try:
    atomic_write(item['file'],item['before'])
    if digest(item['file'].read_bytes())!=digest(item['before']):
     raise IOError('pre-image SHA-256 verification failed')
   except Exception as exc:rollback_errors.append(item['path']+': '+str(exc))
  if rollback_errors:
   raise RuntimeError('apply failed and automatic rollback was incomplete: '+'; '.join(rollback_errors)) from original
  raise
 rb={'schema':'a31-system-rollback-v1','items':[{'path':x['path'],'before':x['before'].decode(),'before_sha256':digest(x['before']),'after_sha256':digest(x['after'])} for x in staged]}
 atomic_write(pathlib.Path(manifest),json.dumps(rb,indent=2).encode())
 print('Applied',len(staged),'operation(s); rollback manifest:',manifest)
def verify(root,manifest):
 root=pathlib.Path(root).resolve();data=json.loads(pathlib.Path(manifest).read_text())
 if data.get('schema')!='a31-system-rollback-v1':raise ValueError('unsupported rollback manifest')
 failures=[]
 for item in data.get('items',[]):
  p=safe(root,item['path'])
  before=item['before'].encode()
  if digest(before)!=item['before_sha256']:failures.append(item['path']+': rollback manifest pre-image hash mismatch');continue
  if digest(p.read_bytes())!=item['after_sha256']:failures.append(item['path']+': post-image hash mismatch')
 if failures:raise ValueError('post-apply verification failed: '+'; '.join(failures))
 print('Verified',len(data.get('items',[])),'post-image file hash(es)')

def revert(root,manifest):
 root=pathlib.Path(root).resolve();data=json.loads(pathlib.Path(manifest).read_text())
 if data.get('schema')!='a31-system-rollback-v1':raise ValueError('unsupported rollback manifest')
 staged=[]
 for item in reversed(data['items']):
  p=safe(root,item['path']);current=p.read_bytes()
  if digest(current)!=item['after_sha256']:raise ValueError('rollback hash guard failed: '+item['path'])
  before=item['before'].encode()
  if digest(before)!=item['before_sha256']:raise ValueError('manifest integrity mismatch')
  staged.append((p,before,current,item['path']))
 applied=[]
 try:
  for p,before,current,path in staged:
   atomic_write(p,before);applied.append((p,before,current,path))
   if digest(p.read_bytes())!=digest(before):
    raise IOError('post-rollback SHA-256 verification failed: '+path)
 except Exception as original:
  restore_errors=[]
  for p,before,current,path in reversed(applied):
   try:
    atomic_write(p,current)
    if digest(p.read_bytes())!=digest(current):raise IOError('could not restore post-image hash')
   except Exception as exc:restore_errors.append(path+': '+str(exc))
  if restore_errors:raise RuntimeError('rollback failed and post-image restoration was incomplete: '+'; '.join(restore_errors)) from original
  raise
 print('Rolled back and verified',len(staged),'file(s)')
def main():
 a=argparse.ArgumentParser();s=a.add_subparsers(dest='mode',required=True)
 ap=s.add_parser('apply');ap.add_argument('tree');ap.add_argument('patch');ap.add_argument('--rollback-manifest',default='rollback.json')
 rb=s.add_parser('rollback');rb.add_argument('tree');rb.add_argument('manifest')
 vf=s.add_parser('verify');vf.add_argument('tree');vf.add_argument('manifest')
 x=a.parse_args()
 if x.mode=='apply':apply(x.tree,x.patch,x.rollback_manifest)
 elif x.mode=='verify':verify(x.tree,x.manifest)
 else:revert(x.tree,x.manifest)
if __name__=='__main__':main()
