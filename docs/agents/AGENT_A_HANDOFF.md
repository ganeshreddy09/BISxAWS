# Agent A handoff for Agent B

Research foundation prepared on 2026-12-15, on branch `agent-a/research`. No frontend or backend application code was modified. `docs/agents/SHARED_RULES.md` was read and is empty.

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
