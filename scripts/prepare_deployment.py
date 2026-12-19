"""Package the demo release with a fresh DB containing publication records only."""

from contextlib import closing
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
from uuid import uuid4
from zipfile import ZIP_DEFLATED, ZipFile

from backend.app.domain.live_snapshot import ROOT, DATABASE
from scripts.publish_snapshot import E5_SNAPSHOT, load_e5_snapshot


def main():
    _, snapshot = load_e5_snapshot()
    snapshot_id = snapshot['manifest']['id']
    if snapshot['manifest'].get('namespace') != 'banking':
        raise SystemExit('Publish the banking corpus first.')
    with closing(sqlite3.connect(DATABASE.resolve().as_uri() + '?mode=ro', uri=True)) as source:
        records = source.execute(
            """SELECT snapshot_id, index_host, indexed_at, s3_uri, record_count
               FROM snapshot_publications WHERE snapshot_id = ? AND record_count = ?""",
            (snapshot_id, len(snapshot['chunks']))).fetchall()
    if not records:
        raise SystemExit('No matching completed Pinecone publication.')

    for surface in ('frontend', 'widget', 'admin'):
        if not (ROOT / surface / 'dist/index.html').is_file():
            raise SystemExit(f'Build {surface} before packaging.')
    # Nginx serves the admin portal from /admin/, so its build must load assets from there.
    if '/admin/assets/' not in (ROOT / 'admin/dist/index.html').read_text(encoding='utf-8'):
        raise SystemExit('Rebuild admin with npm.cmd --prefix admin run build (base /admin/).')

    destination = ROOT / 'data/deploy'
    destination.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=destination) as staging:
        db_path = Path(staging) / 'auttar.db'
        with closing(sqlite3.connect(db_path)) as db, db:
            db.execute("""CREATE TABLE snapshot_publications (
                snapshot_id TEXT NOT NULL, index_host TEXT NOT NULL,
                indexed_at TEXT NOT NULL, s3_uri TEXT NOT NULL,
                record_count INTEGER NOT NULL, PRIMARY KEY (snapshot_id, index_host))""")
            db.executemany('INSERT INTO snapshot_publications VALUES (?, ?, ?, ?, ?)', records)

        archive_path = Path(staging) / 'auttar-demo.zip'
        with ZipFile(archive_path, 'w', compression=ZIP_DEFLATED) as archive:
            # Keep the package allowlist narrow: no .env, local chat history,
            # legacy code, crawl database, local credentials or virtualenv.
            files = [
                *ROOT.joinpath('backend/app').rglob('*.py'),
                ROOT / 'scripts/publish_snapshot.py',
                ROOT / 'config/crawl_scope.yaml',
                ROOT / 'requirements/dev.lock',
                ROOT / 'pyproject.toml',
                *(ROOT / 'deploy' / name for name in
                  ('auttar.service', 'nginx-http.conf', 'nginx-https.conf', 'nginx-api.inc',
                   'nginx-admin-headers.inc')),
                *ROOT.joinpath('frontend/dist').rglob('*'),
                *ROOT.joinpath('widget/dist').rglob('*'),
                *ROOT.joinpath('admin/dist').rglob('*'),
                # The public development benchmark. The sealed set never enters the archive.
                ROOT / 'Docs/Test_docs/AUTTAR_MANUAL_EVAL_50.csv',
                ROOT / 'eval/datasets/development_supplement.jsonl',
                E5_SNAPSHOT,
            ]
            for path in files:
                if path.is_file():
                    archive.write(path, path.relative_to(ROOT).as_posix())
            archive.write(db_path, 'data/auttar.db')
        release = destination / f'auttar-demo-{uuid4().hex}.zip'
        archive_path.replace(release)
    print(f'Packed {len(snapshot["chunks"])} source passages and a fresh publication database.')
    print(f'Release: {release}')


if __name__ == '__main__':
    main()
