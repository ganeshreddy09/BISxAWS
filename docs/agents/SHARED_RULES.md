# BIS Nexus — Shared Agent Rules

## 1. Project Identity

BIS Nexus is an independent AI-powered platform for discovering, understanding, comparing and verifying information related to the Bureau of Indian Standards (BIS) ecosystem.

Tagline: **From Indian Standards to Intelligent Compliance.**

BIS Nexus is not an official BIS product and does not replace BIS certification, regulatory decisions or official verification.

## 2. Project Modules

1. **CertiTrace:** Manufacturer-centric discovery of available CM/L, CRS R-number and management system certification records.
2. **BulkVerify:** CSV-based validation of identifiers against available authorized/public records.
3. **StandardChange:** Comparison of two editions of standards, identifying changes and explaining potential impacts.
4. **Compliance Navigator:** Retrieval-augmented assistant for preliminary compliance guidance with source references.
5. **TrustLedger:** Source-linked timeline of publicly documented certification and enforcement events.

## 3. Technical Architecture

- Frontend: React, Vite and Tailwind CSS.
- Backend: Python FastAPI, compatible with AWS Lambda.
- AI: Amazon Bedrock using supported models and APIs.
- Storage: Amazon S3.
- Database: DynamoDB on-demand with a local development adapter.
- Deployment: AWS SAM, API Gateway and Lambda.
- Development must support local/mock mode without requiring paid AWS services.

Do not change the agreed architecture without documenting the reason and obtaining approval.

## 4. Data Integrity

- Never fabricate BIS records, certification numbers, standards, enforcement notices or source references.
- Clearly distinguish verified public records, manually collected records, synthetic demo data and AI-generated interpretations.
- Every sourced record must preserve its source URL and retrieval/access date where available.
- Missing data means UNKNOWN, not proof of non-compliance or absence of certification.
- Distinguish current status from historical status.
- Do not claim a CM/L number verifies an individual physical product.
- Do not claim an R-number is a unique product serial number.
- Do not invent inspection histories, audit scores or violation histories.

## 5. BIS Access and Legal Boundaries

- Use official public information and authorized documents.
- Do not bypass CAPTCHA, authentication, rate limits or other access controls.
- Do not assume undocumented APIs or bulk feeds exist.
- Do not automate portal access without verified permission and technical terms.
- Respect BIS copyright, document licensing and applicable terms of use.
- Clearly identify limitations in available public data.

## 6. AI and Compliance Safety

- AI explanations are informational and preliminary.
- Always provide supporting document and clause references when available.
- Never present AI-generated conclusions as official BIS decisions.
- Do not guarantee certification, product authenticity or legal compliance.
- Clearly communicate uncertainty and missing information.

## 7. Security and AWS

- Never hardcode AWS credentials, API keys or secrets.
- Never commit `.env` files containing secrets.
- Use environment variables and secure AWS identity configuration.
- Apply least-privilege IAM permissions.
- Use local/mock mode during development.
- Do not create paid AWS resources or deploy infrastructure without explicit user approval.
- Document expected costs and resource requirements before deployment.

## 8. Git and Collaboration

- `main` is the stable integration branch.
- Agent A works only on `agent-a/research`.
- Agent B works only on `agent-b/backend`.
- Agent C works only on `agent-c/frontend`.
- Never directly modify another agent's assigned files or branch.
- Do not push directly to `main`.
- Use commits and pull requests for integration.
- Read existing files before editing.
- Never overwrite another agent's work without reviewing it.

## 9. Development Quality

Every implementation must include:
- Input validation.
- Error handling.
- Loading, empty and failure states where applicable.
- Logging without exposing sensitive information.
- Tests for important functionality.
- Clear setup and execution instructions.
- Documentation for environment variables and dependencies.

Never claim a test passed unless it was actually executed successfully.

Never claim deployment succeeded unless it was verified.

## 10. Agent Handoff Requirements

Every agent must provide:
- Summary of completed work.
- Files created and modified.
- Commands and tests executed.
- Test results.
- API contracts and data structures where relevant.
- Known limitations.
- Unresolved issues.
- Instructions for the next agent.

## 11. Working Procedure

For every task:

1. Inspect the repository and existing documentation.
2. Identify the assigned scope.
3. Present a short implementation plan.
4. Implement only the assigned work.
5. Run relevant tests.
6. Update documentation.
7. Commit changes to the assigned branch.
8. Prepare a clear handoff.

**Priority:** Accuracy, security, traceability and a working MVP are more important than claiming all features are complete.