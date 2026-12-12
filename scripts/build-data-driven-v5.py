import argparse,csv,json,hashlib,unicodedata, re
from pathlib import Path
from collections import Counter,defaultdict
from datetime import datetime,timezone
p=argparse.ArgumentParser(); p.add_argument('--base',default='output/analysis/v5/identity-resolution/knowledge-base-v5.json'); p.add_argument('--inventory',default='output/analysis/v5/complete-taxonomy-resolution.csv'); p.add_argument('--output',default='output/analysis/v5/data-driven'); a=p.parse_args()
records=json.loads(Path(a.base).read_text(encoding='utf-8-sig')); rows=list(csv.DictReader(Path(a.inventory).open(encoding='utf-8-sig'))); out=Path(a.output);out.mkdir(parents=True,exist_ok=True)
def norm(s):return ' '.join(s.strip().lower().split())
def candidates(s):
    n=norm(s); return {v for x in (n,norm(unicodedata.normalize('NFKC',n))) for v in (x.removeprefix('en:').strip(),norm(x.removeprefix('en:').replace('-',' '))) if v}
def terms(r):return [r['ingredient_name']]+r.get('aliases',[])+r.get('e_numbers',[])
def index():
    d=defaultdict(set)
    for r in records:
        for t in terms(r):d[norm(t)].add(r['ingredient_id'])
    return d
lookup=index(); byid={r['ingredient_id']:r for r in records}; changes=[]
def owners(t):return set().union(*(lookup.get(v,set()) for v in candidates(t)))
def evidence(title,source,url,description):return dict(title=title,source=source,url=url,description=description)
IF='https://ifanca.org/resources/halal-shoppers-guide-to-ingredients/'
EU='https://eur-lex.europa.eu/legal-content/EN/TXT/?uri=celex%3A32012R0231'
FDA='https://www.fda.gov/food/food-additives-and-gras-ingredients-information-consumers/types-food-ingredients'
OFF='https://world.openfoodfacts.org/'
def revise(key,status,origin,reason,ev):
    ids=owners(key)
    if len(ids)!=1:raise ValueError((key,ids))
    r=byid[next(iter(ids))];old=r['classification'];r.update(classification=status,origin=origin,reason=reason,is_verified=False,requires_verification=status!='HALAL',evidence=ev);changes.append(dict(action='revise',term=key,id=r['ingredient_id'],before=old,after=status))
revise('e904','NEEDS_VERIFICATION','insect','Shellac is derived from lac insect secretion. Halal acceptability requires a specified certification policy and manufacturing evidence.',[evidence('EU additive specifications','European Commission',EU,'Identifies shellac as insect-derived resin; does not establish halal status.')])
revise('e375','NEEDS_VERIFICATION','unknown','INS 375 identifies nicotinic acid, not lecithin. Manufacturing and halal suitability require review.',[evidence('International numbering system','Codex Alimentarius','https://www.fao.org/fao-who-codexalimentarius/sh-proxy/en/?lnk=1&url=https%3A%2F%2Fworkspace.fao.org%2Fsites%2Fcodex%2FStandards%2FCXG+36-1989%2FCXG_036e.pdf','INS 375 is nicotinic acid.'),evidence('Ingredient guidance','IFANCA',IF,'Niacin is a source-sensitive ingredient in the guide.')])
for key in ('vinegar','distilled vinegar'):
    revise(key,'HALAL','fermentation','Ordinary vinegar is permissible under the project reference policy; added ingredients and specific manufacturing remain unverified.',[evidence('Vinegar guidance','IFANCA','https://ifanca.org/resources/another-warning-dont-ignore-flavors-in-your-food/','The guidance distinguishes permissible vinegar from alcohol.')])
for key in ('e330','e101'):
    revise(key,'NEEDS_VERIFICATION','unknown','Ingredient identity is known; prior generic source description is not sufficient to establish manufacturing origin or halal suitability.',[evidence('Additive identity specifications','European Commission',EU,'Identity reference only; no product-level halal certification.')])
lookup=index()
def alias(term,target):
    ids=owners(target);existing=owners(term)
    if len(ids)!=1 or (existing and existing!=ids):return False
    if existing:return True
    r=byid[next(iter(ids))];v=norm(term).removeprefix('en:');r.setdefault('aliases',[]).append(v);lookup[v].add(r['ingredient_id']);changes.append(dict(action='alias',term=term,id=r['ingredient_id'],target=r['ingredient_name']));return True
