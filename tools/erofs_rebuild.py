#!/usr/bin/env python3
"""Opt-in EROFS rebuild restricted to standard LZ4, bounded LZ4HC, or no compression."""
import argparse,json,pathlib,shutil,subprocess,hashlib,sys,tempfile,os
def sha(p):
 h=hashlib.sha256()
 with open(p,'rb') as f:
  for b in iter(lambda:f.read(1024*1024),b''):h.update(b)
 return h.hexdigest()
def rebuild(tree,out,compression,compression_level=12):
 tree=pathlib.Path(tree).resolve();out_arg=pathlib.Path(out)
 if out_arg.is_symlink():raise ValueError('output must not be a symlink')
 out=out_arg.resolve()
 if compression not in ('lz4','lz4hc','none'):raise ValueError('compression must be lz4, lz4hc or none')
 if not isinstance(compression_level,int) or not 1<=compression_level<=12:raise ValueError('compression level must be 1..12')
 if not tree.is_dir():raise ValueError('tree must be a directory')
 if out==tree or tree in out.parents:raise ValueError('output must be outside the source tree')
 tool=shutil.which('mkfs.erofs')
 if not tool:raise RuntimeError('mkfs.erofs not found')
 out.parent.mkdir(parents=True,exist_ok=True)
 fd,tmp=tempfile.mkstemp(prefix='.erofs-build-',suffix='.img',dir=out.parent);os.close(fd);pathlib.Path(tmp).unlink();tmp=pathlib.Path(tmp)
 try:
  cmd=[tool]
  if compression=='lz4':cmd+=['-zlz4']
  elif compression=='lz4hc':cmd+=['-zlz4hc,'+str(compression_level)]
  cmd+=[str(tmp),str(tree)]
  subprocess.run(cmd,check=True)
  if not tmp.is_file() or tmp.stat().st_size==0:raise RuntimeError('mkfs.erofs produced no image')
  check=shutil.which('fsck.erofs');validation={'available':bool(check),'returncode':None,'stdout':'','stderr':'','performed':False}
  if check:
   r=subprocess.run([check,'--extract',str(tmp)],capture_output=True,text=True)
   validation.update({'returncode':r.returncode,'stdout':r.stdout,'stderr':r.stderr,'performed':True})
   if r.returncode:raise RuntimeError('fsck.erofs --extract validation failed; staged output discarded: '+(r.stderr or r.stdout)[-3000:])
  report={'tree':str(tree),'output':str(out),'compression':compression,'compression_level':compression_level if compression=='lz4hc' else None,'policy':'standard LZ4 (-zlz4), LZ4HC (-zlz4hc,<1..12>), or uncompressed; advanced features prohibited','size_bytes':tmp.stat().st_size,'sha256':sha(tmp),'fsck_erofs':validation,'boot_test':'not_performed'}
  tmp.replace(out)
  reporttmp=out.with_suffix(out.suffix+'.report.json.tmp')
  reporttmp.write_text(json.dumps(report,indent=2)+'\n')
  reporttmp.replace(out.with_suffix(out.suffix+'.report.json'))
  return report
 finally:tmp.unlink(missing_ok=True)
if __name__=='__main__':
 a=argparse.ArgumentParser();a.add_argument('tree');a.add_argument('output');a.add_argument('--compression',choices=['lz4','lz4hc','none'],default='lz4hc');a.add_argument('--compression-level',type=int,default=12);x=a.parse_args()
 try:print(json.dumps(rebuild(x.tree,x.output,x.compression,x.compression_level),indent=2))
 except Exception as e:print('ERROR:',e,file=sys.stderr);sys.exit(1)
