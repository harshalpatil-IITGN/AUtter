# Future live updates

This procedure updates multiple source files on the current EC2 instance and both web interfaces. It preserves the live SQLite chat database, the current source snapshot and `/etc/auttar.env`. For a corpus migration, see the final section.

## 1. Compare your local project with the deployed release

In Windows PowerShell, at the repository root, inspect your changes and prepare a candidate release. Git shows differences from your last commit. The later server comparison shows differences from the actually installed files, including manual edits.

```powershell
Set-Location 'E:\Hackathons\AU-Saarthi'
git status --short
git diff --stat
git diff --name-status HEAD
# Review and test your intended changes before creating the release.
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\check.ps1
npm.cmd --prefix widget test
npm.cmd --prefix widget run typecheck
npm.cmd --prefix frontend run build
npm.cmd --prefix widget run build -- --base /widget/
npm.cmd --prefix admin test
npm.cmd --prefix admin run build
.\.venv\Scripts\python.exe -B -m scripts.prepare_deployment
$Release = Get-ChildItem .\data\deploy\auttar-demo-*.zip | Sort-Object LastWriteTime -Descending | Select-Object -First 1
$Release.FullName
Get-FileHash -LiteralPath $Release.FullName -Algorithm SHA256
```

Stop if any test, build or packaging command fails. Record the hash and commit with the release. In the same PowerShell terminal, upload the candidate to the Ubuntu user's home and connect.

```powershell
$ServerIp = '13.127.175.156'
$KeyFile = Join-Path $env:USERPROFILE '.ssh\auttar\auttar-ec2.pem'
scp -o IdentitiesOnly=yes -i $KeyFile $Release.FullName "ubuntu@${ServerIp}:/home/ubuntu/auttar-next.zip"
ssh -o IdentitiesOnly=yes -i $KeyFile "ubuntu@$ServerIp"
```

Run the following in the SSH terminal (prompt `ubuntu@...:~$`). These commands only stage and compare. Confirm the SHA-256 equals the one printed in PowerShell before extraction.

```bash
sha256sum ~/auttar-next.zip
stage=$(mktemp -d "$HOME/auttar-next.XXXXXX")
unzip -q ~/auttar-next.zip -d "$stage"
cd /opt/auttar
for path in backend/app frontend/dist widget/dist admin/dist config requirements deploy; do
    sudo diff -qr --exclude=__pycache__ --exclude='*.pyc' "$path" "$stage/$path"
done
sudo diff -q scripts/publish_snapshot.py "$stage/scripts/publish_snapshot.py"
sudo diff -q pyproject.toml "$stage/pyproject.toml"
sudo sha256sum data/gate3/pinecone_e5_snapshot.json "$stage/data/gate3/pinecone_e5_snapshot.json"
```

`Only in /opt/auttar` means a live-only file. `Only in /home/ubuntu/auttar-next...` means a candidate-only file. `Files ... differ` means changed content. No output from an individual `diff` means identical files. A diff exit code of 1 is expected when files differ. For a particular changed source file, inspect `sudo diff -u /opt/auttar/backend/app/main.py "$stage/backend/app/main.py"`. Hashed Vite asset names will often differ when frontend code changes. The two snapshot hashes must match for the ordinary code-only update below. If they differ, use the corpus procedure.

## 2. Back up and update the code and builds

Stay in the same SSH terminal so `$stage` remains available. Install `rsync` once if needed. Create a uniquely dated backup including the current source and builds and an online SQLite backup. The backup folder is private and is subject to the chat retention policy.

```bash
sudo apt-get install -y rsync
cd /opt/auttar
backup=/opt/auttar/backups/release-$(date -u +%Y%m%dT%H%M%SZ)
sudo install -d -m 700 "$backup"
sudo cp -a --parents backend/app frontend/dist widget/dist config requirements deploy scripts/publish_snapshot.py pyproject.toml "$backup/"
[ -d admin/dist ] && sudo cp -a --parents admin/dist "$backup/"
db_backup=$(sudo -u auttar mktemp /opt/auttar/data/pre-update.XXXXXX.db)
sudo -u auttar /opt/auttar/.venv/bin/python -c "import sqlite3,sys; s=sqlite3.connect('/opt/auttar/data/auttar.db'); d=sqlite3.connect(sys.argv[1]); s.backup(d); d.close(); s.close()" "$db_backup"
sudo mv "$db_backup" "$backup/auttar.db"
sudo chmod 600 "$backup/auttar.db"
printf '%s\n' "$backup"
```

Record the backup path. If any backup command fails, stop and resolve it before deploying. When the snapshot hashes match and you have reviewed the diff, run the following one command at a time. Backend and dependency updates require a short service restart. `--delete` is scoped to packaged backend code in the update commands, so obsolete backend files are removed. For a purely static change, the backend may stay running and only the dist commands are needed. The first release with the admin portal also needs the Nginx `/admin/` location and `auttar-admin-headers.inc` from [AWS_DEPLOYMENT.md](AWS_DEPLOYMENT.md) step 6, and an admin account from step 5.