# Narrow exact synonyms only; never merge additive subtypes.
for term,target in [('cellulose gel','e460i'),('chopped tomatoes','chopped tomato'),('nicotinic acid','e375')]:alias(term,target)
# New label identities, not automatic halal rulings. Distinct variants remain distinct.
manual=['condensed milk','annatto color','cultured pasteurized milk','lactic acid starter culture','ethoxylated mono and diglycerides','distilled monoglycerides','autolyzed yeast','vegetable mono and diglycerides','evaporated cane syrup','reduced lactose whey','cultured skim milk','condensed skimmed milk','cultured dextrose','hydrolyzed corn gluten','cultured nonfat milk','white mineral oil','cultured grade a non fat milk','vitamin e acetate','interesterified soybean oil','pea shoots','brown rice protein','rice fibre','clotted cream','cooked wild rice']
# Only add labels actually present in the inventory, with conservative review status.
observed=defaultdict(list)
for row in rows:
    for c in candidates(row['term']):observed[c].append(row)
def add(name,aliases,ev):
    if any(owners(t) for t in [name]+aliases):return False
    identifier='v5-data-'+hashlib.sha256(name.encode()).hexdigest()[:24]
    r=dict(ingredient_id=identifier,ingredient_name=name,aliases=sorted(set(aliases)-{name}),e_numbers=[],classification='NEEDS_VERIFICATION',origin='unknown',is_verified=False,requires_verification=True,reason='Ingredient label identity retained for review; source, composition and processing have not been independently established.',updated_at='2026-12-11T00:00:00Z',evidence=ev)
    records.append(r);byid[identifier]=r
    for t in terms(r):lookup[norm(t)].add(identifier)
    changes.append(dict(action='new_review_record',term=name,id=identifier));return True
for name in manual:
    hits=observed.get(name,[])
    if hits and any(x['current_classification']=='UNKNOWN' for x in hits):
        add(name,[],[evidence('Observed ingredient label','Open Food Facts dataset',OFF,'Observed label wording; identity and halal status still require independent review.')])
# Resolve unique taxonomy identities that were not matched. Keep families as review records, not specific additives.
for row in rows:
    if row['current_classification']!='UNKNOWN' or row['identity_resolution']!='EXACT_TAXONOMY_IDENTITY' or owners(row['term']):continue
    t=json.loads(row['taxonomy_identities'])[0]; name=t.get('names',{}).get('en'); key=t['identity'].split('|',1)[1]
    if not name:continue
    if alias(row['term'],key) or alias(row['term'],name):continue
    if owners(key) or owners(name):continue
    name=norm(name);term=norm(row['term']).removeprefix('en:');add(name,[term],[evidence('Taxonomy identity','Open Food Facts',OFF,'Exact supplied taxonomy identity: '+key+'; no halal ruling established.')])
# Validate against Scala candidates and local exact key owners.
lookup=index(); assert all(len(v)==1 for v in lookup.values());assert len(byid)==len(records)
conflicts=[t for t in lookup if len(owners(t)|lookup[t])>1];assert not conflicts,conflicts[:10]
# Compare same V4 term inventory using current matcher; counts are term-product frequencies, not unique products or accuracy.
base=json.loads(Path(a.base).read_text(encoding='utf-8-sig'));old=defaultdict(set)
for r in base:
    for t in terms(r):old[norm(t)].add(r['ingredient_id'])
summary=Counter(); audit=[]
for row in rows:
    t=row['term'];f=int(row['clean_product_frequency']); prior=set().union(*(old.get(v,set()) for v in candidates(t))); after=owners(t)
    summary['terms']+=1;summary['frequency_total']+=f
    if len(prior)==1:summary['before_matched_frequency']+=f
    if len(after)==1:summary['after_matched_frequency']+=f
    if not prior and len(after)==1:summary['newly_matched_terms']+=1;summary['newly_matched_frequency']+=f
    if len(after)>1:summary['ambiguous_terms']+=1
    audit.append(dict(term=t,frequency=f,before='MATCHED' if len(prior)==1 else 'UNRESOLVED',after=byid[next(iter(after))]['classification'] if len(after)==1 else 'UNKNOWN'))
for name,data in [('knowledge-base-v5.json',records),('changes.json',changes),('summary.json',dict(summary,records=len(records),lookup_terms=len(lookup),classification_distribution=dict(Counter(r['classification'] for r in records)),actions=dict(Counter(c['action'] for c in changes))))]: (out/name).write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf-8')
with (out/'term-audit.csv').open('w',encoding='utf-8-sig',newline='') as f:w=csv.DictWriter(f,fieldnames=list(audit[0]));w.writeheader();w.writerows(audit)
print((out/'summary.json').read_text())
