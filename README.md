# AUttar

AUttar is a conversational search prototype for AU Small Finance Bank's public website. It searches approved AU content and returns verified answers with source links in English, Hindi and Hinglish. Voice input is optional. Questions requiring account access, transactions or unsupported claims are refused.

## What AUttar can do

- Explain public products, eligibility, documents, service processes and published banking information when the retrieved AU evidence supports them.
- Answer natural-language English, Hindi and Hinglish questions, accept optional tap-to-talk input, and suggest related questions with evidence.
- Guide customers to relevant official AU pages or support channels and respond to contextual follow-ups in the full-page conversation.
- Respond to standalone greetings and, if a public banking question cannot be verified, offer a relevant support page present in the approved snapshot.
- Show citations once per distinct AU page or PDF for each answer. Numbered references identify the sources of individual statements when several documents are cited.
- Save masked completed conversations for the same browser, with a 90-day retention window and a delete option.

## What AUttar cannot do

- Access a customer's bank account or answer personal requests such as "How much balance is there in my savings account?"
- Automatically carry out transfers, open or close accounts, change nominees, block cards, submit applications or perform other banking transactions. It can provide documented instructions and page links for the customer to act through official channels.
- Sign in on a customer's behalf, collect banking credentials or provide personalized financial advice, guaranteed approvals or invented rates and charges.
- Guarantee coverage, perfect accuracy or real-time freshness across the entire AU site. It relies on its approved published snapshot and may return partial answers or a refusal when the evidence is insufficient.

## User flow

```mermaid
flowchart TD
    A[Type a question or tap to talk] --> B[Mask sensitive input]
    B --> C[Detect language and retrieve AU passages]
    C --> D[Draft and verify claims and citations]
    D -->|Supported| E[Display answer, sources and reviewed suggestions]
    D -->|Insufficient evidence| F[Explain that an answer could not be verified]
    E --> G[Full-page chat saves the completed conversation]
    F --> G
```

## Architecture

```mermaid
flowchart LR
    WEB[AU website sitemap] --> CRAWL[Python crawler and chunker]
    CRAWL --> DB[(SQLite crawl and chat data)]
    CRAWL --> SNAP[Versioned local snapshot]
    SNAP --> S3[(Private S3 snapshot archive)]
    SNAP --> PC[(Pinecone E5 index)]
    UI[TypeScript full-page app or widget] --> API[FastAPI / SSE]
    UI -->|Voice audio| API
    API --> STT[Sarvam speech-to-text]
    STT --> API
    API --> GUARD[Masking and verification]
    GUARD --> PC
    GUARD --> SNAP
    GUARD --> OPENAI[OpenAI answer and review]
    GUARD --> OLLAMA[Ollama local excerpt selection]
    GUARD --> DB
```

The full-page frontend and popup widget use the same chat panel. FastAPI sends status events first and reveals the result after verification. The OpenAI route searches Pinecone and resolves citations against a matching local published snapshot. The Ollama route uses a separate local snapshot and checked excerpts. SQLite stores crawl metadata and browser-owned chat sessions. Browser history expires after 90 days and is cleaned on subsequent history access.

## Technology

| Technology | Purpose |
| --- | --- |
| Python, FastAPI, Uvicorn, Pydantic | API, validation, ingestion and verified streaming |
| TypeScript, Vite, Web Components and Shadow DOM | Full-page chat, isolated embeddable widget and development servers |
| OpenAI Chat API | Optional multilingual routing, grounded answer drafting and review |
| Ollama, llama3.1:8b and bge-m3 | Local excerpt selection and local multilingual embeddings |
| Pinecone managed multilingual-e5-large | Search over the published banking corpus |
| SQLite | Local crawl records, publication metadata and chat sessions |
| Amazon S3 and AWS CLI | Optional snapshot archive and verification |
| Sarvam Saaras | Optional speech transcription |
| Beautiful Soup, PyMuPDF and PyYAML | Website extraction, PDF processing and crawl configuration |
| pytest, Vitest, JSON Schema and OpenAPI | Tests, frontend checks and API contracts |

