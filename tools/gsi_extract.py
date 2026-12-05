#!/usr/bin/env python3
"""Bounded GSI payload extraction/normalization. Never expands archive paths."""
import argparse, bz2, gzip, hashlib, json, lzma, pathlib, shutil, subprocess, sys, tarfile, tempfile, zipfile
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
 # Use Python's tar parser rather than the ustar magic alone: this also
 # recognizes legacy V7 tar headers while deliberately leaving compressed
 # tar streams to the normal gzip/bzip2/xz normalization stages.
 try:
  with tarfile.open(src,'r:') as archive:
   # tarfile can treat an arbitrary non-tar byte stream as an empty archive;
   # require at least one parsed member before classifying the input as TAR.
   return bool(archive.getmembers())
 except (tarfile.TarError,OSError,EOFError):
  return False
def is_7z(src):
 if not shutil.which('7z'):return False
 with open(src,'rb') as f:
  if f.read(6)!=bytes.fromhex('377abcaf271c'):return False
 r=subprocess.run(['7z','l','-slt',str(src)],capture_output=True,text=True)
 return r.returncode==0 and 'Type = 7z' in r.stdout
def choose_archive_member(entries):
 # Prefer one unambiguous canonical Android system-image member. Multiple
 # canonical paths are ambiguous even when their basenames are identical.
 names=[name for name,size in entries]
 canonical=[name for name in names if pathlib.PurePosixPath(name).name.lower() in
            ('system.img','system.img.xz','system.img.gz','system.img.lz4','system.img.7z')]
 if len(canonical)==1:return canonical[0]
 if len(canonical)>1:raise ValueError('archive contains multiple canonical system image members')
 # Otherwise use plausible image payloads, then the largest non-metadata file.

 excluded=('readme','changelog','checksum','sha256','md5','manifest','metadata','license','notice')
 candidates=[(name,size) for name,size in entries
             if not any(token in pathlib.PurePosixPath(name).name.lower() for token in excluded)
             and pathlib.PurePosixPath(name).suffix.lower() in ('.img','.bin','.raw','.sparse','.xz','.gz','.lz4','.7z')]
 if not candidates:
  candidates=[(name,size) for name,size in entries
              if not any(token in pathlib.PurePosixPath(name).name.lower() for token in excluded)]
 if not candidates:raise ValueError('archive contains no usable file payload')
 return sorted(candidates,key=lambda item:(-item[1],len(item[0]),item[0]))[0][0]
def archive_member(src,dst,limit=MAX_BYTES):
 if zipfile.is_zipfile(src):
  with zipfile.ZipFile(src) as z:
   infos=[x for x in z.infolist() if not x.is_dir()];name=choose_archive_member([(x.filename,x.file_size) for x in infos])
   matches=[x for x in infos if x.filename==name]
   if len(matches)!=1:raise ValueError('ambiguous or duplicate archive member')
   info=matches[0]
   if info.file_size>limit:raise ValueError('archive member exceeds size limit')
   with z.open(info) as i:copy_stream_bounded(i,dst,limit)
   return name
 if is_tar_payload(src):
  with tarfile.open(src,'r:*') as t:
   infos=[m for m in t.getmembers() if m.isfile()];name=choose_archive_member([(m.name,m.size) for m in infos])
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
   name=choose_archive_member([(r['Path'],int(r['Size'])) for r in files])
   matches=[r for r in files if r.get('Path')==name]
   if len(matches)!=1:raise ValueError('ambiguous or duplicate 7z member')
   if int(matches[0]['Size'])>limit:raise ValueError('archive member exceeds size limit')
   p=subprocess.Popen(['7z','x','-so',str(src),name],stdout=subprocess.PIPE,stderr=subprocess.DEVNULL)
   try:
    with p.stdout as stream:copy_stream_bounded(stream,dst,limit)
    rc=p.wait()
    if rc:raise RuntimeError('7z extraction failed: '+str(rc))
   except Exception:
    p.kill();p.wait();pathlib.Path(dst).unlink(missing_ok=True);raise
   return name
 raise ValueError('unsupported archive')
def run_bounded(cmd,dst,limit=MAX_BYTES):
 p=subprocess.Popen(cmd,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL)
 try:
  with open(dst,'wb') as out:
   total=0
   while True:
    b=p.stdout.read(1024*1024)
    if not b:break
    total+=len(b)
    if total>limit:raise ValueError('payload exceeds extraction size limit')
    out.write(b)
  rc=p.wait()
  if rc:raise RuntimeError(cmd[0]+' failed: '+str(rc))
 except Exception:
  p.kill();p.wait();pathlib.Path(dst).unlink(missing_ok=True);raise
