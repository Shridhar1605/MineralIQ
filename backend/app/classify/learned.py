"""Portable JSON linear classifier; inference does not load a neural model."""
import collections
import functools
import math
import re

TOKEN=re.compile(r'(?u)\b\w\w+\b')


def features(text):
    text=text.lower();words=TOKEN.findall(text)
    counts=collections.Counter('w:'+w for w in words)
    counts.update('w:'+a+' '+b for a,b in zip(words,words[1:]))
    # Character fragments capture scientific names, spelling variants and formulae.
    for word in text.split():
        padded=' '+word+' '
        for n in (3,4,5):counts.update('c:'+padded[i:i+n] for i in range(max(1,len(padded)-n+1)))
    return counts


def text_of(r):return (r.get('title') or '')+'\n'+(r.get('abstract') or '')


class LinearClassifier:
    def __init__(self,artifact):
        self.artifact=artifact;self.vocab=artifact['vocabulary'];self.idf=artifact['idf']
        self.weights=artifact['weights'];self.bias=artifact['bias'];self.labels=artifact['labels']

    def probabilities(self,text):
        vector={self.vocab[k]:(1+math.log(n))*self.idf[self.vocab[k]] for k,n in features(text).items() if k in self.vocab}
        norm=math.sqrt(sum(v*v for v in vector.values())) or 1
        output={}
        for i,label in enumerate(self.labels):
            z=self.bias[i]+sum(self.weights[i][j]*v/norm for j,v in vector.items())
            output[label]=1/(1+math.exp(-max(-35,min(35,z))))
        return output

    def predict(self,title,abstract=''):
        p=self.probabilities((title or '')+'\n'+(abstract or ''));thresholds=self.artifact['thresholds']
        out={'mineral_ids':[],'stage_ids':[],'process_family_ids':[]}
        for label,value in p.items():
            if label.startswith('m:') and value>=thresholds[label]:out['mineral_ids'].append(label[2:])
            if label.startswith('s:') and value>=thresholds[label]:out['stage_ids'].append(label[2:])
        rp=p['relevant'];out['relevance']='in_scope' if rp>=.65 else 'out_of_scope' if rp<=.35 else 'uncertain'
        if out['relevance']=='out_of_scope':out['mineral_ids']=[];out['stage_ids']=[]
        out['uncertainty']='AI-trained classifier; probabilities are not independently calibrated'
        return out


@functools.lru_cache(maxsize=2)
def from_json(serialized):
    import json
    return LinearClassifier(json.loads(serialized))


def apply_classifier(c,record):
    import json
    row=c.execute('SELECT v.id,v.artifact FROM active_classifier a JOIN classifier_versions v ON v.id=a.version').fetchone()
    if not row:return record
    model=from_json(json.dumps(row['artifact'],sort_keys=True));return enrich_with(model,record,row['id'])


def enrich_with(model,record,version):
    from classify.lexicon import LexiconClassifier
    from search.store import ROOT
    from analytics.workspace import TAXONOMY
    r=dict(record);prediction=model.predict(r.get('title'),r.get('abstract'))
    families=LexiconClassifier(ROOT/'taxonomy/taxonomy_v1.json').predict(r.get('title'),r.get('abstract'))['process_family_ids']
    parent={f['id']:f['stage'] for f in TAXONOMY['process_families']}
    prediction['process_family_ids']=[f for f in families if parent[f] in prediction['stage_ids']]
    r.update(prediction);r['classifier_version']=version;r['classification_origin']='AI-trained linear model; process families use stage-gated lexicon'
    names={x['id']:x['name'] for k in ('minerals','value_chain_stages') for x in TAXONOMY[k]}
    r['tax_text']=' '.join(names[i] for i in r['mineral_ids']+r['stage_ids'])
    r.setdefault('provenance',{}).update({key:{'derived_by':version,'label_origin':'AI-trained','input_fields':['title','abstract']} for key in ('mineral_ids','stage_ids','relevance')})
    return r
