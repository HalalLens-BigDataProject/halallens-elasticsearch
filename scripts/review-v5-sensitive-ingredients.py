import json, hashlib, csv
from pathlib import Path
from collections import Counter
from datetime import datetime, timezone

ROOT = Path('output/analysis/v5')
SOURCE = ROOT / 'evidence-review/knowledge-base-v5.json'
OUTPUT = ROOT / 'sensitive-review'
IFANCA = 'https://ifanca.org/resources/halal-shoppers-guide-to-ingredients/'
AHF = 'https://halalfoundation.org/halal-ingredients-matrix/'
CODEX = 'https://www.fao.org/4/y2770e/y2770e08.htm'
EU = 'https://eur-lex.europa.eu/legal-content/EN/TXT/?uri=celex%3A32012R0231'
DAIRY = 'https://halalfoundation.org/insights/halal-cheese-dairy-certification/'
records = json.loads(SOURCE.read_text(encoding='utf-8-sig'))
def version(rows):
    return hashlib.sha256(json.dumps([{k:v for k,v in r.items() if k != 'updated_at'} for r in sorted(rows,key=lambda r:r['ingredient_id'])],sort_keys=True,ensure_ascii=False,separators=(',',':')).encode()).hexdigest()
assert version(records) == 'f903de5109aad0c86dd4efa672cdc0e9aa7c1e036138e138f5c6ba5e61c43a32'
by_name = {r['ingredient_name']:r for r in records}
assert len(by_name)==len(records)
changes=[]
def evidence(source,url,description):
    return dict(title='V5 sensitive ingredient review',source=source,url=url,description=description)
def revise(r,status,origin,reason,sources):
    before=json.loads(json.dumps(r))
    r.update(classification=status,origin=origin,reason=reason,requires_verification=status!='HALAL',is_verified=False,updated_at='2026-12-11T16:57:32+00:00')
    # Replace potentially contradictory imported status claims; preserve them in audit.
    r['evidence']=sources
    changes.append({'ingredient_id':r['ingredient_id'],'before':before,'after':r.copy()})
pork_names = '''pork collagen|pork skin|pork belly|pork shoulder|pork fillet|pork heart|pork leg|pork knuckle|pork spare ribs|pork rind|pork loin|minced pork|dehydrated pork broth|pork|rehydrated pork blood|pork stock|pork liver|pork sausage|pork by product|pork tongue|pork bone|pork meat|british pork|lard|porcine gelatin|pork breast|pork snouts|british outdoor bred pork'''.split('|')
beverages='''beer|rum|whisky|whiskey|vodka|champagne|brandy|cherry brandy|rose wine|liqueur wine|dark rum|scotch whisky|pomace brandy|gin|marsala wine|dry white wine|rice wine|marc de champagne|rum 60 vol|wine|teacher s blended scotch whisky|williams pear brandy|chablis wine|red wine|jamaican rum|white wine'''.split('|')
for n in pork_names:
    revise(by_name[n],'HARAM','animal','Explicit porcine ingredient; prohibited under the adopted Codex halal reference policy.',[evidence('FAO/WHO Codex',CODEX,'Porcine materials are excluded by the halal guidelines.'),evidence('IFANCA',IFANCA,'Porcine ingredients are excluded in the consumer guide.')])
for n in beverages:
    revise(by_name[n],'HARAM','alcoholic beverage','Named alcoholic beverage or spirit under the adopted policy; not an inference about vinegar, flavourings or non-beverage chemical alcohols.',[evidence('FAO/WHO Codex',CODEX,'Intoxicating beverages are excluded.'),evidence('IFANCA',IFANCA,'Consumer guide excludes alcoholic beverages.')])
# Explicit additive codes listed by IFANCA, without subtype inheritance.
codes=set('e304 e322 e422 e431 e432 e433 e434 e435 e436 e442 e445 e470a e470b e471 e472a e472b e472c e472d e472e e472f e473 e474 e475 e476 e477 e479 e481 e482 e483 e491 e492 e493 e494 e495 e570'.split())
for r in records:
    if codes.intersection(r['e_numbers']):
        revise(r,'MUSHBOOH',r['origin'],'The adopted IFANCA guide flags this additive for investigation. Verify feedstocks, formulation and processing with the supplier.',[evidence('IFANCA',IFANCA,'Listed among additives requiring investigation.')])