The OpenAI embedding setting is reserved for a future integration. Existing Pinecone data uses multilingual-e5-large. The Ollama demo is extractive and covers the pages in its locally built snapshot. Numeric answers and multilingual results remain subject to verification and may be refused.

## Windows local setup

For the AWS demo, use the [deployment runbook](Docs/AWS_DEPLOYMENT.md) to
build a release archive, deploy on the team EC2 instance with HTTPS, and run
the concurrency smoke check. For subsequent releases, follow [future live updates](Docs/LIVE_UPDATES.md) to compare the candidate against deployed files, back up and update safely. The [manual evaluation sheet](Docs/Test_docs/AUTTAR_MANUAL_EVAL_50.csv)
contains fifty customer questions and their intended behavior.

Install Python 3.11 or newer, Node.js 22.12 or newer and Git. In PowerShell, from the repository root:

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements/dev.lock
npm.cmd --prefix widget ci
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
notepad .env
```

Keep your existing .env if already configured. Fill secrets locally and never commit them. Process environment variables override file values. A fresh clone also needs its own approved crawl and local snapshots under data/, which Git does not contain.

### OpenAI and Pinecone

In .env set OPENAI_API_KEY, OPENAI_CHAT_MODEL, PINECONE_API_KEY and PINECONE_INDEX_HOST to your own values. Set AUTTAR_BASE_URL and AUTTAR_ALLOWED_HOSTS for the approved AU domains. The server requires data/auttar.db and the local published Pinecone E5 snapshot with a matching publication record. Copying only the snapshot JSON does not recreate that database record. Publish the approved banking corpus from the machine holding the crawl database using scripts/crawl.ps1 publish. AWS credentials and AUTTAR_S3_BUCKET are needed for S3 publishing, not for answering from an already published local snapshot.

#### Add dedicated public procedure guides

The wider banking scope includes selected service articles under `/blogs/` in
`config/crawl_scope.yaml`. AUttar searches the pinned page titles and URL paths
for the requested action and service before drafting from the matching article's
passages. For example, a general credit-card cancellation question should cite
the dedicated cancellation guide when it is published. Named card rules remain
specific to their own product. The existing December 17 snapshot contained no
blog chunks, so updating backend code alone cannot provide those passages.

Once the added blog scope is approved, run these commands from the repo root
on the existing ingestion machine. They reuse the sitemap inventory and crawl
database. Stop the local backend before publishing so it can be restarted with
the matching new snapshot.

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\crawl.ps1 plan -AllBanking -Scope /blogs
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\crawl.ps1 run -AllBanking -Scope /blogs
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\crawl.ps1 report
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\crawl.ps1 publish
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\dev.ps1 -OpenAI -Port 8010
```

Inspect the crawl report before publishing. For a first targeted run, use
`-Scope /blogs/how-to-cancel-a-credit-card` in place of `/blogs` for the plan
and run commands. Existing banking records are retained by the publication
process, and changes use stable chunk IDs. Test a generic cancellation question,
a CheQ-specific question and a card-blocking question separately. Inspect the
source links and the applicable scope of the answers. For EC2, activate the new
snapshot and its publication metadata together as described in
[future live updates](Docs/LIVE_UPDATES.md).

```dotenv
AUTTAR_MODE=local
OPENAI_CHAT_MODEL=gpt-5.4-mini
SUGGESTION_QUESTIONS=True
SUGGESTION_QUESTIONS_COUNT=3
RAG_TOP_K=15
MAX_OUTPUT_TOKENS=2048
RAG_TOP_P=1.0
TEMPERATURE=0.2
AUTTAR_BASE_URL=https://www.au.bank.in
AUTTAR_ALLOWED_HOSTS=www.au.bank.in,www.aubank.in
AUTTAR_WIDGET_API_PORT=8010
```

The suggestion count accepts 0–10 and caps reviewed suggestions. The model may return fewer. SUGGESTION_QUESTIONS=False disables them.

