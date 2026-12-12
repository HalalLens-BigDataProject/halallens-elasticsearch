import argparse, csv, hashlib, json, re, unicodedata
from collections import Counter, defaultdict
from pathlib import Path

p = argparse.ArgumentParser()
p.add_argument('--base', default='output/analysis/v5/data-driven/knowledge-base-v5.json')
p.add_argument('--inventory', default='output/analysis/v5/data-driven/term-audit.csv')
p.add_argument('--context', default='output/analysis/v5/ingredient-context-restored.jsonl')
p.add_argument('--output', default='output/analysis/v5/inventory-expansion')
a = p.parse_args()
records = json.loads(Path(a.base).read_text(encoding='utf-8-sig'))
rows = list(csv.DictReader(Path(a.inventory).open(encoding='utf-8-sig')))
out = Path(a.output); out.mkdir(parents=True, exist_ok=True)
def norm(s): return ' '.join(s.strip().lower().split())
def candidates(s):
    n = norm(s)
    return {v for x in (n, norm(unicodedata.normalize('NFKC',n))) for v in (x.removeprefix('en:').strip(), norm(x.removeprefix('en:').replace('-', ' '))) if v}
def terms(r): return [r['ingredient_name']] + r.get('aliases',[]) + r.get('e_numbers',[])
def index():
    d=defaultdict(set)
    for r in records:
        for t in terms(r): d[norm(t)].add(r['ingredient_id'])
    return d
lookup=index(); before={k:set(v) for k,v in lookup.items()}; byid={r['ingredient_id']:r for r in records}
def owners(t,d=None):
    d=lookup if d is None else d
    return set().union(*(d.get(v,set()) for v in candidates(t)))
unknown={r['term']:r for r in rows if r['after']=='UNKNOWN'}
observed=defaultdict(set)
for t in unknown:
    for c in candidates(t): observed[c].add(t)
changes=[]; skipped=[]
EU='https://eur-lex.europa.eu/eli/reg/2012/231/2024-02-12/eng'
FDA='https://www.hfpappexternal.fda.gov/scripts/fdcc/index.cfm?id=SHELLACPURIFIED&set=IndirectAdditives'
def alias(name,target,url,reason):
    if not observed.get(name): return
    ids=owners(target)
    if len(ids)!=1 or owners(name):
        skipped.append({'term':name,'reason':'Target not unique or term already matched'}); return
    r=byid[next(iter(ids))]; r.setdefault('aliases',[]).append(name); lookup[name].add(r['ingredient_id'])
    changes.append({'action':'alias','term':name,'target':r['ingredient_name'],'id':r['ingredient_id'],'source':url,'reason':reason})
for name,target in [('confectioner s glaze','e904'),('confectioners glaze','e904')]:
    alias(name,target,FDA,'FDA lists confectioner’s glaze as a name for purified shellac.')
# Specific additive subtypes are not merged into parent records.
# Do not infer a specific subtype from an unqualified label.
# Exact food-label identities: no new halal rulings. No substring rules or stripping of meaningful modifiers.
labels='''calcium stearoyl lactylate
canola
monoglycerides
calcium stearate
propylene glycol monoesters
hydrolyzed corn
crisp rice
cultured whey
natural hickory smoke flavor
pretzels
bacterial culture
sheeps milk
medium chain triglycerides
sweetcream buttermilk
chicken breast with rib meat
cultured pasteurized grade a nonfat milk
cultured pasteurized part skim milk
cultured pasteurized skim milk
modified soy protein
raisin paste
almondmilk
vegetable oil shortening
dairy cream
hydrolyzed soy and corn protein
d calcium pantothenate
disodium edta
ripe olives
instant tea
yellow corn meal
cottonseed vegetable oil
vegetable gums
degermed yellow corn meal
semolina wheat flour
cultured pasteurized grade a lowfat milk
molasses powder
dairy whey
cultured pasteurized grade a milk
reduced mineral whey powder
artificial butter flavor
refinery syrup
aged cayenne red peppers
evaporated cane sugar
natural and artificial vanilla flavor
pasteurized process cheddar cheese
coconut with sodium metabisulfite
enriched egg noodles
artificial coloring
diced tomatoes in juice
precooked yellow corn meal
enzyme modified cheese
sweet cream
beta carotene color
chicken base
confectionery coating
propylene glycol monoester
degerminated yellow corn meal
hydrolyzed soy
natural vitamin e
nisin preparation
annatto extract color
propylene glycol mono and diesters of fats and fatty acids
carbohydrate gum
green chilies
modified cellulose
anhydrous dextrose
expeller pressed high oleic oil
fd c red 40 lake
milled corn
cultured wheat flour
pasteurized process american cheese
pasteurized sweet cream
annatto for color
gum tragacanth
cultured part skim milk
salad dressing
dark sweet chocolate
propylene glycol mono and diesters of fatty acids
cultured buttermilk
degerminated yellow corn flour
icing
milled cane sugar
oleoresin turmeric
cultured pasteurized nonfat milk
rebaudioside a
brown long grain rice
grill flavor
hickory smoke flavor
cookies
rendered chicken fat
enriched macaroni product
yeast nutrients
alum'''.splitlines()
# Require an observed exact label and at least one restored context containing the same words.
def textnorm(s): return ' '.join(re.sub(r'[^\w]+',' ',unicodedata.normalize('NFKC',s).casefold()).split())
needed={t for name in labels for t in observed.get(name,())}
contexts={}
with Path(a.context).open(encoding='utf-8-sig') as f:
    for line in f:
        x=json.loads(line)
        if x['term'] in needed: contexts[x['term']]=x['examples']
