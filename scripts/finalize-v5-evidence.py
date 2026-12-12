import argparse
import copy
import hashlib
import json
from collections import Counter
from pathlib import Path


def version(records):
    data = [{k:v for k,v in r.items() if k != 'updated_at'} for r in sorted(records,key=lambda r:r['ingredient_id'])]
    return hashlib.sha256(json.dumps(data,sort_keys=True,ensure_ascii=False,separators=(',',':')).encode('utf-8')).hexdigest()


def terms(records):
    return {(' '.join(t.strip().lower().split()),r['ingredient_id']) for r in records for t in [r['ingredient_name']]+r.get('aliases',[])+r.get('e_numbers',[])}


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--source',default='output/analysis/v5/evidence-audit/knowledge-base-v5.json')
    parser.add_argument('--pending',default='output/analysis/v5/evidence-audit/pending-named-evidence-review.json')
    parser.add_argument('--output',default='output/analysis/v5/final-review')
    args=parser.parse_args()
    records=json.loads(Path(args.source).read_text(encoding='utf-8-sig'))
    pending=json.loads(Path(args.pending).read_text(encoding='utf-8-sig'))
    assert version(records)=='30e9e48269c0f38f5f2143445a3bd4146e4441787e86b55d4d822e1f5f9da1ea','Unexpected input version'
    ids={r['ingredient_id'] for r in pending}
    assert len(ids)==len(pending)==207
    original=copy.deepcopy(records)
    by_id={r['ingredient_id']:r for r in records}
    assert len(by_id)==len(records)==3595
    retained={'ADD-E170':'calcium carbonate','ADD-E508':'potassium chloride','ADD-E509':'calcium chloride','ADD-E551':'silicon dioxide'}
    matrix='https://halalfoundation.org/halal-ingredients-matrix/'
    supplier='https://halalfoundation.org/halal-supplier-vetting-process/'
    eu='https://eur-lex.europa.eu/legal-content/EN/TXT/?uri=celex%3A32012R0231'
    changes=[]
    for item in pending:
        r=by_id[item['ingredient_id']]
        assert r['classification']=='HALAL' and r['reason']==item['reason']
        before=copy.deepcopy(r)
        if r['ingredient_id'] in retained:
            assert r['ingredient_name']==retained[r['ingredient_id']]
            r['origin']='mineral'
            r['reason']='Reference HALAL for the identified low-risk inorganic ingredient; the AHF risk matrix lists this material among low-to-medium risk examples. Supplier formulation, processing aids and contamination have not been verified.'
            r['requires_verification']=False
            evidence=[{'title':'Halal ingredient risk matrix','source':'American Halal Foundation','url':matrix,'description':'Identifies this ingredient as a low-to-medium risk example; not a supplier certificate.'}]
        elif r['ingredient_id']=='ADD-E415':
            r['classification']='MUSHBOOH'
            r['origin']='fermentation'
            r['requires_verification']=True
            r['reason']='Xanthan gum is made by microbial fermentation and solvent recovery. The actual growth medium, processing aids and solvent controls are not known; source-specific verification is needed.'
            evidence=[{'title':'Food additive specifications: E415','source':'European Commission','url':eu,'description':'Describes fermentation and solvent recovery; identity and production reference, not a halal ruling.'}]
        else:
            r['classification']='NEEDS_VERIFICATION'
            r['origin']='unknown'
            r['requires_verification']=True
            r['reason']='Legacy reference HALAL decision withdrawn: the available generic source statement does not establish this ingredient\'s actual manufacturing route or halal suitability. Identity is retained for lookup; a material-specific evidence review is required. This is not a finding that the ingredient is haram.'
            evidence=[]
        evidence.append({'title':'Supplier vetting and ingredient risk controls','source':'American Halal Foundation','url':supplier,'description':'General review policy: examine material origin, manufacturing process, carriers and processing aids. Does not establish an individual ruling for this record.'})
        r['evidence']=evidence
        r['is_verified']=False
        r['updated_at']='2026-12-11T17:06:00+00:00'
        changes.append({'ingredient_id':r['ingredient_id'],'before':before,'after':copy.deepcopy(r)})
    assert terms(original)==terms(records)
    assert {r['ingredient_id']:r for r in original if r['ingredient_id'] not in ids}=={r['ingredient_id']:r for r in records if r['ingredient_id'] not in ids}
    assert len(terms(records))==6185
    transitions=Counter(c['before']['classification']+' -> '+c['after']['classification'] for c in changes)
    summary={'records':len(records),'lookup_terms':len(terms(records)),'legacy_pending_records_processed':len(changes),'transitions':dict(transitions),'classification_distribution':dict(Counter(r['classification'] for r in records)),'knowledge_base_version':version(records),'lookup_terms_unchanged':True,'supplier_certification_verified':False,'all_records_independently_reviewed':False,'note':'Policy-based withdrawal of unsupported legacy judgments, not individual verification of all 207 ingredients.'}
    output=Path(args.output);output.mkdir(parents=True,exist_ok=True)
    for name,data in [('knowledge-base-v5.json',records),('changes.json',changes),('summary.json',summary)]:
        (output/name).write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print(json.dumps(summary,indent=2))

if __name__=='__main__': main()