Start the backend:

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\dev.ps1 -OpenAI -Port 8010
```

### Ollama

Install and start Ollama. Pull the local models:

```powershell
ollama pull llama3.1:8b
ollama pull llama3.2:latest
ollama pull bge-m3:latest
```

Set the following in .env:

```dotenv
AUTTAR_MODE=local
AUTTAR_OLLAMA_URL=http://127.0.0.1:11434
AUTTAR_LLM_MODEL=llama3.1:8b
AUTTAR_LLM_FALLBACK_MODEL=llama3.2:latest
AUTTAR_EMBEDDING_MODEL=bge-m3:latest
AUTTAR_WIDGET_API_PORT=8010
```

First ingest an approved AU page into data/auttar.db. Then build the snapshot using a canonical URL present in that database:

```powershell
$env:AUTTAR_LOAD_LOCAL_ENV = '1'
.\.venv\Scripts\python.exe -B -m backend.app.domain.live_snapshot --ollama --url 'https://www.au.bank.in/personal-banking/savings-account/aarambh-savings-account'
Remove-Item Env:AUTTAR_LOAD_LOCAL_ENV
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\dev.ps1 -Ollama -Port 8010
```

### Open the interface

In a second PowerShell terminal at the repository root:

```powershell
npm.cmd --prefix frontend run dev
```

Open http://127.0.0.1:5174. The same server serves the admin portal at http://127.0.0.1:5174/admin/ (see admin/README.md). For the popup demo use:

```powershell
npm.cmd --prefix widget run dev -- --mode local-api
```

Open http://127.0.0.1:5173. The API health endpoint is http://127.0.0.1:8010/v1/health. Stop a running server with Ctrl+C before restarting it on the same port.

Optional voice input needs SARVAM_API_KEY, AUTTAR_SPEECH_PROVIDER and AUTTAR_SARVAM_MODEL configured in .env. See Docs/VOICE_PLAN.md and .env.example.

## Verify

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\check.ps1
npm.cmd --prefix widget test
npm.cmd --prefix frontend run build
```

Try the questions in Docs/Test_docs/AUTTAR_CRAWLED_DATA_QUESTIONS.txt and inspect each citation. The mock API can be started with scripts/mock.ps1 for fixture-only testing.

## 7. Expected deliverables

| Deliverable | Current state |
| --- | --- |
| Working demo | [Full-page assistant](https://13.127.175.156/) and [embeddable widget demo](https://13.127.175.156/widget/) |
| Source and setup/deployment instructions | Delivered in this repository and the AWS runbook |
| Widget/SDK or equivalent | Web component and integration guide delivered |
| Architecture, data flow and technology stack | Documented above and in the deployment runbook |
| Ingestion and refresh approach | Operator-driven crawl and publication delivered; daily scheduling and admin controls pending |
| API and integration docs | [OpenAPI](contracts/openapi.yaml) and [widget guide](widget/README.md) |
| Evaluation dataset and method | [50-question development set](Docs/Test_docs/AUTTAR_MANUAL_EVAL_50.csv) and [scoring methodology](Docs/Test_docs/MANUAL_EVAL_METHOD.md) |
| Accuracy, safety, latency, scalability and cost results | [Partial measured evaluation](eval/RESULTS_2026-12-18.md); broader evaluation and actual cost measurements pending |
| Load and concurrency | Three simultaneous requests completed in each of two smoke batches; sustained load evaluation pending |
| Threat model and adversarial report | Implemented guardrail tests; formal threat model and independent red-team report pending |
| Monitoring and operational approach | Runbook, service health and sanitized diagnostics; dashboards and alarm validation pending |
| Known limitations and improvements | Documented in the audits below |
| Recorded demonstration | Submission recording pending verification |
| Final presentation and live demonstration | Live demo available; final presentation pending confirmation |

The full brief-based audit is available in [expected deliverables](Docs/project_audit/EXPECTED_DELIVERABLES.md), [production readiness](Docs/project_audit/PRODUCTION_READINESS.md), [integration](Docs/project_audit/INTEGRATION.md) and [minimum functional expectations](Docs/project_audit/MINIMUM_FUNCTIONAL_EXPECTATIONS.md).
