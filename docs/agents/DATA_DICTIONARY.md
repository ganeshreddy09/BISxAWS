# Data dictionary

Normalized model guidance for an MVP. JSON Schemas are in `schemas/`. Persist source assertions and source timestamps so users can distinguish BIS evidence from internal interpretation.

## Entities

| Entity | Purpose | Key fields |
|---|---|---|
| `Standard` | Discover an Indian Standard | `standard_id`, `designation`, `title`, `status`, `source` |
| `Certification` | Normalize a CM/L, CRS registration or MSC licence | `certification_id`, `scheme`, `identifier`, `holder`, `scope`, `status`, `validity`, `source` |
| `PublicNotice` | Record a BIS notice/document without conflating it with current status | `notice_id`, `notice_type`, `subject_identifier`, `published_at`, `effective_at`, `source` |
| `SourceRef` | Provenance of a claim | `url`, `publisher`, `retrieved_at`, `published_at`, `evidence_type`, `content_hash` |

## Field semantics

- Identifiers are strings: preserve leading zeroes and punctuation (`CM/L-...`, `R-...`, `IS 13108 : 2019`). Do not parse as numbers.
- `scheme` is a controlled value: `product_cm_l`, `crs_r_number`, `management_system`, or `unknown`.
- For `Certification`, `status` is normalized to one of `active`, `suspended`, `cancelled`, `expired`, `surrendered`, `application`, or `unknown`, based on source-reported evidence; it is not a BIS Nexus judgment. Preserve the original label in `status_raw`. For `Standard`, status is source text or null; if normalized, preserve that original text in `status_raw`. `PublicNotice` records events and does not assert current certification status.
- `validity.from` and `.to` are ISO-8601 dates when explicitly available. Null means not supplied, not indefinite.
- `scope` is source text and may contain varieties, product, standard, brand or site details. Do not normalize away source text.
- `PublicNotice.effective_at` may be absent or differ from publication date; do not infer it.
- Every imported claim should include a `SourceRef`; preserve retrieval timestamp and preferably a hash of the downloaded public document.
- `synthetic` must be true for illustrative non-BIS examples. Demo records marked false must have a traceable official source.

## JSON Schema set

- `schemas/standard.schema.json`
- `schemas/certification.schema.json`
- `schemas/public_notice.schema.json`
