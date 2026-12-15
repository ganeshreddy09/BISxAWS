# Data availability

Research date: 2026-12-15. “Available” means described by an official page, document or official app listing; it does not mean a downloadable open dataset or API exists.

| Entity | What is evidenced as available | Where/how | Known constraints / confidence |
|---|---|---|---|
| Product licence (CM/L) | Licence identity/status and manufacturer, validity, scope/varieties and brands are described as consumer-verifiable. A standard page can expose associated licensees. | BIS CARE; Know Your Standard; Manak Online | No API or bulk export documented. Per-number lookup/UI. Confirm actual response fields against app before product design. |
| CRS registration (R-number) | Verify R-number and registered-manufacturer discovery are features. App listing states registration validity, scope, brand, holder/address and status details. | CRS portal; BIS CARE | No API or bulk feed documented. The app lookup is the best evidenced consumer verification path. |
| MSC licence | Scheme catalogues and process are public; BIS states revamped MSC portal provides real-time application/licence details. | BIS MSC pages and MSC portal | Public data fields and export semantics not specified; applications are login-based. Avoid assuming the “real-time” statement means public unrestricted data. |
| Indian Standard | Number/title search and related metadata; linked amendments, gazette notices, testing schemes, licensees, laboratories, classifications and committees. | Know Your Standard / standards portals | Indigenous standard downloads free per BIS, but account registration/login is documented; adopted international standards may require payment. Content reuse rights/API unclear. |
| CARE verification | Consumers enter CM/L, HUID or CRS R-number to verify; complaints can be lodged. | BIS CARE mobile app; features also referenced in BIS materials for UMANG | No public API documented. App response fields are documented at a high level only. |
| Suspension / cancellation / expiry | Certain sample-failure or complaint-established events are to be shown on e-BIS dashboard and CARE; safety-related recall information may be public. Enforcement page lists selected cases and court outcomes. | e-BIS/Manak Online dashboard, CARE, BIS notices and PDFs | Not a comprehensive historical registry; no public feed/API documented. Notice publications can be distributed across web pages/PDFs. Event and current-state semantics need careful reconciliation. |
| Enforcement cases | Public descriptions, selected accused parties/products, seizure/search narratives and court judgments/fines appear on BIS page. | BIS Enforcement Activities | Page appears legacy and is not evidence of complete/current enforcement dataset. Treat case entries as notices, not licence statuses. |

## Data ingestion recommendation

1. Store reference metadata and official URLs; use click-through for user verification.
2. If BIS authorizes ingestion, capture snapshots with `source_url`, `retrieved_at`, source publication/effective dates, and a raw document hash. Keep source assertions separate from derived status.
3. Treat absence from a notice page as “not found in this source,” never “active/compliant.” A valid status requires an authoritative current lookup.
4. Preserve lifecycle distinctions (application, grant, active, suspended, cancelled, expired, surrendered, unknown). A notice publication date is not necessarily the effective date.

## Demo data

`datasets/bis_demo.json` contains one public Indian Standard fact transcribed from BIS's Know Your Standard portal write-up and empty arrays for certification/notice entities. No organization, licence, registration, or enforcement record is invented. For product demos, use synthetic records only when clearly marked `synthetic: true`; never present them as BIS records.
