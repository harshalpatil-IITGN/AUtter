# AUttar status

- **Built** - An admin portal (`admin/`) and live evaluation dashboard, committed locally on branch
  rishabh/admin-dashboard. Not pushed or deployed. Admin accounts come from a CLI and use server-side
  sessions with HttpOnly SameSite=Strict cookies, a CSRF header, rate limits and an audit log. Telemetry
  records outcome codes, timings, counts and security labels for each /v1/chat request, never question
  text. A test confirms the SSE output is unchanged. The benchmark development set is the unchanged
  50-case team sheet plus `eval/datasets/development_supplement.jsonl`: path labels for all 50 rows, the
  30 crawl checklist cases with source page and chunk, Hindi and Hinglish versions of English cases, six
  typo variants and 24 synthetic red-team attacks (124 cases; 95 English, 13 Hindi, 16 Hinglish; all nine
  categories). The labels were derived from the sheet's wording and need review by the evaluation owner.
  Metrics use formula version 2 (acceptable paths, attack types). No benchmark has been run against the
  real pipeline, and correctness, citations, hallucination and language gap still need two admin raters,
  so no reportable score exists yet. Nginx serves the portal at `/admin/` (config written, not installed;
  `nginx -t` not run here). In development, `npm.cmd --prefix frontend run dev` serves the chat app at
  http://127.0.0.1:5174/ and the portal at http://127.0.0.1:5174/admin/ from one server
  (`admin/dev-mount.ts`), checked in a browser with live reload. Verification: 340 backend tests after
  the rebase onto staging (92 added for the portal), 27 widget tests, 35 admin tests, the admin, widget
  and frontend TypeScript checks, admin and frontend production builds, and a browser check of the
  admin build against a synthetic local snapshot. Remaining: Harshal moving the proposed schema into
  contracts/, review of the labels, and real ratings. See [admin/README.md](../admin/README.md).

- **Built** - Workbook breaktest regressions add contextual input-number masking,
  credential and private account lookup guards, suspicious URL rejection,
  rate speculation refusal and official support navigation, safety and
  rephrasing messages, shorthand expansion, and ordered independent answer
  verification for up to six subrequests with explicit outstanding-question
  guidance. Public FD certificate procedures remain eligible. Both chat
  surfaces have the supplied full AU bank mark in the logo, inline send/mic
  controls, the banking/AI disclaimer and source-link loading feedback.
  Verification: 248 backend tests (26 workbook-related regressions), 27 widget
  tests, TypeScript check and both production builds passed. Desktop and mobile
  layouts were checked with synthetic SSE. Live provider quality and real audio
  remain unverified for this release. The existing 2,000-character input limit
  remains in effect. The additional locale contract extension and reviewed
  numeric financial output are pending. See the
  [breaktesting review and local test steps](Test_docs/BREAKTEST_IMPLEMENTATION.md).

- **Built** - Dedicated procedure page retrieval uses title/URL action and
  service matches in the pinned corpus, then supplies the page's passages in
  document order for verified drafting. Unverified procedures can link to the
  matched guide. Generic card procedures exclude unrequested product-variant
  conditions. Wider banking crawl scope now admits 25 selected how-to articles
  in the existing sitemap inventory, including credit-card cancellation.
  Verification: 222 backend tests passed, including synthetic cancellation,
  blocking, named-card, translated questions, missing-guide handoff and scope
  cases. The current 23,894-passage published snapshot has zero blog chunks.
  Approved article crawling, publication and live answer verification remain
  pending. README includes the targeted refresh commands.

- **Built** - Standalone greetings receive claim-free conversational GUIDE
  messages without provider calls. Failed public banking queries can produce a
  cited HAND_OFF to matching AU support pages in the pinned snapshot, retaining
  guard refusals for blocked input and unrelated routed requests. Synthetic
  English, Hindi and Hinglish tests cover greeting and tax payment support.
- **Built** - Both chat interfaces use tap-to-talk with a recording timer and
  automatic cutoff at the configured API limit (up to 30 seconds). The progress
  status appears near the question input, and the full-page header is compact
  with Explore AU on the right. Voice lifecycle tests exercise manual and
  automatic stop. Verification: 211 backend tests, 26 widget tests, TypeScript
  check and both production builds passed. Direct local snapshot lookup resolved
  the tax payment, video banking, account management and loans support pages.
  Real microphone and live deployment of these changes remain to be verified.

