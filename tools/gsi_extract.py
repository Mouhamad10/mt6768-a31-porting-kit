#!/usr/bin/env python3
"""Bounded GSI payload extraction/normalization. Never expands archive paths."""
import argparse, gzip, hashlib, json, lzma, pathlib, shutil, subprocess, sys, tarfile, tempfile, zipfile
try:
 from .gsi_prepare import choose, fs_type
except ImportError:
 from gsi_prepare import choose, fs_type
MAX_BYTES=8*1024**3
MAX_STEPS=10
def sha256(p):
 h=hashlib.sha256()
 with open(p,'rb') as f:
  for chunk in iter(lambda:f.read(1024*1024),b''):h.update(chunk)
 return h.hexdigest()
def copy_stream_bounded(src,dst,limit=MAX_BYTES):
 total=0
 with open(dst,'wb') as o:
  while True:
   b=src.read(1024*1024)
   if not b:break
   total+=len(b)
   if total>limit:raise ValueError('payload exceeds extraction size limit')
   o.write(b)
 return total
def bounded_copy(src,dst,limit=MAX_BYTES):
 with open(src,'rb') as i:return copy_stream_bounded(i,dst,limit)
def is_tar_payload(src):
 p=pathlib.Path(src)
 if p.stat().st_size<262:return False
 with p.open('rb') as f:
  f.seek(257)
  return f.read(5)==b'ustar'
def is_7z(src):
 with pathlib.Path(src).open('rb') as stream:
  if stream.read(6)!=bytes.fromhex('377abcaf271c'):return False
 if not shutil.which('7z'):return False
 r=subprocess.run(['7z','l','-slt',str(src)],capture_output=True,text=True)
 return r.returncode==0 and 'Type = 7z' in r.stdout
def archive_member(src,dst,limit=MAX_BYTES,member=None):
 if zipfile.is_zipfile(src):
  with zipfile.ZipFile(src) as z:
   infos=[x for x in z.infolist() if not x.is_dir()];name=choose([x.filename for x in infos],member)
   matches=[x for x in infos if x.filename==name]
   if len(matches)!=1:raise ValueError('ambiguous or duplicate archive member')
   info=matches[0]
   if info.file_size>limit:raise ValueError('archive member exceeds size limit')
   with z.open(info) as i:copy_stream_bounded(i,dst,limit)
   return name
 if is_tar_payload(src):
  with tarfile.open(src,'r:*') as t:
   infos=[m for m in t.getmembers() if m.isfile()];name=choose([m.name for m in infos],member)
   matches=[m for m in infos if m.name==name]
   if len(matches)!=1:raise ValueError('ambiguous or duplicate archive member')
   m=matches[0]
   if m.size>limit:raise ValueError('archive member exceeds size limit')
   i=t.extractfile(m)
   if i is None:raise ValueError('cannot read selected member')
   with i:copy_stream_bounded(i,dst,limit)
   return name
 if shutil.which('7z'):
  listing=subprocess.run(['7z','l','-slt',str(src)],capture_output=True,text=True)
  if listing.returncode==0:
   records=[];record={}
   for line in listing.stdout.splitlines():
    if not line.strip():
     if record:records.append(record);record={}
    elif ' = ' in line:
     k,v=line.split(' = ',1);record[k]=v
   if record:records.append(record)
   files=[r for r in records if r.get('Folder')!='+' and r.get('Path') and r.get('Size','').isdigit() and r.get('Path')!=str(src)]
   name=choose([r['Path'] for r in files],member)
   matches=[r for r in files if r.get('Path')==name]
   if len(matches)!=1:raise ValueError('ambiguous or duplicate 7z member')
   if int(matches[0]['Size'])>limit:raise ValueError('archive member exceeds size limit')
   with tempfile.TemporaryFile() as error_log:
    p=subprocess.Popen(['7z','x','-so',str(src),name],stdout=subprocess.PIPE,stderr=error_log)
    try:
     with p.stdout as stream:copy_stream_bounded(stream,dst,limit)
     rc=p.wait()
     error_log.seek(0);stderr=error_log.read()
     if rc:raise RuntimeError('7z extraction failed: '+stderr.decode(errors='replace')[-3000:])
    except Exception:
     if p.poll() is None:p.kill()
     p.wait();pathlib.Path(dst).unlink(missing_ok=True);raise
   return name
 raise ValueError('unsupported archive')
def run_bounded(cmd,dst,limit=MAX_BYTES):
 with tempfile.TemporaryFile() as error_log:
  p=subprocess.Popen(cmd,stdout=subprocess.PIPE,stderr=error_log)
  try:
   with p.stdout, open(dst,'wb') as out:
    total=0
    while True:
     b=p.stdout.read(1024*1024)
     if not b:break
     total+=len(b)
     if total>limit:raise ValueError('payload exceeds extraction size limit')
     out.write(b)
   rc=p.wait()
   error_log.seek(0);stderr=error_log.read()
   if rc:raise RuntimeError(cmd[0]+' failed: '+stderr.decode(errors='replace')[-3000:])
  except Exception:
   if p.poll() is None:p.kill()
   p.wait();pathlib.Path(dst).unlink(missing_ok=True);raise