for name in labels:
    hits=observed.get(name,set())
    if not hits or owners(name): continue
    proof=[]
    for t in sorted(hits):
        for e in contexts.get(t,[]):
            txt=e.get('ingredients_text') or ''
            if ' '+textnorm(name)+' ' in ' '+textnorm(txt)+' ':
                proof.append(str(e['barcode'])); break
    if not proof:
        skipped.append({'term':name,'reason':'No literal occurrence in restored examples'}); continue
    identifier='v5-data-'+hashlib.sha256(name.encode()).hexdigest()[:24]
    if identifier in byid: raise ValueError('Duplicate ID')
    reason='Observed food-label term; exact composition, source and halal suitability have not been independently established.'
    if name=='canola': reason='Label identifies canola without consistently specifying the form; do not assume it is canola oil. Source and composition require review.'
    r=dict(ingredient_id=identifier,ingredient_name=name,aliases=[],e_numbers=[],classification='NEEDS_VERIFICATION',origin='unknown',reason=reason,is_verified=False,requires_verification=True,updated_at='2026-12-11T00:00:00Z',evidence=[dict(title='Observed food label',source='Open Food Facts dataset',url='https://world.openfoodfacts.org/',description='Literal wording observed in restored label examples; not halal certification. Example barcodes: '+', '.join(proof))])
    records.append(r);byid[identifier]=r;lookup[name].add(identifier)
    changes.append({'action':'review_record','term':name,'id':identifier,'example_barcodes':proof})
assert len(byid)==len(records)
assert all(len(v)==1 for v in lookup.values())
assert all(len(owners(t)|lookup[t])==1 for t in lookup)
counts=Counter(); audit=[]
for row in rows:
    t=row['term']; f=int(row['frequency']); old=owners(t,before); new=owners(t)
    if len(old)==1 and old!=new: raise ValueError('Existing match changed: '+t)
    counts['total_frequency']+=f
    if len(old)==1: counts['before_matched']+=f
    if len(new)==1: counts['after_matched']+=f
    if not old and len(new)==1:
        counts['new_terms']+=1;counts['new_frequency']+=f
        counts['new_review_frequency' if byid[next(iter(new))]['classification']=='NEEDS_VERIFICATION' else 'new_other_frequency']+=f
    audit.append(dict(term=t,frequency=f,before=row['after'],after=byid[next(iter(new))]['classification'] if len(new)==1 else 'UNKNOWN'))
summary=dict(counts,records=len(records),lookup_terms=len(lookup),actions=dict(Counter(c['action'] for c in changes)),classification_distribution=dict(Counter(r['classification'] for r in records)),coverage_percent=100*counts['after_matched']/counts['total_frequency'])
for n,v in [('knowledge-base-v5.json',records),('summary.json',summary),('changes.json',changes),('skipped.json',skipped)]: (out/n).write_text(json.dumps(v,indent=2,ensure_ascii=False),encoding='utf-8')
with (out/'term-audit.csv').open('w',encoding='utf-8-sig',newline='') as f:
    w=csv.DictWriter(f,fieldnames=list(audit[0]));w.writeheader();w.writerows(audit)
print(json.dumps(summary,indent=2))