- **Built** - Shared chat rendering groups citations by page/PDF URL, with
  numbered claim references for multiple sources and one link per distinct
  source after the answer. Two citation grouping regressions passed, alongside
  all 24 widget and 199 backend tests. Both production builds and widget type
  checks passed. The citation change is built locally and awaits live update.
- **Built** - Harshal confirmed the AWS HTTPS demo and certificate renewal
  dry-run. Two live batches of three public requests completed (6/6). Median
  verified-answer latency was 9.108 seconds, above the 3-second target. The
  multilingual product-definition sample revealed a Hindi relevance failure
  and incomplete English/Hinglish answers. See
  [measured results](../eval/RESULTS_2026-12-18.md) for the sample and limitations.
- **Built** - Brief-based audits, deliverable inventory and live release
  comparison/backup/update instructions are available in project_audit and
  LIVE_UPDATES.md. Independent human evaluation, sustained load, automatic
  refresh, horizontal scaling and production monitoring remain pending.

- **Built** - Full-page OpenAI chat resolves follow-up references from the
  most recent four owned conversation turns within 30 minutes. Previous turns
  are reference context only. New claims need fresh retrieval and verification.
  Public Aadhaar document names can pass the document-checklist output guard
  with sensitive values and solicitation still blocked. The drafting prompt
  requests distinct explanatory claims. Status feedback now remains above the
  scrolling messages and refusal text refers to AU pages. Live KYC checklist
  and follow-up smoke questions returned cited answers.
- **Built** - AWS demo packaging exports the published public E5 snapshot and
  matching publication metadata into a fresh SQLite database, without local
  conversations. Nginx/systemd configurations, HTTPS deployment instructions,
  budget estimates and a small concurrency smoke script are prepared.
  The production AWS instance is not deployed or load-tested yet.
- **Built** - A 50-prompt manual development/demo evaluation sheet and scoring
  method cover the challenge scenarios. All score fields remain empty.
  Independent held-out evaluation remains pending.

- **Built** - Organic-question recovery masks incidental digits before public
  guidance, retains credential-topic blocking, reviews companion claims
  independently before a final combined review, and permits the Two-Wheeler
  product name through the numeric gate. A failed answer can reformulate searches
  once against the same published corpus. Compound requests must identify
  unsupported steps. A final subtask fallback labels the result as partial and
  does not imply that the full requested sequence is supported. Recovery
  increases provider calls and latency. Live English loan overview checks
  returned cited products and suggestions; Hinglish loan results remained
  narrower. Account conversion timing is not established by these checks.

- **Built** - Full-page chat saves completed turns to SQLite in anonymous
  browser-owned sessions. The sidebar lists, restores and deletes conversations.
  Sensitive flagged questions are omitted. The cookie is HttpOnly and history
  expires after 90 days, with expired rows removed on subsequent history access.
  History uses the same-origin verified API and does not follow a user across
  browsers. The popup continues to use ephemeral chat. Explore AU is in the
  header. Both surfaces use the round AU mark from the supplied bank logo.
- **Built** - Grounded OpenAI chat keeps its citation and numeric checks, allows
  supported fee guidance without quoting amounts, and prompts for precise
  guardian and charges searches. Draft repair can recover a short cited claim.
  Related questions remain optional and require evidence review, with one
  candidate checked separately if a batch fails. This can add OpenAI calls.
  Live English savings and Aarambh fee prompts and Hinglish guardian and opening
  prompts returned cited answers with suggestions. A Hindi debit-card definition
  returned a citation in one run and failed verification in later runs.

- **Planned** - OPENAI_EMBEDDING_MODEL is documented as a future setting. The
  existing Pinecone retrieval and ingestion use multilingual-e5-large; OpenAI
  embedding generation, an isolated index and migration are not implemented.

- **Built** - Optional OpenAI chat over the published E5 Pinecone corpus. It
  routes public questions, drafts English/Hindi/Hinglish claims, checks exact
  evidence and AU source IDs, and runs a relevance and entailment review before
  reveal. Both interfaces infer language from text or Sarvam transcripts. Numeric
  answers remain gated, and semantic review needs benchmark validation. The
  OpenAI request and answer flow are covered by fixtures. The live Pinecone
  application query ranked the Kids Savings Account application passage first.
  The backend passed 186 tests, the widget passed 22 tests, and both interfaces
  built and passed type checks. Live OpenAI answer quality and organizer project
  access require a run with a valid OpenAI key.

