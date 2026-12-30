#!/usr/bin/env python3
"""Deterministic, additive projections of published World TV and camera data.

Read only the published legacy documents. Never change/delete an existing
country shard or old public root; output both pure manifests and their scoped
country/search files. Publish generated files + corresponding manifests in one
Git commit. Existing clients retain their original routes and IDs.
"""
from pathlib import Path
import argparse, gzip, hashlib, json, re


def encode(obj):
    return (json.dumps(obj,ensure_ascii=False,separators=(',',':'),sort_keys=True)+'\n').encode()

def sha(raw): return hashlib.sha256(raw).hexdigest()

def checked(root, path, digest, size):
    raw=(root/path).read_bytes()
    if len(raw)!=size or sha(raw)!=digest:raise ValueError('Source bytes differ: '+path)
    return raw

def store(root, path, raw):
    out=root/path;out.parent.mkdir(parents=True,exist_ok=True)
    if out.exists() and out.name!='catalog.json' and out.read_bytes()!=raw:raise ValueError('Hash path already differs: '+str(out))
    if not out.exists() or out.read_bytes()!=raw:out.write_bytes(raw)

def generation(document):
    return sha(encode({k:v for k,v in document.items() if k not in ('search_indices','partner_preferences')}))

def project(source,output,section):
    is_camera=section=='camera'; prefix='webcam' if is_camera else 'tv'
    old=json.loads((source/('catalog.json' if is_camera else 'catalog-v2.json')).read_bytes())
    if old.get('schema')!=2 or old.get('format')!='warder-country-shards-v1':raise ValueError('Unexpected source schema')
    # Native broadcaster metadata and provider definitions are TV only.
    new={k:v for k,v in old.items() if k not in ('countries','search_indices')} if not is_camera else {k:old[k] for k in ('schema','format')}
    new['countries']=[]
    ids=set();summary={};old_bytes=0;new_bytes=0
    for name,path,digest,size,tv,cameras in old['countries']:
        count=cameras if is_camera else tv
        if not count:continue
        raw=checked(source,path,digest,size); obj=json.loads(raw);rows=obj['rows']
        if obj['country']!=name or len(rows)!=tv+cameras:raise ValueError('Source shard count mismatch')
        projected=[r for r in rows if bool(r[3].get('camera'))==is_camera]
        if len(projected)!=count or any(r[0] in ids for r in projected):raise ValueError('Source identity mismatch')
        chosen={r[0] for r in projected};ids.update(chosen)
        shard={k:v for k,v in obj.items() if k not in ('rows','source_evidence','camera_source_attribution','tv_source_attribution')}
        shard['rows']=projected
        if 'source_evidence' in obj:shard['source_evidence']={k:v for k,v in obj['source_evidence'].items() if k in chosen}
        attr='camera_source_attribution' if is_camera else 'tv_source_attribution'
        if attr in obj:shard[attr]=obj[attr]
        blob=encode(shard);h=sha(blob)
        filename=Path(path).name.removesuffix('.json')
        slug=re.sub(r'-[a-f0-9]{12}$','',filename)
        relative='countries/'+slug+'-'+h[:12]+'.json'
        store(output,prefix+'/'+relative,blob)
        new['countries'].append([name,relative,h,len(blob),0 if is_camera else count,count if is_camera else 0])
        old_bytes+=len(raw);new_bytes+=len(blob)
        summary[name]={'rows':count,'old_bytes':len(raw),'new_bytes':len(blob)}
    ref=old['search_indices'][section]; metadata=json.loads(gzip.decompress(checked(source,*ref)))
    if metadata.get('generation')!=generation(old) or metadata.get('section')!=section:raise ValueError('Source search index mismatch')
    # Original indexed identities/labels and country groups are preserved
    # verbatim; only the generation fingerprint changes to the pure manifest.
    metadata['generation']=generation(new)
    raw=gzip.compress(encode(metadata),compresslevel=9,mtime=0)
    # Python/zlib versions differ only in the gzip OS header byte. Normalize
    # it to the original Unix value so existing approved hashes stay stable.
    raw=raw[:9]+bytes([3])+raw[10:]
    h=sha(raw);relative='search/'+section+'-'+h[:12]+'.json.gz'
    store(output,prefix+'/'+relative,raw);new['search_indices']={section:[relative,h,len(raw)]}
    manifest=encode(new);store(output,prefix+'/catalog.json',manifest)
    return {'countries':len(new['countries']),'rows':len(ids),'search_rows':sum(len(v) for v in metadata['countries'].values()),'source_shard_bytes':old_bytes,'pure_shard_bytes':new_bytes,'old_manifest_bytes':(source/('catalog.json' if is_camera else 'catalog-v2.json')).stat().st_size,'new_manifest_bytes':len(manifest),'old_search_bytes':ref[2],'new_search_bytes':len(raw),'manifest_sha256':sha(manifest),'countries_sizes':summary}

if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('source',type=Path);p.add_argument('output',type=Path);a=p.parse_args();print(json.dumps({s:project(a.source,a.output,s) for s in ('tv','camera')},ensure_ascii=False,indent=2))
