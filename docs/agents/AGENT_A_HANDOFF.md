# Agent A handoff for Agent B

Research foundation prepared and final audit completed on 2026-12-15, on branch `agent-a/research` (confirmed at audit). No frontend or backend application code was modified. `docs/agents/SHARED_RULES.md` was read and is empty; **it needs to be populated before Agent B begins** so shared project rules are explicit.

## Final audit findings (2026-12-15)

### URL and evidence audit

The following exact URLs were checked against BIS pages, BIS-hosted documents or the official BIS CARE app listing on 2026-12-15. “Verified” means the official page/document or official portal identity/content was visible in the audit; it does not mean its data is an API or licensed for reuse. Some portals block automated page reading, so those entries are verified as published BIS endpoints from BIS's portal inventory and/or links, but their lookup behavior was not independently tested in this audit.

| Source | Exact URL | Audit result / evidence status |
|---|---|---|
| Manak Online | https://www.manakonline.in/ | Verified landing endpoint; currently redirects to `/MANAK/login`; BIS portal landing page links to Conformity Assessment (Manakonline). Login is visible. |
| BIS apply for licence | https://www.bis.gov.in/apply-for-a-license/?lang=en | Official BIS guidance; says online applications/payments are through Manak Online. |
| Manak e-BIS login | https://www.manakonline.in/MANAK/eBISLogin | URL documented in BIS-hosted guidance; not independently tested in this audit. |
| CRS | https://crsbis.in/ | BIS digital-platform inventory and Manak landing link identify this endpoint as CRS; direct automated page read failed in this audit. |
| MSC overview | https://www.bis.gov.in/system-certification-overview/?lang=en | Official BIS overview; lists systems and certification lifecycle topics. |
| MSC schemes | https://www.bis.gov.in/system-certification-overview/systems-under-certification/?lang=en | Official BIS scheme list. |
| MSC apply online | https://www.bis.gov.in/system-certification-overview/system-certification-apply-online/?lang=en | Official BIS online application steps. |
| MSC portal | https://www.services.bis.gov.in/php/BIS_2.0/mscd_development/Home/External/ | Directly opened; public page shows schemes, notifications, license/application lists and Login. |
| Know Your Standard | https://www.bis.gov.in/know-your-standard/?lang=en | Official BIS page describes standard search and linked documents/data; direct read failed in this audit, but official page content was indexed in the earlier research pass. |
| BIS standards portal | https://standards.bis.gov.in/ | Official BIS portal endpoint, directly opened but rendered no readable lines to the audit tool. |
| BIS e-Sale standards portal | https://standardsbis.bsbedge.com/ | Directly opened; standard number/title search, register/login, download/purchase options and FileOpen plug-in notice visible. |
| BIS services standards module | https://www.services.bis.gov.in/php/BIS_2.0/eBIS/ | Listed in BIS's 2025 portal inventory; exact endpoint, not functionally tested. |
| BIS CARE page | https://www.bis.gov.in/bis-apps/?lang=en&print=pdf | Official BIS CARE page cited in research; direct read failed in this audit. |
| Official BIS CARE app listing | https://play.google.com/store/apps/details?id=com.bis.bisapp | Directly opened; developer is Bureau of Indian Standards; describes inputs and output details for ISI, hallmark and CRS verification. Third-party app-store host, BIS is listed developer. |
| Consumer protection | https://www.bis.gov.in/consumer-overview/consumer-protection/?lang=en | Official BIS complaint routes and data consumers should provide, indexed during research. |
| Enforcement activities | https://www.bis.gov.in/other/enforcement.htm | Official BIS page identified in search; direct read failed in this audit. It describes enforcement and includes selected cases/judgments in indexed page content. |
| Suspension/recall SOP | https://www.bis.gov.in/wp-content/uploads/2021/08/SOP-ProductRecallFailureOfSamples.pdf | Directly opened; dated 2021-08-06. Applies to specified Scheme-I sample-failure/complaint cases and directs relevant entries into e-BIS/ManakOnline and public notification in specified safety cases. |
| Public information circular | https://services.bis.gov.in/tmp/Circular_xafX_2021-08-09.pdf | Directly opened; BIS circular dated 2021-08-09 attaching the SOP. |
| MSC cancellation/suspension | https://www.bis.gov.in/system-certification-overview/system-certification-licence/cancellation-suspension/?lang=en | Official BIS MSC guidance, indexed in research. |
| BIS digital platforms inventory | https://www.bis.gov.in/wp-content/uploads/2025/02/ITSD_TD_20022025.pdf | Directly opened BIS tender; lists portals including Manak Online, services standards, CRS, LIMS and MSC-related services. It identifies endpoints; it does not grant access rights. |
| Standard source (BIS-hosted guide) | https://www.bis.gov.in/wp-content/uploads/2021/09/STEPS-TO-DOWNLOAD-INDIAN-STANDARDS-1.pdf#page=6 | Verified against the page-6 guide screenshot: designation `IS 13108 : 2019` and title `Optics and Photonics - Microscopes - Immersion Liquids for Light Microscopy (Second Revision)`. The PDF's visible screenshot is evidence of displayed metadata, not evidence of current standard status. |
| Standard cross-check (official BIS document) | https://www.services.bis.gov.in/php/BIS_2.0/bisconnect/pow_new/Pow/download_pow_pdf_dept_commtt/74/423/#page=9 | BIS-hosted standards list independently shows IS 13108:2019 and matching title. It is a catalog/list reference; current status not inferred. |