- **Built** - Heuristic Hindi/Hinglish detection on masked input selects localized
  refusal text and final widget status even with English selected. Ambiguous
  text retains the selected locale. This does not implement translated cited
  answers; the non-English answer path still refuses. Restrictive question forms,
  exact phrase matching and sentence formatting remain known coverage gaps.
  Exact citation support does not yet establish full question relevance.
  Verification: 177 backend tests and 22 widget tests passed; both interfaces
  passed type checks and production builds. Language detection is heuristic.


- **Built** - Manual development checklist in
  Docs/Test_docs/AUTTAR_CRAWLED_DATA_QUESTIONS.txt contains 30 source-referenced
  questions/cases with current limitations and result fields. No sealed benchmark
  material was used. The checklist itself is not a claim of passing live tests.


- **Built** - Opt-in Pinecone chat retrieves candidate IDs from the banking
  namespace and verifies exact excerpts against the published local snapshot
  before SSE reveal. Shared /v1/chat serves widget and frontend. Live English
  debit-card question returned a cited AU debit-card page. Kids savings question
  refused when no eligible excerpt survived verification. Numeric claims,
  Hindi/Hinglish answers and conversational context remain pending. Retrieval
  threshold is provisional, not benchmark-calibrated. Runtime needs the local
  published passage snapshot and SQLite publication metadata, but no AWS call.
  Verification: scripts/check.ps1 passed 168 tests, including schema-validated
  SSE citations, unknown/weak hits, sensitive-input refusal and sanitized failure.


- **Built** - Pinecone publishing accepts console host URLs and reports batch
  progress and an estimated remaining upsert time. On 17 December, a completed
  publication recorded 23,894 chunks; the live banking namespace returned the
  same count and a public savings query returned five AU URLs. The publication
  also recorded an S3 snapshot after its hash verification. Search relevance,
  multilingual answer generation and widget integration require further work.

- **Built** ? Shared popup and full-page AUtter interfaces, supplied AU SVG favicon
  and combined logo/tagline. Full-page sidebar has no stored chat history.
  Fixed voice release discarding audio; added silence, permissions, timeout and
  provider-failure messages. Browser microphone and live speech remain unverified.
  Both frontends build/typecheck; 22 widget tests include voice lifecycle checks.
  API port is read from local configuration (AUTTAR_WIDGET_API_PORT=8010).
  scripts/check.ps1: 158 passed. Desktop layout inspected in headless Chrome;
  real microphone capture and live provider transcription still need user testing.

- **Built** ? Optional Sarvam Saaras v4 adapter, bounded memory-only WAV input,
  masked transcript API and push-to-talk widget. AUTTAR_VOICE_MAX_SECONDS controls
  1-30 seconds (default 30). Mock uses labelled synthetic text. Live provider and
  real browser microphone checks remain pending; multilingual answers remain planned.
  Verification: scripts/check.ps1 passed 158 tests after staging integration;
  widget typecheck, 18 tests and production build passed. No paid live speech
  call or real microphone session was run by the agent.

## Core · Harshal