```bash
sudo systemctl stop auttar
sudo rsync -a --delete "$stage/backend/app/" /opt/auttar/backend/app/
sudo rsync -a "$stage/frontend/dist/" /opt/auttar/frontend/dist/
sudo rsync -a "$stage/widget/dist/" /opt/auttar/widget/dist/
sudo install -d -m 755 /opt/auttar/admin/dist /opt/auttar/eval/datasets /opt/auttar/Docs/Test_docs
sudo rsync -a "$stage/admin/dist/" /opt/auttar/admin/dist/
sudo install -m 644 "$stage/eval/datasets/development_supplement.jsonl" /opt/auttar/eval/datasets/development_supplement.jsonl
sudo install -m 644 "$stage/Docs/Test_docs/AUTTAR_MANUAL_EVAL_50.csv" /opt/auttar/Docs/Test_docs/AUTTAR_MANUAL_EVAL_50.csv
sudo install -m 644 "$stage/config/crawl_scope.yaml" /opt/auttar/config/crawl_scope.yaml
sudo install -m 644 "$stage/scripts/publish_snapshot.py" /opt/auttar/scripts/publish_snapshot.py
sudo install -m 644 "$stage/requirements/dev.lock" /opt/auttar/requirements/dev.lock
sudo install -m 644 "$stage/pyproject.toml" /opt/auttar/pyproject.toml
sudo /opt/auttar/.venv/bin/python -m pip install -r /opt/auttar/requirements/dev.lock
sudo systemctl start auttar
sudo systemctl status auttar --no-pager
curl -fsS http://127.0.0.1:8010/v1/health
curl -fsS https://13.127.175.156/v1/health
```

The static build commands copy new assets without deleting old hashed assets, allowing already open pages to finish loading. After a successful rollout, retire stale assets in a planned maintenance window. The `deploy/` files are templates. If those change, review the specific systemd/Nginx changes and follow the matching installation instructions in [AWS_DEPLOYMENT.md](AWS_DEPLOYMENT.md). `sudo systemctl daemon-reload` is needed after changing the installed systemd unit; `sudo nginx -t` must pass before a Nginx reload. Preserve the configured IP/domain and TLS paths.

## 3. Verify the update

From your PC open https://13.127.175.156/ and https://13.127.175.156/widget/. Refresh (Ctrl+F5). If the admin portal is installed, sign in at https://13.127.175.156/admin/ and check System Health. Ask a public banking question that yields several claims from one source, then one that cites several distinct sources, and inspect links and suggestions. Restore an existing conversation and confirm history still loads. Test a public follow-up and Hindi/Hinglish prompts. Test microphone transcription if voice is enabled. Check failures with `sudo journalctl -u auttar -n 60 --no-pager` on Ubuntu. Keep logs private.

In Windows PowerShell, optionally run the small concurrent smoke:

```powershell
.\.venv\Scripts\python.exe -B -m scripts.smoke_deployment --url https://13.127.175.156 --users 3
```

Record the live verification and release hash. Keep the previous backup until acceptance.

## 4. Roll back an unsuccessful update

In SSH, set `$backup` to the exact backup directory printed earlier if you have reconnected, and check that its files exist. Restore code and assets; reinstall the previous dependency lock. This keeps the current live database, which is normally correct for backwards-compatible updates. If a schema migration occurred, use a reviewed migration rollback or SQLite backup restore during downtime; restoring older data can lose intervening chats.

```bash
# In the original SSH session, backup is already set.
test -d "$backup/backend/app" && test -f "$backup/requirements/dev.lock"
sudo systemctl stop auttar
sudo rsync -a --delete "$backup/backend/app/" /opt/auttar/backend/app/
sudo rsync -a --delete "$backup/frontend/dist/" /opt/auttar/frontend/dist/
sudo rsync -a --delete "$backup/widget/dist/" /opt/auttar/widget/dist/
sudo cp -a "$backup/config/crawl_scope.yaml" /opt/auttar/config/crawl_scope.yaml
sudo cp -a "$backup/scripts/publish_snapshot.py" /opt/auttar/scripts/publish_snapshot.py
sudo cp -a "$backup/requirements/dev.lock" /opt/auttar/requirements/dev.lock
sudo cp -a "$backup/pyproject.toml" /opt/auttar/pyproject.toml
sudo /opt/auttar/.venv/bin/python -m pip install -r /opt/auttar/requirements/dev.lock
sudo systemctl start auttar
curl -fsS http://127.0.0.1:8010/v1/health
```

If you also changed actual Nginx/systemd files, restore their separately recorded backups, validate Nginx, reload systemd and restart the service. Keep a tested release-specific environment for future releases with incompatible dependency upgrades.

## 5. Configuration and corpus changes

For runtime configuration on Ubuntu, `sudoedit /etc/auttar.env`, save, then `sudo systemctl restart auttar` and check health. Keep the settings file private. Browser-side build values require rebuilding and publishing the relevant static assets.

A new corpus needs a matching Pinecone publication, public snapshot JSON and `snapshot_publications` database record. The release archive contains a fresh database intended for first installation. Preserve the live database and session history by backing up and merging the new publication record into it, then activating the corresponding snapshot during a controlled downtime. Verify model/dimension/index compatibility, record counts and citations before activation. A crawl is unnecessary for UI or code changes. See the existing [deployment runbook](AWS_DEPLOYMENT.md) for initial deployment, database policy, and corpus publication. The code-only procedure intentionally requires the same snapshot hash.

