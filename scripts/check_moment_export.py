#!/usr/bin/env python3
"""Read-only exact-source check for the interim JSONL bridge, not V2 ingestion.

Never mint digests for an existing purpose export: only its producer knows which
records inference actually used. Success here does not establish authorization,
valid Activity membership, retention eligibility, or answer entailment.
"""
import argparse
import json
from pathlib import Path
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from semantic_memory.assistant_memory_bridge import MAX_BYTES,MAX_RECORDS,MomentBridge,digest


def check_sources(directory,export_path):
    directory=Path(directory)
    if directory.is_symlink() or not directory.is_dir():raise ValueError('Unavailable Moment directory')
    paths=sorted(directory.glob('*.jsonl'))
    if len(paths)>64:raise ValueError('Too many Moment files')
    records={};total=0
    for path in paths:
        raw=MomentBridge._read(path);total+=len(raw)
        if total>MAX_BYTES:raise ValueError('Moment snapshot too large')
        for line in raw.splitlines():
            if not line.strip():continue
            record=json.loads(line)
            if not isinstance(record,dict) or not isinstance(record.get('id'),str):
                raise ValueError('Invalid retained Moment')
            mid=record['id'];revision=digest(record)
            if mid in records and records[mid]!=revision:raise ValueError('Conflicting retained identity')
            records[mid]=revision
            if len(records)>MAX_RECORDS:raise ValueError('Too many Moments')
    export=json.loads(MomentBridge._read(Path(export_path)))
    if not isinstance(export,dict) or not isinstance(export.get('moments'),list):raise ValueError('Invalid export')
    items=export['moments']
    if not items or len(items)>MAX_RECORDS:raise ValueError('Empty or oversized export')
    result=dict(exported_moments=len(items),missing_digest=0,mismatched_digest=0,
        unavailable_source=0,authorization_checked=False,activity_membership_checked=False)
    seen=set()
    for item in items:
        if not isinstance(item,dict) or not isinstance(item.get('id'),str):raise ValueError('Invalid export identity')
        mid=item['id']
        if mid in seen:raise ValueError('Duplicate export identity')
        seen.add(mid)
        if not item.get('record_digest'):result['missing_digest']+=1
        elif mid not in records:result['unavailable_source']+=1
        elif item['record_digest']!=records[mid]:result['mismatched_digest']+=1
    result['source_digests_match']=not any(result[k] for k in ('missing_digest','mismatched_digest','unavailable_source'))
    return result


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--moments',type=Path,required=True)
    parser.add_argument('--export',type=Path,required=True)
    args=parser.parse_args()
    try:result=check_sources(args.moments,args.export)
    except (OSError,ValueError,TypeError):
        print(json.dumps({'source_digests_match':False,'error':'Inputs unavailable or invalid; no files changed'}))
        return 1
    print(json.dumps(result,indent=2))
    return 0 if result['source_digests_match'] else 1


if __name__=='__main__':raise SystemExit(main())
