# FileVault

Secure file management web application built with Flask, PostgreSQL, and AWS S3.
Supports user authentication, role-based access control (RBAC), and file upload/download
with metadata stored in PostgreSQL and binaries stored in S3.

---

## Quick Start (Local Development)

### Prerequisites
- Python 3.11+
- PostgreSQL running locally

```bash
# 1. Clone the repo
git clone https://github.com/YOUR_USERNAME/filevault.git
cd filevault

# 2. Create virtual environment
python3 -m venv venv
source venv/bin/activate       # Windows: venv\Scripts\activate

# 3. Install dependencies
pip install -r requirements.txt

# 4. Configure environment
cp .env.example .env
# Edit .env - set DATABASE_URL to your local PostgreSQL

# 5. Create the database
psql -U postgres -c "CREATE DATABASE filevault;"

# 6. Run (tables + admin created automatically on first start)
python app.py
```

Open: http://localhost:5000

**Default admin**: `admin@example.com` / `AdminPass123!` (from `.env`)

---

## AWS Deployment (Phase 2)

> Full instructions: [docs/deployment_guide.md](docs/deployment_guide.md)

```bash
cd deploy/terraform
cp terraform.tfvars.example terraform.tfvars
# Fill in terraform.tfvars with real values

terraform init
terraform apply
# → Outputs the ALB URL after ~10 minutes
```

---

## Project Structure

```
filevault/
├── app.py                      Application factory, health endpoint
├── config.py                   Dev / Production config classes
├── extensions.py               Flask extension instances (db, bcrypt, login)
├── wsgi.py                     Gunicorn WSGI entry point
├── gunicorn_config.py          Gunicorn worker / timeout settings
├── requirements.txt
├── .env.example
│
├── models/
│   ├── user.py                 User model with bcrypt helpers
│   └── uploaded_file.py        File metadata model (s3_key, file_url, etc.)
│
├── controllers/
│   ├── auth.py                 Register, login, logout
│   ├── user.py                 Dashboard, upload, download, delete, profile
│   └── admin.py                Admin dashboard, user management, file inspection
│
├── services/
│   └── storage_service.py      S3 / local abstraction (IAM-role-aware boto3)
│
├── templates/                  Jinja2 HTML templates (Bootstrap 5)
├── static/                     CSS, JS, local uploads (dev only)
│
├── scripts/
│   ├── bootstrap_ec2.sh        Manual EC2 setup script
│   ├── start_app.sh            Start Gunicorn
│   ├── setup_env.sh            Create venv + install requirements
│   └── init_db.sh              Create tables + seed admin
│
├── deploy/
│   ├── user_data.sh            EC2 user-data (non-Terraform)
│   ├── systemd/filevault.service  systemd unit file
│   ├── nginx/filevault.conf    Nginx reverse-proxy config
│   └── terraform/              Complete Terraform infrastructure
│       ├── provider.tf
│       ├── variables.tf
│       ├── main.tf             Data sources, AMI lookup
│       ├── network.tf          Default VPC + subnets
│       ├── security.tf         ALB / app / RDS security groups
│       ├── s3.tf               Private S3 bucket
│       ├── iam.tf              EC2 role + least-privilege S3 policy
│       ├── rds.tf              PostgreSQL RDS instance
│       ├── alb.tf              ALB + target group + listener
│       ├── asg.tf              Launch template + ASG + scaling alarms
│       ├── outputs.tf
│       ├── userdata.tftpl      Bootstrap script (Terraform template)
│       └── terraform.tfvars.example
│
└── docs/
    ├── architecture.md         Diagrams + component explanations
    ├── deployment_guide.md     Step-by-step AWS deployment
    ├── demo_guide.md           Demo walkthrough script
    └── security_and_cost.md    Security controls + cost estimate
```

---

## Architecture

```
Browser → ALB → ASG (EC2 × 2) → Flask/Gunicorn
                                 ├── RDS PostgreSQL (metadata)
                                 └── S3 private bucket (files, IAM role)
```

See [docs/architecture.md](docs/architecture.md) for the full diagram and Mermaid source.

---

## Key Design Decisions

| Decision | Rationale |
|----------|-----------|
| Storage abstraction in `services/storage_service.py` | Route handlers never call boto3; switching S3↔local requires only an env var change |
| IAM role - no static keys on EC2 | boto3 uses instance metadata credential chain; zero credential rotation burden |
| S3 key: `uploads/{user_id}/{uuid}.ext` | Per-user logical isolation; enables future per-user lifecycle policies |
| ProxyFix middleware | ALB forwards `X-Forwarded-Proto` and `X-Forwarded-For`; without ProxyFix, Flask sees the wrong scheme and client IP |
| `/health` endpoint | ALB target group health check tests both app and DB reachability |
| Single `Config` base + `ProductionConfig` subclass | Shared defaults; production adds secure cookies and disables debug |
| IMDSv2 required in Launch Template | Prevents SSRF attacks from leaking instance credentials via metadata endpoint |

---

## Environment Variables

See [`.env.example`](.env.example) for the full reference.

| Variable | Required | Description |
|----------|----------|-------------|
| `SECRET_KEY` | Always | Flask session signing key |
| `DATABASE_URL` | Always | PostgreSQL connection string |
| `FLASK_ENV` | Always | `development` or `production` |
| `STORAGE_MODE` | Always | `local` or `s3` |
| `S3_BUCKET_NAME` | S3 mode | Bucket for uploads |
| `AWS_REGION` | S3 mode | Default: `ap-south-1` |
| `AWS_ACCESS_KEY_ID` | Local dev only | Not set on EC2 (uses IAM role) |
| `AWS_SECRET_ACCESS_KEY` | Local dev only | Not set on EC2 (uses IAM role) |
| `PROXY_FIX` | Production | Set `true` behind ALB |
| `ADMIN_EMAIL` | Seed | Created on first startup |

---

## Running Tests

```bash
python3 -c "
import sys
sys.path.insert(0, '.')
from app import create_app
from config import Config

class TestConfig(Config):
    TESTING = True
    SQLALCHEMY_DATABASE_URI = 'sqlite:///:memory:'
    SECRET_KEY = 'test'
    STORAGE_MODE = 'local'

app = create_app(TestConfig)
with app.test_client() as c:
    assert c.get('/health').status_code == 200
    assert c.get('/auth/login').status_code == 200
print('All smoke tests passed.')
"
```
