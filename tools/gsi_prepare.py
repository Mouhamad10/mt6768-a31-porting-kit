#!/usr/bin/env python3
"""Bounded, fail-closed GSI normalization."""
import argparse, gzip, lzma, pathlib, shutil, subprocess, zipfile, sys, tarfile, tempfile
MAX_OUTPUT=8*1024**3
MAX_LAYERS=6
IMAGE_NAMES={"system.img","system.raw","system","system.ext4","system.erofs","system.img.xz","system.img.gz","system.img.lz4","system.img.zst","system.img.7z"}

def fs_type(p):
 p=pathlib.Path(p)
 if p.stat().st_size<1100:return 'unknown'
 with p.open('rb') as f:
  f.seek(1080);ext=f.read(2);f.seek(1024);magic=f.read(4)
 if ext==bytes.fromhex('53ef'):return 'ext4'
 if magic==bytes.fromhex('e2e1f5e0'):return 'erofs'
 if magic==bytes.fromhex('1020f5f2'):return 'f2fs'
 return 'unknown'

def choose(names, requested=None):
 def safe_name(name):
  if not isinstance(name,str) or not name or name.startswith('/') or '\\' in name or '\x00' in name or any(ord(ch)<32 or ord(ch)==127 for ch in name):
   return False
  return all(part not in ('','.','..') for part in name.split('/'))
 safe=[name for name in names if safe_name(name)]
 if requested is not None:
  if not safe_name(requested):
   raise ValueError('requested archive member path is unsafe')
  if pathlib.PurePosixPath(requested).name.lower() not in IMAGE_NAMES:
   raise ValueError('requested archive member is not a recognized system image name')
  matches=[name for name in safe if name==requested]
  if len(matches)!=1:
   raise ValueError('requested archive member is missing or duplicated')
  return requested
 candidates=[n for n in safe if pathlib.PurePosixPath(n).name.lower() in IMAGE_NAMES]
 if len(candidates)==1:return candidates[0]
 if len(candidates)>1:raise ValueError('archive contains multiple plausible system images; specify an exact member path')
 raise ValueError('archive does not contain a recognized system image')
select_image=choose

def bounded_copy(src,dst,limit=MAX_OUTPUT):
 total=0
 with open(src,'rb') as i,open(dst,'wb') as o:
  while b:=i.read(1024*1024):
   total+=len(b)
   if total>limit:raise ValueError('output exceeds size limit')
   o.write(b)

def normalize(src,dst,limit=MAX_OUTPUT):
 src=pathlib.Path(src).resolve();dst_arg=pathlib.Path(dst)
 if dst_arg.is_symlink():raise ValueError('destination must not be a symlink')
 dst=dst_arg.resolve()
 if limit<=0:raise ValueError('limit must be positive')
 if not src.is_file():raise ValueError('input is not a file')
 if src==dst or src in dst.parents or dst in src.parents:raise ValueError('input/output paths must not overlap')
 dst.parent.mkdir(parents=True,exist_ok=True)
 work=pathlib.Path(tempfile.mkdtemp(prefix='.gsi-normalize-',dir=str(dst.parent)))
 def copy_stream_bounded(stream,target):
  total=0
  with pathlib.Path(target).open('wb') as out:
   while True:
    chunk=stream.read(1024*1024)
    if not chunk:break
    total+=len(chunk)
    if total>limit:raise ValueError('decompressed payload exceeds size limit')
    out.write(chunk)
  return total
 def sparse_expanded_size(path):
  with pathlib.Path(path).open('rb') as stream:header=stream.read(28)
  if len(header)<28 or header[:4]!=bytes.fromhex('3aff26ed'):return None
  block_size=int.from_bytes(header[12:16],'little')
  total_blocks=int.from_bytes(header[16:20],'little')
  expanded=block_size*total_blocks
  if block_size<=0 or expanded<=0:raise ValueError('invalid sparse image header')
  if expanded>limit:raise ValueError('sparse image declared expanded size exceeds limit')
  return expanded
 def run_bounded(command,target):
  with tempfile.TemporaryFile() as error_log:
   process=subprocess.Popen(command,stdout=subprocess.PIPE,stderr=error_log)
   try:
    with process.stdout as stream:copy_stream_bounded(stream,target)
    rc=process.wait()
    error_log.seek(0);stderr=error_log.read()
    if rc:raise RuntimeError(command[0]+' failed: '+stderr.decode(errors='replace')[-3000:])
   except Exception:
    if process.poll() is None:process.kill()
    process.wait()
    pathlib.Path(target).unlink(missing_ok=True)
    raise
 try:
  current=work/'payload'
  if zipfile.is_zipfile(src):
   with zipfile.ZipFile(src) as archive:
    name=choose([item.filename for item in archive.infolist() if not item.is_dir()])
    matches=[item for item in archive.infolist() if not item.is_dir() and item.filename==name]
    if len(matches)!=1:raise ValueError('ambiguous or duplicate archive member')
    info=matches[0]
    if info.file_size>limit:raise ValueError('archive entry exceeds limit')
    with archive.open(info) as stream:copy_stream_bounded(stream,current)
  else:
   if src.stat().st_size>limit:raise ValueError('source exceeds limit')
   with src.open('rb') as stream:copy_stream_bounded(stream,current)
  for layer in range(MAX_LAYERS):
   with current.open('rb') as stream:head=stream.read(8)
   nxt=work/f'unpacked_{layer}'
   if head.startswith(bytes.fromhex('fd377a585a00')):
    with lzma.open(current,'rb') as stream:copy_stream_bounded(stream,nxt)
   elif head.startswith(bytes.fromhex('1f8b')):
    with gzip.open(current,'rb') as stream:copy_stream_bounded(stream,nxt)
   elif head[:4]==bytes.fromhex('3aff26ed'):
    sparse_expanded_size(current)
    if not shutil.which('simg2img'):raise RuntimeError('simg2img missing')
    subprocess.run(['simg2img',str(current),str(nxt)],check=True)
    if nxt.stat().st_size>limit:raise ValueError('sparse output exceeds limit')
   elif head[:4]==bytes.fromhex('04224d18'):
    tool=shutil.which('lz4')
    if not tool:raise RuntimeError('lz4 missing')
    run_bounded([tool,'-d','-c',str(current)],nxt)
   elif head[:4]==bytes.fromhex('28b52ffd'):
    tool=shutil.which('zstd')
    if not tool:raise RuntimeError('zstd missing')
    run_bounded([tool,'-d','-c',str(current)],nxt)
   else:
    break
   if not nxt.is_file() or nxt.stat().st_size>limit:raise ValueError('normalized output exceeds limit')
   current=nxt
  else:
   raise RuntimeError('transformation layer limit exceeded')
  typ=fs_type(current)
  if typ=='unknown':raise ValueError('normalized image has unknown filesystem signature')
  staged=work/'system.img'
  with current.open('rb') as stream:copy_stream_bounded(stream,staged)
  staged.replace(dst)
  return typ
 finally:
  shutil.rmtree(work,ignore_errors=True)

if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('source');p.add_argument('destination');a=p.parse_args()
 try:print('FS='+normalize(a.source,a.destination))
 except Exception as e:print('ERROR: '+str(e),file=sys.stderr);sys.exit(2)