### Verified facts, assumptions and unknowns

- **Verified facts:** the listed BIS endpoints/document content above; BIS CARE's documented user-input verification and returned fields as stated in the current Google Play listing; the standard designation/title shown in a BIS-hosted guide and a separate BIS-hosted listing; login/account steps and download terms/captcha shown in the BIS standards download guide; public notice obligations scoped by the cited SOP.
- **Assumptions / implementation recommendations:** link-out plus curated, provenance-bearing records is the conservative MVP approach; identifiers should be stored as strings; status should be treated as source-reported and time-bound. These are design recommendations, not BIS rules.
- **Unknowns:** no API documentation, public bulk feed terms, rate limits, external automation permission, CARE deep-link behavior, standard reuse/caching permissions, field-level visibility rules for all MSC records, and a unified authoritative current-status endpoint were established from reviewed material.
- **Access restrictions evidenced:** e-Sale guide shows account registration/email verification/login, then a terms-and-conditions plus CAPTCHA step before PDF download. Manak Online currently presents a login route. MSC portal offers public navigation and a Login link. CARE is an app-based verification route. These facts do not establish a prohibition on every form of automation; nor do they authorize it.
- **API/integration claim scope:** “No public API documentation or automated permission was found” is a bounded research result, not proof that no private/partner API exists. The 2025 BIS tender inventories portals but does not document an API or grant integration rights. No scraping, endpoint probing, authenticated access or control bypass was performed.

### Schema consistency check

The three JSON Schemas were compared with `DATA_DICTIONARY.md`: `Standard` covers its ID, designation/title/status/status_raw and source; `Certification` covers scheme, identifier, holder, scope, normalized/raw status and optional validity dates; `PublicNotice` covers type, subject, publication/effective dates and source. All include `synthetic` and a nested source reference with URL, publisher, retrieval time, optional publication date/content hash and evidence type. The schemas are consistent with the dictionary's primary entities and semantics. The dictionary's `SourceRef` is represented inline in each schema rather than as a separately reusable top-level schema. `Standard.status` has no controlled vocabulary and remains source text/null. JSON syntax was parsed during this audit; semantic validation against a formal JSON Schema validator was not run.

### Gaps and unsupported claims corrected/qualified

- The demo title was adjusted to match the official guide's exact punctuation/capitalization. `standard_id` remains a normalized key, while `designation` preserves the BIS display form.
- The demo source supports the displayed designation/title only. It does not establish publication date, current/active status, downloadable file availability for this record, or any licence relationship.
- Earlier wording about public access to “real-time” MSC details is grounded in the BIS portal's public list links and BIS's description but should not be interpreted as unrestricted or complete data. Treat field visibility and record coverage as unknown until reviewed in the live UI.
- Earlier mention of UMANG features is not needed to support the MVP and should not be treated as independently audited in this pass.
- Legacy enforcement page content is selected public case material, not evidence of a complete or current enforcement register.
- Portal URL availability is distinct from direct page readability: the audit tool could not read some endpoints. Those are labeled above rather than being treated as functionally tested.

