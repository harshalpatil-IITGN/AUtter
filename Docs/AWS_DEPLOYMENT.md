# AUttar AWS submission deployment

## Decision and schedule

Use one on-demand Linux EC2 t3.small instance in Mumbai (ap-south-1). Serve the
already built frontend and widget with Nginx, run FastAPI under systemd, and use
the existing Pinecone and OpenAI services. Store secrets server-side. Keep the
existing team S3 snapshot archive. This avoids GPU hosting, NAT gateways,
managed databases, load balancer fees and a second embedding run for today's
submission. The local Ollama path remains available for development.

Allocate roughly 45–90 minutes for the AWS launch, upload, dependency installation,
HTTPS and smoke testing if sandbox permissions and connectivity are available.
Then reserve time for evaluation. The launch and public deployment must be
performed by the team in its authorized AWS account.

This is a low-cost public competition prototype with production-shaped controls.
The production bank rollout still needs the shared state, automated refresh,
availability, load and security validation described below.

```mermaid
flowchart LR
    Browser[Browser and embeddable widget] -->|HTTPS| Nginx[Nginx static UI and rate limits]
    Nginx -->|SSE over loopback| API[FastAPI systemd service]
    API -->|Masked search| Pinecone[Pinecone E5]
    API -->|Masked question and evidence| OpenAI[OpenAI draft and verification]
    API -->|Optional voice| Sarvam[Sarvam STT]
    API --> SQLite[(Encrypted EBS SQLite and pinned snapshot)]
    Crawl[Approved operator crawl] --> S3[(Private S3 snapshots)]
    Crawl --> Pinecone
    S3 -->|Release package| SQLite
    API --> Logs[System logs]
    EC2[EC2 instance] --> Metrics[CloudWatch EC2 metrics and budget alerts]
```

## 1. Budget

Estimate as of 18 December 2026, USD before tax, using 730 hours/month and
312 hours (18–30 December inclusive). Prices are approximate regional on-demand
rates. Check the AWS Pricing Calculator for the team account. The existing
credits and service restrictions determine eligibility.

| Item | Assumption | Through 30 December (312 hours) | Full month |
| --- | --- | ---: | ---: |
| EC2 t3.small | Linux, 2 vCPU/2 GiB, $0.0224/hour | $6.99 | $16.35 |
| Elastic/public IPv4 | One, $0.005/hour | $1.56 | $3.65 |
| gp3 encrypted EBS | 20 GiB, budget $0.10/GiB-month | $0.85 | $2.00 |
| S3 snapshot/version storage and requests | Small existing archive, allowance | <$1 | ~$1 |
| Standard SSM SecureString | Standard parameter, standard throughput | $0 | $0 |
| HTTPS certificate | Let's Encrypt, automatic renewal | $0 | $0 |
| Logs/metrics and modest transfers | Reserve | $2 | $5 |
| Estimated AWS total | Before taxes and external API costs | ~$12 | ~$28 |

If memory utilization or measured concurrency needs more headroom, t3.medium
has 4 GiB RAM and is approximately $0.0448/hour, adding roughly $7 for 312
hours or $16.35 monthly. Start with t3.small and standard CPU credits to avoid
unlimited surplus-credit charges. A 20 MB public JSON snapshot and prebuilt
static UI make this instance reasonable for the demo, subject to load testing.
Do not buy Reserved Instances or Savings Plans for a short competition.

OpenAI, Pinecone and Sarvam are separate service accounts. Confirm the organizers'
OpenAI credits, Pinecone quota and Sarvam remaining balance. AWS credit does
not automatically pay third-party API usage. The current GPT-5.4 mini list rate
is $0.75 per million input tokens and $4.50 per million output tokens. For an
illustrative interaction using 10,000 input and 1,000 output tokens across all
planning, drafting and review calls, cost is $0.012, or $12 per 1,000 interactions.
Retries and multiple claim reviews can materially increase those figures. Record
actual provider usage and divide the billed total by completed requests. Do the
same for Pinecone usage and speech seconds. The AWS example excludes these.