def sparse_size(p,limit=MAX_BYTES):
 with open(p,'rb') as f:h=f.read(28)
 if len(h)<28 or h[:4]!=bytes.fromhex('3aff26ed'):return None
 size=int.from_bytes(h[12:16],'little')*int.from_bytes(h[16:20],'little')
 if size>limit:raise ValueError('sparse image declared expanded size exceeds limit')
 return size
def normalize(src,outdir,limit=MAX_BYTES):
 src=pathlib.Path(src).resolve();outdir=pathlib.Path(outdir).resolve()
 if limit<=0:raise ValueError('limit must be positive')
 if not src.is_file():raise ValueError('input is not a file')
 if outdir==src or src in outdir.parents or outdir in src.parents:raise ValueError('input and output directory must not overlap')
 outdir.mkdir(parents=True,exist_ok=True);final=outdir/'system.img';report_path=outdir/'extract-report.json'
 work=pathlib.Path(tempfile.mkdtemp(prefix='.gsi-extract-',dir=outdir));current=work/'payload';member=None;steps=[]
 try:
  if zipfile.is_zipfile(src) or is_tar_payload(src):
   member=archive_member(src,current,limit)
  elif is_7z(src):
   member=archive_member(src,current,limit)
  else:bounded_copy(src,current,limit)
  for idx in range(MAX_STEPS):
   with current.open('rb') as f:h=f.read(8)
   nxt=work/f'normalized_{idx}'
   if zipfile.is_zipfile(current) or is_tar_payload(current) or is_7z(current):
    selected=archive_member(current,nxt,limit)
    member=(member+'!'+selected) if member else selected
    label='nested_archive_member'
   elif h.startswith(b'\xfd7zXZ\x00'):
    with lzma.open(current,'rb') as op:copy_stream_bounded(op,nxt,limit)
    label='xz'
   elif h.startswith(b'\x1f\x8b'):
    with gzip.open(current,'rb') as op:copy_stream_bounded(op,nxt,limit)
    label='gzip'
   elif h.startswith(b'BZh'):
    with bz2.open(current,'rb') as op:copy_stream_bounded(op,nxt,limit)
    label='bzip2'
   elif h[:4]==bytes.fromhex('28b52ffd'):
    if not shutil.which('zstd'):raise RuntimeError('zstd unavailable')
    run_bounded(['zstd','-d','-c',str(current)],nxt,limit)
    label='zstd'
   elif h[:4]==bytes.fromhex('3aff26ed'):
    sparse_size(current,limit)
    if not shutil.which('simg2img'):raise RuntimeError('simg2img unavailable')
    subprocess.run(['simg2img',str(current),str(nxt)],check=True)
    if nxt.stat().st_size>limit:raise ValueError('payload exceeds extraction size limit')
    label='sparse_to_raw'
   elif h[:4]==bytes.fromhex('04224d18'):
    if not shutil.which('lz4'):raise RuntimeError('lz4 unavailable')
    run_bounded(['lz4','-d','-c',str(current)],nxt,limit)
    label='lz4'
   else:break
   if nxt.stat().st_size>limit:raise ValueError('payload exceeds extraction size limit')
   steps.append(label);current=nxt
  else:raise ValueError('normalization exceeded maximum transformation count')
  staged=work/'system.img';bounded_copy(current,staged)
  report={'source':str(src),'source_sha256':sha256(src),'selected_member':member,'transformations':steps,'output':str(final),'output_sha256':sha256(staged),'filesystem_hint':fs_type(staged),'extraction':'normalized_payload_only','filesystem_contents_extracted':False,'compatibility':'not_assessed','boot_test':'not_performed','size_limit_bytes':limit}
  staged.replace(final);tmpreport=work/'report.json';tmpreport.write_text(json.dumps(report,indent=2)+'\n');tmpreport.replace(report_path)
  return report
 finally:shutil.rmtree(work,ignore_errors=True)
if __name__=='__main__':
 p=argparse.ArgumentParser(description=__doc__);p.add_argument('input');p.add_argument('output_dir');p.add_argument('--max-bytes',type=int,default=MAX_BYTES);a=p.parse_args()
 try:print(json.dumps(normalize(a.input,a.output_dir,a.max_bytes),indent=2))
 except Exception as e:print('ERROR:',e,file=sys.stderr);sys.exit(1)
