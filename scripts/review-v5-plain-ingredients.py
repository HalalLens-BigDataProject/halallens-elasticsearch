import argparse, csv, hashlib, json
from pathlib import Path
from collections import Counter

parser = argparse.ArgumentParser()
parser.add_argument('--source', type=Path, default=Path('output/analysis/v5/inventory-expansion/knowledge-base-v5.json'))
parser.add_argument('--audit', type=Path, default=Path('output/analysis/v5/inventory-expansion/term-audit.csv'))
parser.add_argument('--output', type=Path, default=Path('output/analysis/v5/evidence-review'))
a = parser.parse_args()
records = json.loads(a.source.read_text(encoding='utf-8-sig'))
def version(rows):
    return hashlib.sha256(json.dumps([{k:v for k,v in r.items() if k!='updated_at'} for r in sorted(rows,key=lambda r:r['ingredient_id'])],sort_keys=True,ensure_ascii=False,separators=(',',':')).encode()).hexdigest()
assert version(records)=='d2e0fe8659b24e07754cae7759323723f8fba0f335cbf32632c75fdcdfe8e5b3', 'Unexpected source version'
# Explicit, narrow policy list; no substring or taxonomy-parent classification.
plant = set('turnip,blueberry,cardamom,buckwheat,rye flour,grapefruit,cornmeal,broccoli,mint,blackberry,beetroot,melon,thyme,fig,red onion,watermelon,cauliflower,white pepper,mandarin,papaya,sorghum,rosemary,brown rice,cumin,sweet potato,bay leaf,lettuce,radish,aubergine,raspberry,kale,pomegranate,sage,green bell pepper,white beans,tangerine,cucumber,plum,green peas,pear,lime,pumpkin,oregano,yellow corn flour,cabbage,apricot,shallot,leek,dill,whole wheat,oat flour,millet,quinoa,wild rice,tea,pea shoots'.split(','))
# Nutmeg excluded from automatic policy due to differing rulings; processed dairy, flavors and extracts excluded.
changes=[]
for r in records:
    name=r['ingredient_name']
    if name not in plant and name!='rock salt': continue
    assert r['classification']=='NEEDS_VERIFICATION' and not r['e_numbers']
    allowed={name,name.replace(' ','-')}
    if name=='rock salt': allowed.add('fr:sel gemme')
    assert set(r['aliases']) <= allowed, (name,r['aliases'])
    old=json.loads(json.dumps(r))
    r['classification']='HALAL'
    r['origin']='mineral' if name=='rock salt' else 'plant'
    r['reason']='Reference classification for the named plain ingredient only. Added ingredients, processing aids, contamination and supplier certification are not established by this record.'
    r['requires_verification']=False
    r['is_verified']=False
    r['updated_at']='2026-12-11T16:53:22+00:00'
    r['evidence']=[{'title':'Ingredient-level policy for plain foods','source':'Islamic Services of America','url':'https://www.halalcertification.org/halal-information','description':'General permissibility of ordinary plant foods; not certification of this product.'},{'title':'Ingredient risk matrix','source':'American Halal Foundation','url':'https://halalfoundation.org/halal-ingredients-matrix/','description':'Plain plant foods and salt are lower-risk categories; manufacturing and supplier requirements remain relevant.'}]
    if name=='rock salt': r['evidence']=r['evidence'][1:]
    changes.append({'ingredient_id':r['ingredient_id'],'name':name,'before':old,'after':r})
assert len(changes)==len(plant)+1
assert len({r['ingredient_id'] for r in records})==len(records)
lookup={}
def norm(s):return ' '.join(s.strip().lower().split())
for r in records:
    for s in [r['ingredient_name']]+r['aliases']+r['e_numbers']:
        k=norm(s); assert k not in lookup or lookup[k]['ingredient_id']==r['ingredient_id'];lookup[k]=r
# Reuse the prior audit for coverage: no lookup terms changed.
with a.audit.open(encoding='utf-8-sig') as f: rows=list(csv.DictReader(f))
assert len(rows)==50683
import unicodedata
def candidates(s):
    n=norm(s); result=set()
    for x in (n,norm(unicodedata.normalize('NFKC',n))):
        x=x.removeprefix('en:').strip();result.update([x,norm(x.replace('-',' '))])
    return result-{''}
changed_ids={c['ingredient_id'] for c in changes}; affected=0; freq=0
for row in rows:
    found={lookup[k]['ingredient_id'] for k in candidates(row['term']) if k in lookup}
    if len(found)==1 and found <= changed_ids and row['after']=='NEEDS_VERIFICATION':
        affected+=1; freq+=int(row['frequency'])
a.output.mkdir(parents=True,exist_ok=True)
for filename,data in [('knowledge-base-v5.json',records),('changes.json',changes),('summary.json',{'records':len(records),'lookup_terms':len(lookup),'reviewed_plain_records':len(changes),'classification_distribution':dict(Counter(r['classification'] for r in records)),'affected_matched_terms':affected,'affected_term_product_occurrences':freq,'knowledge_base_version':version(records),'coverage_changed':False,'supplier_certification_verified':False})]:
    (a.output/filename).write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
print((a.output/'summary.json').read_text())
