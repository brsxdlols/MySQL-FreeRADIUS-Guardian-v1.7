"""Conservative recognition of reviewed shell layouts; never execute input."""
import hashlib,json,os,stat
from pathlib import Path

MAX_SOURCE=131072

def read_source(path):
    fd=os.open(os.fspath(path),os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
    with os.fdopen(fd,'rb') as stream:
        info=os.fstat(stream.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_uid!=0 or info.st_mode&0o022 or info.st_size>MAX_SOURCE or info.st_nlink!=1:raise RuntimeError('Script Guardian requer arquivo regular de root, sem escrita por grupo/outros, ate 128 KiB: '+str(path))
        data=stream.read(MAX_SOURCE+1)
    if len(data)>MAX_SOURCE:raise RuntimeError('Script Guardian excede limite: '+str(path))
    return data

def canonical_shell(data):
    if len(data)>MAX_SOURCE or b'\0' in data:return None
    try:text=data.decode('utf-8').replace('\r\n','\n')
    except UnicodeDecodeError:return None
    # Complex shell constructs stay on exact-hash review, never guessed.
    if '\r' in text or '<<' in text or '`' in text:return None
    rows=text.split('\n')
    if not rows or rows[0] not in ('#!/bin/bash','#!/bin/sh'):return None
    result=[rows[0]];continued=False
    for original in rows[1:]:
        quote=None;escaped=False;protected=set();comment=None;parens=0
        for index,char in enumerate(original):
            if escaped:protected.add(index);escaped=False;continue
            if quote=="'":
                if char=="'":quote=None
                continue
            if char=='\\':escaped=True;continue
            if quote=='"':
                if char=='"':quote=None
                continue
            if char in ("'",'"'):quote=char;continue
            if char=='#' and (index==0 or original[index-1] in ' \t'):
                comment=index;break
            if char=='(':parens+=1
            elif char==')':parens-=1
        if quote is not None or parens!=0:return None
        continuation=escaped and comment is None
        if continued or continuation:
            # Keep exact physical layout at escaped newlines, including comment-like rows.
            result.append(original)
        else:
            end=comment if comment is not None else len(original)
            while end and original[end-1] in ' \t' and end-1 not in protected:end-=1
            line=original[:end].lstrip(' \t')
            if line:result.append(line)
        continued=continuation
    if continued:return None
    return ('\n'.join(result)+'\n').encode('utf-8')

def build_line_model(data,opaque_ranges):
    """Maintainer-only enrollment helper; ranges require source review, never auto-enroll input."""
    text=data.decode('utf-8').replace('\r\n','\n')
    if len(data)>MAX_SOURCE or '\r' in text or '\0' in text:raise RuntimeError('Unreviewed template encoding')
    entries=[]
    for number,line in enumerate(text.split('\n'),1):
        opaque=number==1 or any(first<=number<=last for first,last in opaque_ranges)
        normalized=canonical_shell(('#!/bin/bash\n'+line+'\n').encode()) if not opaque else None
        if opaque:content=line.encode();kind='opaque'
        else:
            if normalized is None:raise RuntimeError('Explicit opaque review required at line '+str(number))
            content=normalized.split(b'\n',1)[1]
            if not content:continue
            kind='code'
        entries.append({'kind':kind,'sha256':hashlib.sha256(content).hexdigest()})
    return entries

def line_model_matches(data,entries):
    try:text=data.decode('utf-8').replace('\r\n','\n')
    except UnicodeDecodeError:return False
    if len(data)>MAX_SOURCE or '\r' in text or '\0' in text:return False
    rows=text.split('\n');index=0
    for entry in entries:
        if entry['kind']=='code':
            while index<len(rows) and (not rows[index].strip(' \t') or rows[index].lstrip(' \t').startswith('#')):index+=1
        if index>=len(rows):return False
        if entry['kind']=='opaque':content=rows[index].encode()
        elif entry['kind']=='code':
            normalized=canonical_shell(('#!/bin/bash\n'+rows[index]+'\n').encode())
            if normalized is None:return False
            content=normalized.split(b'\n',1)[1]
        else:return False
        if hashlib.sha256(content).hexdigest()!=entry['sha256']:return False
        index+=1
    return all(not line.strip(' \t') or line.lstrip(' \t').startswith('#') for line in rows[index:])



def recognize(path,data,registry=None):
    normalized=canonical_shell(data)
    if registry is None:registry=json.loads(Path(__file__).with_name('reviewed-source-layouts.json').read_text())
    if registry.get('schema')!=1:raise RuntimeError('Unsupported source layout registry')
    digest=hashlib.sha256(normalized).hexdigest() if normalized is not None else None
    for entry in registry.get('paths',{}).get(str(path),[]):
        if digest is not None and entry.get('canonical_sha256')==digest:return entry['id']
        if 'line_model' in entry and line_model_matches(data,entry['line_model']):return entry['id']
    return None


def assert_source_unchanged(path,expected):
    path=Path(path) if not hasattr(path,'exists') else path
    exists=path.exists() or path.is_symlink()
    actual=hashlib.sha256(read_source(path)).hexdigest() if exists else None
    if actual!=expected:raise RuntimeError('Script Guardian alterado apos revisao; preservado sem substituir: '+str(path))
