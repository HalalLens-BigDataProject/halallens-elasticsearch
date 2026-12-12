import argparse, csv, json, hashlib, re, unicodedata
from pathlib import Path
from collections import Counter, defaultdict
from datetime import datetime, timezone

p=argparse.ArgumentParser()
p.add_argument('--input',type=Path,required=True)
p.add_argument('--output',type=Path,required=True)
a=p.parse_args(); a.output.mkdir(parents=True,exist_ok=True)
records=json.loads((a.input/'knowledge-base-v5.json').read_text(encoding='utf-8-sig'))
rows=list(csv.DictReader((a.input/'complete-taxonomy-resolution.csv').open(encoding='utf-8-sig')))
assert len(records)==3480 and len(rows)==50683
before=Counter(r['classification'] for r in records)
byname={r['ingredient_name']:r for r in records}; changes=[]
now=datetime.now(timezone.utc).isoformat()
def norm(s): return ' '.join(s.lower().strip().split())
def candidates(s):
    s=norm(s).removeprefix('en:').strip()
    return set(filter(None,[s,norm(s.replace('-',' '))]))
def index():
    out=defaultdict(set)
    for r in records:
        for t in [r['ingredient_name'],*r['aliases'],*r['e_numbers']]: out[norm(t)].add(r['ingredient_id'])
    return out
def resolve(t,idx): return set().union(*(idx.get(c,set()) for c in candidates(t)))
def edit(name,status,origin,reason,url,source):
    r=byname[name]; old=r.copy(); r.update(classification=status,origin=origin,reason=reason,requires_verification=status!='HALAL',is_verified=False,updated_at=now)
    r['evidence']=[*r['evidence'],dict(title='V5 review',source=source,url=url,description='Ingredient-level reference; not supplier or product certification.')]
    changes.append(dict(ingredient=name,old_status=old['classification'],new_status=status,old_reason=old['reason'],new_reason=reason))
def alias(name,term):
    r=byname[name]; idx=index(); keys=candidates(term)
    if resolve(term,idx)-{r['ingredient_id']}: return False
    key=norm(term).removeprefix('en:').strip()
    if key in idx: return False
    r['aliases']=sorted(set(r['aliases']+[key])); r['updated_at']=now
    changes.append(dict(ingredient=name,added_alias=key)); return True
# Undo two non-equivalent aliases from the initial candidate.
for name,term in [('canola oil','canola'),('mono and diglycerides','monoglycerides')]:
    r=byname[name]; r['aliases'].remove(term); r['updated_at']=now; changes.append(dict(ingredient=name,removed_alias=term))
IF='https://ifanca.org/resources/frequently-asked-questions-spring-2002/'
EU='https://eur-lex.europa.eu/legal-content/EN/TXT/?uri=celex%3A32012R0231'
edit('curcumin','NEEDS_VERIFICATION','plant','Curcumin E100 is extracted from turmeric; extraction solvents and formulation require verification.',EU,'EU additive specifications')
for name in ['cellulose','e460i - microcrystalline cellulose','e460ii - powdered cellulose']:
    edit(name,'HALAL','plant','Food-grade cellulose is derived from fibrous plant material. Pure ingredient is permissible under project policy; processing and formulation are not certified.',EU,'EU additive specifications')
for name in ['fresh garlic','roasted peanut','wheat gluten','malted barley']:
    edit(name,'HALAL','plant','Named plant food in its pure form under the project ingredient policy; added substances and manufacturing remain unverified.','https://ifancahalal.pk/our-food/','IFANCA general guidance; project policy inference')
for name in ['milk powder','skimmed milk powder','egg yolk','egg white']:
    edit(name,'HALAL','animal','Plain milk or ordinary food egg from permissible animals under the project ingredient policy; added substances and manufacturing remain unverified.','https://ifanca.org/resources/milk-a-choice-beverage/' if 'milk' in name else IF,'IFANCA general guidance; project policy inference')
edit('e322i - lecithin','MUSHBOOH','variable','Lecithin source is unspecified; plant and permissible animal sources are possible, and source verification is required.',IF,'IFANCA')
# Keep generic and source-sensitive ingredients separate. No parent-rule inheritance.
alias('roasted peanut','roasted-peanuts'); alias('roasted peanut','roasted peanuts'); alias('fresh garlic','bg:пресен-чесън')
# Audit every term using the existing Scala candidate semantics; no fuzzy acceptance.
idx=index(); byid={r['ingredient_id']:r for r in records}
assert len(byid)==len(records) and all(len(v)==1 for v in idx.values())
assert {r['ingredient_id'] for r in records if r['classification']=='HARAM'}=={r['ingredient_id'] for r in json.loads((a.input/'knowledge-base-v5.json').read_text(encoding='utf-8-sig')) if r['classification']=='HARAM'}
counts=Counter(); freq=Counter(); audit=[]; new_conflicts=[]
for row in rows:
    ids=resolve(row['term'],idx)
    r=byid[next(iter(ids))] if len(ids)==1 else None
    status=r['classification'] if r else ('AMBIGUOUS' if ids else 'UNKNOWN')
    if status=='AMBIGUOUS' and row['current_classification']!='AMBIGUOUS': new_conflicts.append(row['term'])
    counts[status]+=1; freq[status]+=int(row['clean_product_frequency'])
    audit.append(dict(term=row['term'],clean_product_frequency=row['clean_product_frequency'],previous_status=row['current_classification'],status=status,ingredient_id=r['ingredient_id'] if r else '',review_state='REFERENCE_NOT_INDEPENDENTLY_VERIFIED' if r else 'UNRESOLVED',taxonomy_resolution=row['identity_resolution']))
assert not new_conflicts,new_conflicts
records.sort(key=lambda r:r['ingredient_id']); version=hashlib.sha256(json.dumps([{k:v for k,v in r.items() if k!='updated_at'} for r in records],sort_keys=True,ensure_ascii=False,separators=(',',':')).encode()).hexdigest()
summary=dict(records=len(records),lookup_terms=len(idx),before=dict(before),after=dict(Counter(r['classification'] for r in records)),changes=len(changes),inventory_terms=len(rows),inventory_status=dict(counts),term_product_frequency=dict(freq),new_match_conflicts=len(new_conflicts),knowledge_base_version=version,independent_verification=False)
for name,obj in [('knowledge-base-v5.json',records),('v5-refinement-summary.json',summary),('v5-refinement-changes.json',changes)]: (a.output/name).write_text(json.dumps(obj,ensure_ascii=False,indent=2),encoding='utf-8')
with (a.output/'v5-term-audit.csv').open('w',encoding='utf-8-sig',newline='') as f:
    w=csv.DictWriter(f,fieldnames=list(audit[0])); w.writeheader(); w.writerows(audit)
print(json.dumps(summary,indent=2))
