# Local Neo4j Quickstart (Windows/Linux/macOS)

Panduan ini menyiapkan MiroFish lokal dengan Neo4j Docker + startup satu perintah.

## 1) Isi `.env` di root project

Minimal wajib:

```env
LLM_API_KEY=...
LLM_BASE_URL=...
LLM_MODEL_NAME=...

NEO4J_URI=bolt://localhost:7687
NEO4J_USER=neo4j
NEO4J_PASSWORD=password123
```

## 2) Jalankan one-command startup

### Windows (PowerShell)

```powershell
./scripts/start-local.ps1
```

Jika `uv` belum ter-install, script tetap bisa jalan **asal** `backend/.venv` sudah ada, dan gunakan:

```powershell
./scripts/start-local.ps1 -SkipInstall
```

Opsional:

```powershell
# Tanpa install dependency ulang
./scripts/start-local.ps1 -SkipInstall

# Backend only (tanpa frontend)
./scripts/start-local.ps1 -NoFrontend
```

### Linux/macOS (bash)

```bash
chmod +x scripts/start-local.sh scripts/check-neo4j.sh
./scripts/start-local.sh
```

Jika `uv` belum ter-install, script tetap bisa jalan **asal** `backend/.venv` sudah ada, dan gunakan:

```bash
./scripts/start-local.sh --skip-install
```

Opsional:

```bash
./scripts/start-local.sh --skip-install
./scripts/start-local.sh --no-frontend
```

## 3) Health check manual

### Windows

```powershell
./scripts/check-neo4j.ps1
```

### Linux/macOS

```bash
./scripts/check-neo4j.sh
```

## 4) Stop / Reset lokal stack

### Stop

Windows:

```powershell
./scripts/stop-local.ps1

# Biarkan Neo4j tetap hidup
./scripts/stop-local.ps1 -KeepNeo4j
```

Linux/macOS:

```bash
./scripts/stop-local.sh

# Biarkan Neo4j tetap hidup
./scripts/stop-local.sh --keep-neo4j
```

### Reset

Windows:

```powershell
# Reset normal (volume Neo4j tetap)
./scripts/reset-local.ps1

# Reset total + hapus volume Neo4j (DESTRUCTIVE)
./scripts/reset-local.ps1 -PruneVolumes
```

Linux/macOS:

```bash
# Reset normal (volume Neo4j tetap)
./scripts/reset-local.sh

# Reset total + hapus volume Neo4j (DESTRUCTIVE)
./scripts/reset-local.sh --prune-volumes
```

## 5) Neo4j browser

- URL: http://localhost:7474
- Username: `neo4j`
- Password: dari `NEO4J_PASSWORD`

## 6) Troubleshooting singkat

- Neo4j tidak healthy:

```bash
docker logs mirofish-neo4j
```

- Port bentrok (`7474` / `7687`):
  - Matikan service lain yang pakai port tersebut, atau ubah mapping di `docker-compose.neo4j.yml`.

- Backend gagal validasi config:
  - Pastikan `.env` root terisi `LLM_API_KEY` + `NEO4J_PASSWORD`.