## Verified conclusions

1. **Manak Online / CM/L:** BIS directs product-certification applications and payments to Manak Online. BIS's public Know Your Standard feature can show licensees associated with a standard. CARE supports CM/L verification. Do not treat applicant workflow as public data or assume a lookup API.
2. **CRS / R-number:** BIS's official digital-platform listing identifies `crsbis.in`; CARE supports R-number verification and registered-manufacturer discovery. Public app material describes holder/address, validity, scope, brands and status fields. No supported API was found.
3. **Management Systems Certification:** BIS lists scheme types, lifecycle information and an MSC portal; BIS describes real-time application/licence details in the revamped portal. Exact public fields and machine access are undocumented.
4. **Standards:** BIS's Know Your Standard searches by IS number or keyword and describes standard PDFs, amendments, gazette notifications, testing schemes, licensees, laboratories, classification and committees. BIS states indigenous standards can be downloaded free; registration/login is documented, and some adopted international standards are paid.
5. **BIS CARE:** consumer app for CM/L, HUID and CRS checks, standard/license/lab discovery and complaints. Its app listing gives the detail types returned by verification. No public API documentation was found.
6. **Enforcement and notices:** BIS publishes enforcement cases/judgments and public documents. An official SOP calls for specified suspension/cancellation/expiry and recall information to be publicly surfaced via e-BIS/CARE. This is not evidence of a complete, machine-readable, historical registry.
7. **Automation:** no official public API specifications, bulk-feed license, or automated-integration permission located. Design the MVP around provenance-rich curated data and verified user click-through. Seek BIS written approval and technical terms before automated collection.

## Files created

- [BIS_SOURCE_INVENTORY.md](BIS_SOURCE_INVENTORY.md): official endpoints, evidenced content, access restrictions and integration position.
- [DATA_AVAILABILITY.md](DATA_AVAILABILITY.md): entity-by-entity availability and caveats.
- [DATA_DICTIONARY.md](DATA_DICTIONARY.md): normalized entities and field semantics.
- [TECHNICAL_FEASIBILITY.md](TECHNICAL_FEASIBILITY.md): feasible MVP boundary, risks and unresolved questions.
- `docs/agents/schemas/`: JSON Schemas for standards, certification records and public notices.
- `datasets/bis_demo.json`: one sourced standard metadata record and empty certification/notice arrays; no fabricated licence/registration data.

## Schema and demo guidance

Identifiers must remain strings. Preserve raw status and scope text alongside normalized values. Source URL and retrieval time should accompany every imported assertion. Distinguish notice publication from effective date. Empty search results must not be interpreted as active status. The demo contains `IS 13108 : 2019`, whose title is transcribed from the BIS portal screenshot reproduced in BIS's official standards download guide; its `source` field links to that BIS-hosted guide.

## Unresolved questions for product discovery

- Does BIS provide a partner API or licensed bulk data feed, and under what terms?
- Can CARE verification be deep-linked with an identifier?
- What reuse/caching terms apply to BIS/BSB EDGE standard metadata, PDFs, logos and notices?
- Which MSC fields are publicly visible without login?
- Which public source is authoritative for current status when notice channels disagree or lag?

## Source references

The inventory has direct official links and citations. Key primary references include [BIS Apply for License](https://www.bis.gov.in/apply-for-a-license/?lang=en), [Know Your Standard](https://www.bis.gov.in/know-your-standard/?lang=en), [BIS CARE](https://www.bis.gov.in/bis-apps/?lang=en&print=pdf), [MSC overview](https://www.bis.gov.in/system-certification-overview/?lang=en), [BIS 2025 digital platforms tender](https://www.bis.gov.in/wp-content/uploads/2025/02/ITSD_TD_20022025.pdf), [recall and public information SOP](https://www.bis.gov.in/wp-content/uploads/2021/08/SOP-ProductRecallFailureOfSamples.pdf), and [BIS enforcement page](https://www.bis.gov.in/other/enforcement.htm).