Create an AWS Budgets monthly cost budget for $100 (or the actual credit
remaining) and actual-spend alerts at 50%, 75%, 90% and 100%. Budget alerts
are delayed and do not stop all spending. Set project API limits, keep Nginx
rate limits active, and shut down when finished. Set a reminder to decommission
the instance and public IP on 31 December.

Pricing sources: [EC2 on-demand](https://aws.amazon.com/ec2/pricing/on-demand/),
[Mumbai t3.small regional estimate](https://cloud-credits.org/prices/ec2/t3-small/ap-south-1),
[public IPv4](https://aws.amazon.com/vpc/pricing/),
[EBS](https://aws.amazon.com/ebs/pricing/),
[S3](https://aws.amazon.com/s3/pricing/),
[SSM](https://aws.amazon.com/systems-manager/pricing/),
[AWS Budgets](https://aws.amazon.com/aws-cost-management/aws-budgets/pricing/),
[GPT-5.4 mini](https://developers.openai.com/api/docs/models/gpt-5.4-mini).

## 2. Prepare the release on Windows

Use a PowerShell terminal in the repo. Ensure the current approved Pinecone
snapshot has a matching publication record. Do not rerun the crawl merely to
deploy this version.

```powershell
Set-Location 'E:\Hackathons\AU-Saarthi'
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\check.ps1
npm.cmd --prefix widget install --no-audit --no-fund
npm.cmd --prefix frontend run build
npm.cmd --prefix widget run build -- --base /widget/
npm.cmd --prefix admin test
npm.cmd --prefix admin run build
.\.venv\Scripts\python.exe -B -m scripts.prepare_deployment
$Release = Get-ChildItem .\data\deploy\auttar-demo-*.zip | Sort-Object LastWriteTime -Descending | Select-Object -First 1
$Release.FullName
Get-FileHash -LiteralPath $Release.FullName -Algorithm SHA256
```

The admin portal reuses the widget's installed tools and builds with the base
`/admin/`; packaging stops if it was built for another path. The resulting
ignored archive contains allowed application source, the chat, widget and admin
static builds, deployment configurations, the public development benchmark
(the team sheet and its labelled supplement), the public E5 snapshot and a fresh
SQLite database with its matching publication records. A sealed benchmark is
never packaged. The local chat and crawl
database, personal AWS configuration and environment secrets are excluded.
Keep the archive private and transfer it over SSH. The original snapshot
remains in team S3 for recovery. Save the release commit and archive SHA-256.

Run each command separately and stop if one fails. On Windows, close the
widget/frontend Vite terminals with Ctrl+C before dependency installation.
If npm reports EPERM on a native .node file, another process or security
software may be holding it. Close the relevant Vite processes and retry the
install. Avoid npm ci while those servers are running because it first removes
node_modules. If the Python checks show errors, run
`.\.venv\Scripts\python.exe -B -m pytest backend/tests -x -q --tb=short`
and inspect the first error before packaging.

## 3. Launch EC2 in the team AWS account

### Database choice and required action

For the single-instance submission demo, retain SQLite on the instance's
encrypted EBS volume. The release preparation script creates a new
`data/auttar.db` containing the matching Pinecone publication records only.
It does not copy the Windows database's chat history or crawler data. When
the API starts, it adds its chat tables to that new database. No separate
database service, Supabase project, or database credentials are needed for
this deployment. Check that EC2 has a persistent encrypted root volume and
follow the install commands in section 4. Removing the instance/root volume
can remove its conversations.

Before a replacement or upgrade, back up the SQLite database using SQLite's
online backup API. From the Ubuntu SSH session:

```bash
sudo install -d -o auttar -g auttar -m 700 /opt/auttar/backups
sudo -u auttar /opt/auttar/.venv/bin/python -c "import sqlite3; s=sqlite3.connect('/opt/auttar/data/auttar.db'); d=sqlite3.connect('/opt/auttar/backups/pre-update.db'); s.backup(d); d.close(); s.close()"
```

Treat the backup as sensitive because it contains chat history. Protect and
retain or delete it according to the team's approved policy. An EBS snapshot
and restoration procedure should be tested before relying on it for recovery.
Avoid overwriting the running database with the clean release database during
an update. S3 snapshots hold the source corpus and do not automatically contain
the latest SQLite conversations.

For multiple application instances, the recommended AWS-native next step is
DynamoDB on-demand for browser-owned sessions and messages, with separate
environment tables, restricted IAM, server-side encryption, 90-day expiry,
and a tested backup/restore policy. AWS credits may cover eligible usage.
The API currently uses SQLite directly, so creating a DynamoDB table alone
does not connect it. Implement and test a storage adapter, migrate only the
records approved for retention, and verify owner isolation, deletion,
concurrent writes and rollback before moving traffic. Keep publication
metadata and snapshot versions consistent during refresh. DynamoDB TTL
deletion is asynchronous, so reads must also enforce expiration. See
[DynamoDB on-demand pricing](https://aws.amazon.com/dynamodb/pricing/),
[TTL behavior](https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/TTL.html),
and [expired-item read guidance](https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/ttl-expired-items.html).
Supabase/Postgres is an alternative when relational queries are needed, but
would add a separate service account, integration and potentially separate
billing. The current app has no production adapter for either option.

1. Open AWS Console in the competition account, choose Mumbai, and navigate to
   EC2 → Launch instance. Name it `auttar-demo`.
2. Choose Ubuntu Server 24.04 LTS x86_64, an on-demand t3.small, and create
   or select an SSH key pair. Download the private PEM to a secure location.
3. Choose an approved public subnet with internet access for the external
   model APIs. Enable public IPv4. Use an encrypted 20 GiB gp3 root volume
   and require IMDSv2 in advanced details. Set credit specification to Standard.
4. Security group inbound rules: TCP 22 from your own public IP only, TCP 80
   and 443 from anywhere (for HTTPS and certificate validation). Keep TCP 8010
   private. If the sandbox provides Session Manager, use its managed access
   instead of SSH. Do not open all ports.
5. If allowed, associate one Elastic IP to keep the submission URL stable
   across restarts. Otherwise keep the instance running and retain its allocated
   public IP. Release the Elastic IP when done.
6. For Parameter Store, have your event administrator attach an approved EC2
   role with permission for `ssm:GetParameter` on
   `arn:aws:ssm:ap-south-1:TEAM_ACCOUNT_ID:parameter/auttar/prod/runtime-env`.
   Use the AWS managed SSM key or the approved KMS key with necessary decrypt
   permission. Leave the role's permissions restricted. If IAM changes are
   unavailable, use the sealed server file option below.

If launch, Elastic IP or storage is denied by the sandbox, use the organizers'
approved template and contact support for the minimum needed permission. Do not
move the workload to a personal AWS account inadvertently.

## 4. Copy the release and install dependencies

From Windows PowerShell, replace these two placeholders with the team instance
public IP and your local key path. Verify the SSH host fingerprint in the EC2
console at first connection.

```powershell
$ServerIp = 'YOUR_ELASTIC_OR_PUBLIC_IP'
$KeyFile = 'C:\path\to\auttar-ec2.pem'
scp -i $KeyFile $Release.FullName "ubuntu@${ServerIp}:/home/ubuntu/auttar-demo.zip"
ssh -i $KeyFile "ubuntu@$ServerIp"
```

All remaining server commands in steps 4–7 run in the Ubuntu SSH shell.

```bash
sha256sum ~/auttar-demo.zip
sudo apt-get update
sudo apt-get install -y python3-venv nginx unzip curl snapd
id auttar >/dev/null 2>&1 || sudo useradd --system --create-home --shell /usr/sbin/nologin auttar
sudo install -d -m 0755 /opt/auttar
sudo unzip ~/auttar-demo.zip -d /opt/auttar
sudo python3 -m venv /opt/auttar/.venv
sudo /opt/auttar/.venv/bin/python -m pip install --upgrade pip
sudo /opt/auttar/.venv/bin/python -m pip install -r /opt/auttar/requirements/dev.lock
sudo chown -R auttar:auttar /opt/auttar/data
sudo chmod 750 /opt/auttar/data
```

Confirm the uploaded SHA-256 matches the local value. These commands assume a
fresh instance. For future releases preserve the cloud chat database and perform
a controlled snapshot/database publication swap rather than unzipping over it.

## 5. Configure runtime secrets and models

In AWS Systems Manager → Parameter Store, create a standard SecureString
parameter named `/auttar/prod/runtime-env` in Mumbai. Select the approved key.
Paste the values as newline-separated assignments, with your own API keys
and Pinecone host. This is the template. No credential goes into the archive.

```dotenv
AUTTAR_MODE=local
AUTTAR_ANSWER_PROVIDER=openai
AUTTAR_BASE_URL=https://www.au.bank.in
AUTTAR_ALLOWED_HOSTS=www.au.bank.in,www.aubank.in
PINECONE_INDEX_HOST=YOUR_PINECONE_INDEX_HOST
PINECONE_API_KEY=YOUR_PINECONE_KEY
OPENAI_API_KEY=YOUR_OPENAI_KEY
OPENAI_CHAT_MODEL=gpt-5.4-mini
SUGGESTION_QUESTIONS=True
SUGGESTION_QUESTIONS_COUNT=3
RAG_TOP_K=18
MAX_OUTPUT_TOKENS=3072
RAG_TOP_P=1.0
TEMPERATURE=0.2
AUTTAR_SPEECH_PROVIDER=sarvam
SARVAM_API_KEY=YOUR_SARVAM_KEY
AUTTAR_SARVAM_MODEL=saaras:v4
AUTTAR_VOICE_MAX_SECONDS=30
```

Use the host from the existing E5 publication. The new instance will validate
it against the exported record at startup. `AUTTAR_MODE=local` continues to
describe the implementation; the explicit answer provider chooses OpenAI.
The AWS adapters envisaged in the original roadmap are not required here.
The token limit is a maximum, so 3072 allows fuller answers when evidence is
available without forcing extra detail. The higher retrieval cap can improve
coverage and increases input tokens. No re-embedding is needed.

If the EC2 role has access to the parameter, install the AWS CLI and retrieve it
without displaying the value in the terminal:

```bash
cd /tmp
curl -fsSL https://awscli.amazonaws.com/awscli-exe-linux-x86_64.zip -o awscliv2.zip
unzip -q awscliv2.zip
sudo ./aws/install
sudo sh -c 'umask 077; /usr/local/bin/aws ssm get-parameter --region ap-south-1 --name /auttar/prod/runtime-env --with-decryption --query Parameter.Value --output text > /etc/auttar.env.new && mv /etc/auttar.env.new /etc/auttar.env'
sudo chmod 600 /etc/auttar.env
```

If Parameter Store or IAM is unavailable, provision the root-owned file via
the encrypted SSH connection:

```bash
sudo install -m 600 /dev/null /etc/auttar.env
sudoedit /etc/auttar.env
```

Paste the same template with real values and save. This file belongs only on the
server. Never copy it into the archive, display it or commit it. For the later
production design use instance-role access to the managed secret store.

```bash
sudo install -m 644 /opt/auttar/deploy/auttar.service /etc/systemd/system/auttar.service
sudo systemctl daemon-reload
sudo systemctl enable --now auttar
sudo systemctl status auttar --no-pager
curl -fsS http://127.0.0.1:8010/v1/health
```

Create the first admin portal account on the server. There is no default
account or password. The command asks for a password of at least 12
characters twice, without echoing it, and stores only its scrypt hash in
`/opt/auttar/data/admin.db`:

```bash
cd /opt/auttar
sudo -u auttar /opt/auttar/.venv/bin/python -B -m backend.app.admin.cli create-user YOUR_ADMIN_NAME
```

Create one account per person; benchmark correctness needs two different raters.
The portal's databases (`admin.db`, `telemetry.db`, `evaluation.db`) sit in
`/opt/auttar/data` next to the chat database. Telemetry holds outcome codes,
timings and labels, never question or answer text. Optional additions to
`/etc/auttar.env`: `AUTTAR_ENVIRONMENT=production` (labels the portal and forces
the Secure cookie flag, which is also set automatically behind HTTPS Nginx),
`AUTTAR_RELEASE` (release label recorded on benchmark runs) and
`AUTTAR_SEALED_BENCHMARK_PATH` (a server-only JSONL file readable by the
`auttar` user, for example under `/etc/auttar/`; never under `/home`, which
the service cannot read). Restart the service after changing the file.

If startup fails, inspect fixed diagnostics with
`sudo journalctl -u auttar -n 40 --no-pager`. The model and index must be
reachable from the instance. Check credentials in the protected configuration.

## 6. Enable trusted HTTPS without buying a domain

Use the same public IP you intend to submit, ideally the Elastic IP.
Let's Encrypt supports short-lived IP certificates through Certbot 5.4 or later.
This avoids requiring DNS or a purchased domain. The certificates last a little
over six days and require working renewal. See the [official Certbot IP guide](https://letsencrypt.org/2026/03/11/shorter-certs-certbot.html).

```bash
sudo install -d /var/www/letsencrypt
sudo install -m 644 /opt/auttar/deploy/nginx-http.conf /etc/nginx/sites-available/auttar
sudo unlink /etc/nginx/sites-enabled/default
sudo ln -s /etc/nginx/sites-available/auttar /etc/nginx/sites-enabled/auttar
sudo nginx -t
sudo systemctl enable --now nginx
sudo systemctl reload nginx
sudo snap install --classic certbot
/snap/bin/certbot --version
PUBLIC_IP='YOUR_ELASTIC_OR_PUBLIC_IP'
CERT_EMAIL='YOUR_TEAM_LEADER_EMAIL'
sudo /snap/bin/certbot certonly --non-interactive --agree-tos --email "$CERT_EMAIL" --preferred-profile shortlived --webroot --webroot-path /var/www/letsencrypt --ip-address "$PUBLIC_IP" --cert-name auttar --deploy-hook "systemctl reload nginx"
sudo install -m 644 /opt/auttar/deploy/nginx-api.inc /etc/nginx/auttar-api.inc
sudo install -m 644 /opt/auttar/deploy/nginx-admin-headers.inc /etc/nginx/auttar-admin-headers.inc
sed "s/__PUBLIC_IP__/$PUBLIC_IP/g" /opt/auttar/deploy/nginx-https.conf | sudo tee /etc/nginx/sites-available/auttar >/dev/null
sudo nginx -t
sudo systemctl reload nginx
sudo /snap/bin/certbot renew --dry-run
systemctl list-timers --all | grep certbot
```

Do not bypass browser certificate checks. If the sandbox prohibits certificate
validation or snap installation, ask for the organizers' approved TLS ingress
or domain and certificate template. With an approved domain, use its valid
certificate and update the Nginx hostname and certificate paths. Never expose
the unencrypted API to public users. Keep port 80 for ACME and redirects.

## 7. Verify and submit

From your own Windows browser open `https://YOUR_IP/` for the main chat,
`https://YOUR_IP/widget/` for the widget and `https://YOUR_IP/admin/` for the
admin portal. Sign in with the account created in step 5, check that the
header shows the connected state and that System Health reports the backend.
Starting a benchmark run with the OpenAI provider sends billed requests, one per
case, so start one only when the team has agreed to the cost. In PowerShell:

```powershell
curl.exe -i "https://$ServerIp/v1/health"
curl.exe -i "https://$ServerIp/v1/speech/config"
curl.exe -I "https://$ServerIp/admin/"
.\.venv\Scripts\python.exe -B -m scripts.smoke_deployment --url "https://$ServerIp" --users 1
.\.venv\Scripts\python.exe -B -m scripts.smoke_deployment --url "https://$ServerIp" --users 3
```

The admin response should be 200 with `Cache-Control: no-store` and a
`Content-Security-Policy` header. Allow at least one minute between bursts to let rate limits recover. Then run
`--users 6` to verify graceful throttling. The gateway allows three concurrent
chat/speech requests per client IP and twelve globally, with small per-IP and
global request-rate budgets. A 429 response during the stress burst is expected
and should be recorded. Successful requests must complete with verified
citations, correct refusals, and no exposed provider credentials. Confirm in
two browser profiles that chats are isolated. Ask a KYC question and then
"What are the steps for it?" in the same chat. Test voice permission over HTTPS.
Record architecture, the two public URLs, actual evaluation scores and latency.

Use [the 50-question manual evaluation sheet](Test_docs/AUTTAR_MANUAL_EVAL_50.csv)
and [scoring instructions](Test_docs/MANUAL_EVAL_METHOD.md), or run the same
sheet with its labelled supplement from the admin portal's Benchmark page and
rate the answers there. Do not report the slide's targets as measured results.

## 8. Production readiness against brief C

| Requirement | Today | Production expansion |
| --- | --- | --- |
| Secure cloud and concurrency | HTTPS, Nginx rate/concurrency limits, private Uvicorn socket, bounded provider timeouts, multiple requests | AWS ALB with ACM and AWS WAF, ECS Fargate autoscaling across two availability zones |
| Scalable state | SQLite on encrypted EBS, single instance | DynamoDB with expiry and strict ownership; immutable shared snapshots in S3; API tasks stateless |
| Queue and refresh | Existing approved operator crawl and publish workflow | EventBridge schedule at least every 24h, SQS jobs, bounded crawler workers, dead-letter queue; atomic verified index activation and admin-triggered refresh/status |
| Cache and performance | Pinned corpus in process, no proxy caching of chat or history | Version-aware caching of public verified answers with bounded expiry and privacy checks; measure first |
| Failures and monitoring | Systemd restarts, fixed diagnostics, EC2 basic CloudWatch metrics, budget alerts | CloudWatch dashboards, alarms on latency/errors/queue lag and provider usage; structured traces without raw questions |
| Secrets | SecureString/role or root-only file, secrets never served by Nginx | IAM roles, managed rotation, environment-specific credentials |
| HA and recovery | One instance, S3 public corpus archive and deploy artifact, clean restore path | Multi-AZ tasks, DynamoDB backups with approved retention, durable index versions, tested rollback/failover |
| Dev/test/prod | Local development and policy fixtures; distinct demo secrets and database | Separate AWS environments, deployment pipeline, versioned infrastructure and test gates |
| Abuse and PII | Input masking, evidence verification, guarded provider calls, HTTPS and rate limits | Formal threat model, red-team and accessibility reviews, stronger PII detection and WAF/bot rules |
| Cost | Budget estimates and measured latency script | Per-request provider usage accounting, quota alarms, autoscaling cost policies |

Today EC2 is intentionally kept to one instance for cost and time. Do not
claim horizontal scaling, automatic daily refresh, admin-triggered corpus
refresh or HA has already been deployed. The admin portal monitors traffic and
runs benchmarks; it cannot change the corpus or the answer pipeline. The published source archive can be
restored without customer chat data. Before any refresh, verify authorized
scope, run crawler/report/publish on the authorized ingestion machine, and
schedule a controlled release update with matching snapshot and publication
metadata; there is no live hot-swap yet. A multi-replica version requires shared
session storage. The bank's production deployment remains subject to
the organizer's technical and information-security reviews.

For today's submission, enable CloudWatch basic EC2 monitoring and alarms for
status check failure and sustained CPU utilization (e.g. 80%), inspect
`free -h`, `df -h` and `journalctl -u auttar`. Before decommissioning,
preserve the code, non-sensitive evaluation results and public snapshot/manifest.
Stop/terminate the instance according to the organizer's instructions and release
unused EBS volumes, backups and Elastic IP allocations. Keep chat data subject
to the retention policy.
