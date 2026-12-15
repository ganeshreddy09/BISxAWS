# Technical feasibility

Research date: 2026-12-15. This is an integration assessment, not an implementation plan.

## Findings

- **High feasibility:** source catalog and verified outbound links. Official BIS pages clearly document lookup capabilities and source URLs.
- **Moderate feasibility, subject to authorization:** maintaining a curated index of standards metadata and public notices from explicitly public BIS pages/PDFs. Data is fragmented; no documented API or completeness guarantee was found. Any automation should follow the relevant website terms and written BIS permission where required.
- **Low/unknown feasibility:** direct automated CM/L/CRS/MSC verification. The documented flows are CARE and portals, but no supported public API or data export was identified. Login-based workflows and app-specific lookup are not integration contracts.
- **Not appropriate without permission:** reverse engineering app/network calls, scraping behind authentication, defeating CAPTCHA/rate limits, harvesting personal information, mirroring licensed standards PDFs, or treating hidden endpoints as supported APIs.

## MVP boundary recommended for Agent B

1. Model standards, certifications and notices with provenance as in `DATA_DICTIONARY.md`.
2. Provide official source links and a clear “verify on BIS” action for each certification identifier.
3. Display only curated/public records whose provenance has been reviewed; show “last checked” and source publication date separately.
4. Represent unavailable/current status as `unknown` or “verification required,” never infer active status from no notice.
5. Keep raw notices and normalized records separate. A notice is evidence of an event, not a current registry snapshot.
6. Do not build a scraper/API client until BIS supplies authorization, technical documentation, permitted use, rate limits, and data retention terms.

## Risks and open questions

- Does BIS offer a partner API or licensed bulk export for CM/L, CRS, MSC or notices? No public documentation found.
- Can external applications link to a particular CARE verification screen with a prefilled identifier? Not established by reviewed materials.
- What are BIS/BSB EDGE's terms for reuse of standard metadata, notices, images and downloaded standards? Not resolved here; standards files can be licensed and adopted international standards may be paid.
- Is MSC portal's “real-time details” view public, authenticated, or partially gated, and what fields can it expose? Must be checked directly during product discovery.
- Are notice records retained/updated consistently across e-BIS dashboard, CARE and BIS website? No reconciliation policy documented in reviewed sources.

## Source list

See [BIS_SOURCE_INVENTORY.md](BIS_SOURCE_INVENTORY.md) for descriptions and links. Principal evidence: BIS [Know Your Standard](https://www.bis.gov.in/know-your-standard/?lang=en), [CARE](https://www.bis.gov.in/bis-apps/?lang=en&print=pdf), [MSC overview](https://www.bis.gov.in/system-certification-overview/?lang=en), [2025 portal inventory](https://www.bis.gov.in/wp-content/uploads/2025/02/ITSD_TD_20022025.pdf), and [public notice SOP](https://www.bis.gov.in/wp-content/uploads/2021/08/SOP-ProductRecallFailureOfSamples.pdf).
