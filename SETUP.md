# FileVault - Setup Guide

## Quick Start (local development)

```bash
# 1. Create + activate a virtual environment
python3 -m venv venv
source venv/bin/activate          # Windows: venv\Scripts\activate

# 2. Install dependencies
pip install -r requirements.txt

# 3. Set up your environment
cp .env.example .env
# Edit .env - at minimum set DATABASE_URL to your local PostgreSQL

# 4. Create the PostgreSQL database
psql -U postgres -c "CREATE DATABASE filevault;"

# 5. Run the app (tables + admin seed happen automatically)
python app.py
# → http://localhost:5000
```

Admin login: admin@example.com / AdminPass123! (from .env)

---

## Phase 2: AWS deployment

| What to change | Where |
|---|---|
| `DATABASE_URL` | Point to AWS RDS endpoint in `.env` |
| `STORAGE_MODE=s3` | `.env` |
| `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`, `S3_BUCKET_NAME` | `.env` |
| Web server | `gunicorn "app:create_app()" -w 4 -b 0.0.0.0:8000` |
| Presigned URLs | Call `storage_service.generate_presigned_url(s3_key)` instead of using `file_url` directly |
| CloudFront | Replace S3 URL base in `_upload_to_s3()` with your CF distribution URL |

**No route handler or model code changes required for the S3/RDS switch.**