def sparse_size(p,limit=MAX_BYTES):
 with open(p,'rb') as f:h=f.read(28)
 if len(h)<28 or h[:4]!=bytes.fromhex('3aff26ed'):return None
 size=int.from_bytes(h[12:16],'little')*int.from_bytes(h[16:20],'little')
 if size>limit:raise ValueError('sparse image declared expanded size exceeds limit')
 return size
def normalize(src,outdir,limit=MAX_BYTES,member=None):
 src_arg=pathlib.Path(src);outdir_arg=pathlib.Path(outdir)
 if src_arg.is_symlink():raise ValueError('input must not be a symlink')
 if outdir_arg.is_symlink():raise ValueError('output directory must not be a symlink')
 src=src_arg.resolve();outdir=outdir_arg.resolve()
 if limit<=0:raise ValueError('limit must be positive')
 if not src.is_file():raise ValueError('input is not a file')
 if outdir==src or src in outdir.parents or outdir in src.parents:raise ValueError('input and output directory must not overlap')
 if outdir.exists() and (not outdir.is_dir() or any(outdir.iterdir())):raise ValueError('output directory already exists and is not empty; use a fresh output directory')
 outdir.mkdir(parents=True,exist_ok=True);final=outdir/'system.img';report_path=outdir/'extract-report.json'
 if final.is_symlink() or report_path.is_symlink():raise ValueError('output artifacts must not be symlinks')
 if final.exists() or report_path.exists():raise ValueError('output artifacts already exist; use a fresh output directory')
 requested_member=member;selected_member=None
 work=pathlib.Path(tempfile.mkdtemp(prefix='.gsi-extract-',dir=outdir));current=work/'payload';steps=[]
 try:
  if zipfile.is_zipfile(src) or is_tar_payload(src) or is_7z(src):
   selected_member=archive_member(src,current,limit,requested_member)
  elif requested_member is not None:
   raise ValueError('--member requires a ZIP, 7z or TAR archive')
  else:bounded_copy(src,current,limit)
  for idx in range(MAX_STEPS):
   with current.open('rb') as f:h=f.read(8)
   nxt=work/f'normalized_{idx}'
   if h.startswith(b'\xfd7zXZ\x00'):
    with lzma.open(current,'rb') as op:copy_stream_bounded(op,nxt,limit)
    label='xz'
   elif h.startswith(b'\x1f\x8b'):
    with gzip.open(current,'rb') as op:copy_stream_bounded(op,nxt,limit)
    label='gzip'
   elif h[:4]==bytes.fromhex('3aff26ed'):
    expected_size=sparse_size(current,limit)
    if not shutil.which('simg2img'):raise RuntimeError('simg2img unavailable')
    subprocess.run(['simg2img',str(current),str(nxt)],check=True)
    if nxt.is_symlink() or not nxt.is_file() or nxt.stat().st_size!=expected_size:
     raise ValueError('simg2img output size does not match sparse header geometry')
    label='sparse_to_raw'
   elif h[:4]==bytes.fromhex('04224d18'):
    if not shutil.which('lz4'):raise RuntimeError('lz4 unavailable')
    run_bounded(['lz4','-d','-c',str(current)],nxt,limit)
    label='lz4'
   elif h[:4]==bytes.fromhex('28b52ffd'):
    if not shutil.which('zstd'):raise RuntimeError('zstd unavailable')
    run_bounded(['zstd','-d','-c',str(current)],nxt,limit)
    label='zstd'
   else:break
   if nxt.stat().st_size>limit:raise ValueError('payload exceeds extraction size limit')
   steps.append(label);current=nxt
  else:raise ValueError('normalization exceeded maximum transformation count')
  staged=work/'system.img';bounded_copy(current,staged)
  report={'source':str(src),'source_sha256':sha256(src),'selected_member':selected_member,'transformations':steps,'output':str(final),'output_sha256':sha256(staged),'filesystem_hint':fs_type(staged),'extraction':'normalized_payload_only','filesystem_contents_extracted':False,'compatibility':'not_assessed','boot_test':'not_performed','size_limit_bytes':limit}
  tmpreport=work/'report.json';tmpreport.write_text(json.dumps(report,indent=2)+'\n')
  staged.replace(final)
  try:tmpreport.replace(report_path)
  except Exception:
   final.unlink(missing_ok=True)
   raise
  return report
 finally:shutil.rmtree(work,ignore_errors=True)
if __name__=='__main__':
 p=argparse.ArgumentParser(description=__doc__);p.add_argument('input');p.add_argument('output_dir');p.add_argument('--max-bytes',type=int,default=MAX_BYTES);p.add_argument('--member',help='exact relative path of the system image inside an archive');a=p.parse_args()
 try:print(json.dumps(normalize(a.input,a.output_dir,a.max_bytes,a.member),indent=2))
 except Exception as e:print('ERROR:',e,file=sys.stderr);sys.exit(1)
