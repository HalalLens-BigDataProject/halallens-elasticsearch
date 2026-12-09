# Knowledge Base Data Sources

## E-Number Halal Status Reference

- Provider: HalalLens (external reference provider)
- Website: https://halallens.no
- Dataset: https://huggingface.co/datasets/halallens-no/e-number-halal-status
- License: CC BY 4.0
- License URL: https://creativecommons.org/licenses/by/4.0/
- Usage: Initial additive classifications and explanations.
- Changes: Normalization, classification overrides, and identity enrichment.

## UK Food Standards Agency

- Source: Approved additives and E numbers
- URL: https://www.gov.uk/government/publications/approved-additives-and-e-numbers/approved-additives-and-e-numbers
- License: Open Government Licence v3.0, subject to applicable exclusions.
- License URL: https://www.nationalarchives.gov.uk/doc/open-government-licence/version/3/
- Attribution: Contains public sector information licensed under the Open Government Licence v3.0.
- Usage: Additive identity, official names, and alternative names.
- Changes: Extraction, normalization, alias separation, and deduplication.

## IFANCA

- Provider: Islamic Food and Nutrition Council of America
- Website: https://ifanca.org/
- Usage: General halal ingredient guidance and source-dependent classification principles.
- General ingredient records and overrides are project-authored interpretations.
- Individual reference URLs are included in the source records.
- No claim of IFANCA certification or endorsement is made.

## Limitations

The knowledge base supports academic ingredient analysis.
Imported classifications are not independently verified religious rulings.
Official additive names do not establish halal status.
Product predictions do not constitute halal certification.

The external HalalLens reference provider is not affiliated
with this academic project.


## Open Food Facts - V4 Identity Enrichment

- Provider: Open Food Facts contributors.
- Website: https://world.openfoodfacts.org/
- Terms: https://world.openfoodfacts.org/terms-of-use
- Ingredient taxonomy:
  https://static.openfoodfacts.org/data/taxonomies/ingredients.json
- Additive taxonomy:
  https://static.openfoodfacts.org/data/taxonomies/additives.json
- Usage: Ingredient identity, additive identity, aliases,
  and dataset frequency analysis.
- Changes: Normalization, deduplication, identity enrichment,
  and project-authored classification rules.

Open Food Facts identity information does not establish
halal status.

Combined database redistribution requirements must be
reviewed before publishing the complete V4 snapshot.

## V4 Classification Guidance

Additional general reference providers:

- IFANCA: https://ifanca.org/
- American Halal Foundation: https://halalfoundation.org/
- Islamic Services of America: https://www.halalcertification.org/
- UK Food Standards Agency: https://www.food.gov.uk/

Reference classifications are academic interpretations.
Individual evidence links require independent verification.

## AI Assistance

AI assistance was used during implementation, debugging,
knowledge base enrichment, evaluation, and documentation.

The project team is responsible for reviewing the generated
code, classification rules, evidence, and final results.