- **Built** — repository ignore checks, in-place Taxbot quarantine and a blank configuration template.
- **Built** — v1 JSON Schemas and OpenAPI, loopback SSE/admin mock, and contract suite. On native Windows, `make check` and the standalone contract suite passed all 34 cases. Both mock launchers passed real loopback HTTP checks. Gate 1 is ready for review.
- **Built** — Gate 2 Core ranks synthetic chunks with BM25 and dense cosine similarity, rejects incompatible embedding fingerprints, and selects a candidate path from the retrieved evidence. The fixture smoke prints ranked IDs and the snapshot ID for English, Hindi and Hinglish cases. Run `python -B -m backend.app.domain.fixture_retrieval`.
- **Built** — Windows checks run without the optional pytest cache. The PowerShell mock accepts `-Port`, and Make accepts `MOCK_PORT`. The full suite passed 42 tests and a mock on port 8002 returned health while the original mock served port 8001.
- **Built** — Gate 3 local citation smoke. The loopback chat endpoint searches a versioned snapshot of one reviewed AU URL and verifies each excerpt against its cited chunk before reveal. The Aarambh savings snapshot has 80 chunks. A debit-card query returned a source ID and URL, and the unsupported-topic query returned CANNOT_FIND. Manual source review is pending. The cited chunk has no section anchor.
- **Stubbed** — Gate 3 uses BM25 with local word-hash vectors and exact excerpts for English prompts in the form What does AU say about TOPIC? The word-hash smoke remains available. Production language routing is pending.
- **Built** — Gate 4 Core masks sensitive digits and email before retrieval, refuses sensitive questions and sanitizes malformed requests and processing failures. The deterministic number lock validates INR amounts, percentages, dates and ranges against authoritative literals in the cited chunk for the exact product and attribute. Synthetic fixtures exercise both rejection and normalization. The local endpoint still refuses numeric excerpts pending the reviewed fact feed.
- **Planned** — Wire reviewed numeric facts into the answer path. Production provider, audit/cache, admin auth, and deployment validation remain pending.
- **Built** — The opt-in Ollama path builds a pinned BGE-M3 snapshot and combines semantic and keyword retrieval. Local Llama selects from verified excerpts, with a smaller model as fallback. On the stored Aarambh source, the API returned a cited answer and refused an unsupported topic and a synthetic PIN. Numeric answers remain pending. Bounded English question forms now include Which/What comes with this account, Tell me about, and Give me information about.

- **Built** — Ordinary English question forms use the existing verified excerpt path. Synthetic tests check source joins and refusal before retrieval for unsupported intent. The input guard and numeric-claim restriction remain active.

- **Built** — The local snapshot builder accepts up to ten selected canonical URLs using repeated --url arguments, retains compatibility with one-page snapshots, and verifies every chunk's source prefix. Answers can show one verified excerpt per matching page, for up to three pages. Broader matches return CLARIFY with cited page titles.
- **Built** — PowerShell builds and validates a Pinecone E5 passage snapshot from the reviewed local corpus. The CLI can submit passages for hosted embedding, search with the same model, and archive the passage snapshot to S3 with a restore hash check. Authenticated cloud verification is pending.
- **Planned** — Wire multilingual retrieval and verified Hindi and Hinglish answers into the widget.

## Data · Siddhi

- **Built** — Phase 2A sitemap inventory, scoped crawl, local snapshot ingestion and SQLite reporting. Synthetic tests cover host redirects, robots, retry and site-block behavior, conditional recrawls, canonical chunk replacement and tombstones, HTML accordions, PDF tables, and deduplication.
- **Stubbed** — Product and language labels use URL path and text heuristics. Pages with unusually short HTML text are reported for review.
- **Built** — The first live run completed with 150 URL outcomes and 3,328 chunks in SQLite. The Core citation smoke reads that database without fetching more pages.
- **Built** — The full banking crawl can run in distinct discovery, SQLite ingestion, and publishing stages or as a single pipeline. Fixture checks cover safe link traversal on conditional refresh and Pinecone updates and deletions by stable chunk ID. The existing inventory yields 878 eligible sitemap candidates with the wider scope. Live full-scope cloud verification is pending.
- **Planned** — Browser rendering and a wider live citation review.

## Eval and facts · Nisha

- **Planned** — dev benchmark and conflict review. Nisha holds the sealed test half.
- Provisional targets are citation accuracy ≥95%, unsupported claims ≤2%, and p50 verified-answer latency <3 s using a cloud model. Local mode has no latency target.

## Interface · Rishabh

- **Built** — Rishabh's widget from staging buffers the answer until stream verification completes. Local API mode uses the same stream and hides fixture controls.
- **Built** — Chat retains completed question/answer pairs in memory, with questions aligned right and answers with citations aligned left. Sensitive digits and email are hidden in displayed questions. The widget uses a purple/orange palette inspired by AU branding. A synthetic Chrome check verified layout and mobile fit.
- **Planned** — Admin console, voice, and public deployment.
- **Built** - SUGGESTION_QUESTIONS_COUNT caps reviewed OpenAI followups at 0-10 (default 3). The model may return fewer. README documents both local providers, data prerequisites, architecture and testing.
