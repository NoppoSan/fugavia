"""Conditional inverses for user-initiated, non-linear undo of individual log rows."""
from collections import Counter
from copy import deepcopy
import library as lib


def delta(old, new):
    result=[]
    def compare(a,b,track=None):
        for key in sorted(a.keys()|b.keys()):
            if (not track and key=='tracks') or (key in a and key in b and a[key]==b[key]):
                continue
            if track and key=='notes':
                x,y=(Counter(map(tuple,r[key])) for r in (a,b))
                result.append(dict(track=track,notes=[dict(note=list(n),before=x[n],after=y[n])
                                                     for n in sorted(x.keys()|y.keys()) if x[n]!=y[n]]))
                continue
            result.append(dict(track=track,key=key,before=[a[key]] if key in a else [],
                               after=[b[key]] if key in b else []))
    compare(old,new)
    a,b=({t['id']:t for t in p['tracks']} for p in (old,new))
    if a.keys()==b.keys() and list(a)!=list(b):
        result.append(dict(order=list(a),expected=list(b)))
    for k in a.keys()&b.keys():compare(a[k],b[k],k)
    for i,t in enumerate(old['tracks']):
        if t['id'] not in b:result.append(dict(insert=t,index=i))
    for t in new['tracks']:
        if t['id'] not in a:result.append(dict(remove=t))
    return result


def reverse(p,changes):
    conflict='同じ箇所に後の編集があります。後の編集を残すため取り消しませんでした。'
    doc=deepcopy(p)
    by_id={t['id']:t for t in doc['tracks']}
    for step in changes:
        if 'order' in step:
            lib.must([t['id'] for t in doc['tracks']]==step['expected'],conflict)
            doc['tracks']=[by_id[k] for k in step['order']]
        elif 'insert' in step:
            t=step['insert']
            lib.must(t['id'] not in by_id,conflict)
            doc['tracks'].insert(step['index'],t)
        elif 'remove' in step:
            lib.must(step['remove'] in doc['tracks'],conflict)
            doc['tracks'].remove(step['remove'])
        else:
            row=by_id.get(step['track']) if step['track'] else doc
            lib.must(row,conflict)
            if 'notes' in step:
                counts=Counter(map(tuple,row['notes']))
                for event in step['notes']:
                    n=tuple(event['note'])
                    lib.must(counts[n]==event['after'],conflict)
                    counts[n]=event['before']
                row['notes']=sorted(map(list,counts.elements()),key=lambda n:n[0])
            else:
                k=step['key']
                lib.must(([row[k]] if k in row else [])==step['after'],conflict)
                if step['before']:row[k]=step['before'][0]
                else:row.pop(k)
    return lib.validate(doc)
