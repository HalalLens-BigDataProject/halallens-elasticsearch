import json, hashlib, re, copy
from pathlib import Path
from collections import Counter

root = Path('output/analysis/v5')
source = root / 'sensitive-review/knowledge-base-v5.json'
output = root / 'evidence-audit'
records = json.loads(source.read_text(encoding='utf-8-sig'))
def version(items):
    data=[{k:v for k,v in x.items() if k!='updated_at'} for x in sorted(items,key=lambda x:x['ingredient_id'])]
    return hashlib.sha256(json.dumps(data,sort_keys=True,ensure_ascii=False,separators=(',',':')).encode()).hexdigest()
assert version(records)=='d67c5a266262c6edaac2bbcd3b6b126f47d80a30f4e241fc72f217c3ddefb2e3', 'Unexpected input version'
original=copy.deepcopy(records)
changes=[]; pending=[]
ifan='https://ifanca.org/resources/halal-shoppers-guide-to-ingredients/'
for r in records:
    if r['classification']!='HALAL': continue
    if 'synthetic or mineral-based, with no inherent animal concern' not in r['reason'].lower(): continue
    name=r['ingredient_name']; codes=set(x.lower() for x in r.get('e_numbers',[]))
    old=copy.deepcopy(r)
    evidence=[]
    if 'e1000' in codes:
        status='MUSHBOOH'; reason='The legacy source identifies this code as cholic acid. Cholic acid is a bile acid; the code association and commercial origin require independent confirmation. The previous mineral/synthetic assertion is unsupported.'
        evidence=[{'title':'Cholic acid identity','source':'NIH PubChem','url':'https://pubchem.ncbi.nlm.nih.gov/compound/221493','description':'Identifies cholic acid as a primary bile acid; does not establish the E-number or supplier origin.'}]
    elif name=='invertase':
        status='MUSHBOOH'; reason='Invertase is an enzyme. Enzyme origin and production media require verification; the earlier mineral-origin assertion is unsupported.'
        evidence=[{'title':'The Enzyme Enigma','source':'IFANCA','url':'https://ifanca.org/resources/the-enzyme-enigma/','description':'Explains the need to investigate enzyme source and microbial culture media.'}]
    elif re.fullmatch(r'e\d+[a-z0-9()]*',name) and all(e.get('source')=='HalalLens' for e in r['evidence']):
        status='NEEDS_VERIFICATION'; reason='Legacy additive code lacks independently supported identity and classification in this record. The generic origin assertion is withdrawn pending review. This is not a finding of prohibition.'
    else:
        pending.append({'ingredient_id':r['ingredient_id'],'ingredient_name':name,'reason':r['reason'],'evidence':r['evidence']}); continue
    r.update(classification=status,origin='unknown',reason=reason,requires_verification=True,is_verified=False,evidence=evidence,updated_at='2026-12-11T17:02:02Z')
    changes.append({'before':old,'after':copy.deepcopy(r)})
assert len(records)==len(original)
for a,b in zip(original,records):
    for key in ('ingredient_id','ingredient_name','aliases','e_numbers'): assert a[key]==b[key]
output.mkdir(parents=True,exist_ok=True)
for name,data in [('knowledge-base-v5.json',records),('changes.json',changes),('pending-named-evidence-review.json',pending)]:
    (output/name).write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf-8')
summary={'records':len(records),'changed_records':len(changes),'transitions':dict(Counter(x['before']['classification']+' -> '+x['after']['classification'] for x in changes)),'named_generic_records_pending':len(pending),'classification_distribution':dict(Counter(x['classification'] for x in records)),'knowledge_base_version':version(records),'lookup_terms_unchanged':True,'all_records_independently_reviewed':False}
(output/'summary.json').write_text(json.dumps(summary,indent=2),encoding='utf-8'); print(json.dumps(summary,indent=2))