groups={
 'animal-source': ('gelatin|beef gelatin|fish gelatine|collagen|beef collagen|chicken fat|rendered chicken fat|animal based rennet','Verify animal species, applicable slaughter requirements and manufacturing controls.'),
 'emulsifier': ('monoglycerides|distilled monoglycerides|ethoxylated mono and diglycerides|vegetable mono and diglycerides|calcium stearoyl lactylate|calcium stearate|glycerol monostearate|e482i - calcium stearoyl lactylate','Verify fatty-acid and glycerol feedstocks and processing aids; a plant label alone is not a supplier certificate.'),
 'dairy': ('whey|whey powder|whey protein|acid whey|sweet whey|condensed whey|whey product|whey permeate|concentrated whey|concentrated whey protein|whey protein isolate|sweet whey powder|reduced lactose whey|cultured whey|dairy whey|reduced mineral whey powder|enzyme modified cheese|casein|calcium caseinate','Verify coagulants, enzyme origin and manufacturing process where applicable.'),
 'enzyme': ('enzyme|enzymes|rennet|vegetarian rennet|microbial rennet|coagulating enzyme|microbial coagulating enzyme','Verify enzyme origin, fermentation media and processing aids.'),
 'flavor': ('natural flavors|vanilla extract|pure vanilla extract|natural vanilla extract|bourbon vanilla extract|natural rum flavouring|rum flavouring|bacon flavouring|natural pork flavouring|natural cheese flavouring|cheese flavouring|butter natural flavouring','Verify actual source, carriers and solvents; flavour name alone does not establish composition.'),
 'vitamin': ('vitamin a|vitamin d|vitamin d yeast','Verify vitamin source, carriers and manufacturing process.'),
 'yeast': ('autolyzed yeast|yeast extract powder|yeast extract aroma','Verify growth media, processing aids and formulation.'),
 'ambiguous-meat': ('bacon|smoked bacon|bacon grease|ham|cooked ham|british ham|smoked ham with natural juices','Verify species; conventional pork versions are prohibited, but the generic name alone does not exclude alternative meats.'),
 'insect': ('shellac','Insect-derived glazing material; adopted AHF risk policy requires review. Juristic treatment may vary.')}
for group,(names,reason) in groups.items():
    for n in names.split('|'):
        if n not in by_name:
            if n=='gelatin': continue
            raise ValueError(n)
        r=by_name[n]
        if r['classification']=='HARAM': continue
        ev=[evidence('American Halal Foundation',AHF,'Risk-based supplier verification guidance for this ingredient family.')]
        if group=='dairy': ev.append(evidence('American Halal Foundation',DAIRY,'Dairy coagulant and culture source verification.'))
        revise(r,'MUSHBOOH','insect' if group=='insect' else r['origin'],reason,ev)
# Preserve disputed cochineal classification as a policy-specific conservative choice, not consensus.
r=by_name['cochineal']; revise(r,'MUSHBOOH','insect','Insect-derived colour; halal treatment varies by authority. Adopted conservative screening policy requires verification rather than asserting a universal prohibition.',[evidence('American Halal Foundation',AHF,'Lists carmine/cochineal as high risk.'),evidence('LPPOM MUI','https://halalmui.org/menegaskan-kehalalan-karmin/','Describes conditional permissibility under the MUI fatwa.'),evidence('Federal Territories Mufti Office','https://www.muftiwp.gov.my/ms/artikel/irsyad-hukum/umum/5812-irsyad-al-fatwa-siri-ke-817-hukum-makan-perwarna-daripada-serangga-cochineal-dalam-produk-makanan-dan-minuman','Explains a restrictive juristic view.')])
assert len({x['ingredient_id'] for x in changes})==len(changes), 'Duplicate review'
OUTPUT.mkdir(parents=True,exist_ok=True)
(OUTPUT/'knowledge-base-v5.json').write_text(json.dumps(records,ensure_ascii=False,indent=2),encoding='utf-8')
(OUTPUT/'changes.json').write_text(json.dumps(changes,ensure_ascii=False,indent=2),encoding='utf-8')
summary={'records':len(records),'reviewed_records':len(changes),'status_changes':sum(c['before']['classification']!=c['after']['classification'] for c in changes),'transitions':dict(Counter(c['before']['classification']+' -> '+c['after']['classification'] for c in changes)),'classification_distribution':dict(Counter(r['classification'] for r in records)),'knowledge_base_version':version(records),'supplier_certification_verified':False,'all_records_independently_reviewed':False}
(OUTPUT/'summary.json').write_text(json.dumps(summary,indent=2),encoding='utf-8')
print(json.dumps(summary,indent=2))
