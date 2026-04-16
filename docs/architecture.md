# FileVault - Architecture

---

## Component Overview

FileVault is a three-tier web application deployed on AWS. The tiers map directly to the security group isolation model:

| Tier | Components | Access |
|------|-----------|--------|
| Edge | Application Load Balancer | Public (port 80 from 0.0.0.0/0) |
| Application | EC2 instances (ASG), Nginx, Gunicorn, Flask | Port 80 from ALB security group only |
| Data | RDS PostgreSQL, S3 | Port 5432 from app-sg; S3 via IAM role only |

---

## Infrastructure Diagram

```
                       ┌──────────────────────────────────────────────────────────┐
                       │                    AWS ap-south-1                        │
                       │                                                          │
  ┌──────────┐  :80    │  ┌────────────────────────────────────────────────────┐ │
  │  Browser │─────────┼─▶│         Application Load Balancer (alb-sg)         │ │
  └──────────┘         │  │         internet-facing · health: /health           │ │
                       │  └───────────────────┬────────────────────────────────┘ │
                       │                      │  :80  (alb-sg → app-sg only)     │
                       │  ┌───────────────────▼────────────────────────────────┐ │
                       │  │          Auto Scaling Group                         │ │
                       │  │          min=1  ·  desired=2  ·  max=3              │ │
                       │  │                                                      │ │
                       │  │   ┌─────────────────┐    ┌─────────────────┐        │ │
                       │  │   │  EC2 t3.micro   │    │  EC2 t3.micro   │        │ │
                       │  │   │  Nginx :80      │    │  Nginx :80      │        │ │
                       │  │   │  Gunicorn :8000 │    │  Gunicorn :8000 │        │ │
                       │  │   │  Flask app      │    │  Flask app      │        │ │
                       │  │   │  IAM role ──────┼────┼── S3 only       │        │ │
                       │  │   └─────────────────┘    └─────────────────┘        │ │
                       │  └────────────┬──────────────────────┬─────────────────┘ │
                       │               │ :5432                │ boto3/IAM          │
                       │    ┌──────────▼──────────┐   ┌───────▼──────────┐        │
                       │    │  RDS PostgreSQL 15   │   │  S3 Private Bucket│        │
                       │    │  db.t3.micro         │   │  AES256 encrypted │        │
                       │    │  rds-sg: app-sg only │   │  no public access │        │
                       │    │  publicly_accessible │   │  presigned URLs   │        │
                       │    │  = false             │   │  only             │        │
                       │    └──────────────────────┘   └───────────────────┘        │
                       │                                                          │
                       │  CloudWatch: CPU > 60% → scale out · CPU < 20% → scale in │
                       └──────────────────────────────────────────────────────────┘
```

### Mermaid Diagram

```mermaid
graph TD
    Browser["Browser / Client"]

    subgraph AWS["AWS ap-south-1"]
        ALB["Application Load Balancer\nInternet-facing, port 80\nalb-sg"]

        subgraph ASG["Auto Scaling Group  (min=1 / desired=2 / max=3)"]
            EC2_1["EC2 t3.micro - Instance 1\nNginx + Gunicorn + Flask\napp-sg"]
            EC2_2["EC2 t3.micro - Instance 2\nNginx + Gunicorn + Flask\napp-sg"]
        end

        RDS[("RDS PostgreSQL 15\ndb.t3.micro, 20 GB gp2\nFile metadata\nrds-sg, not public")]
        S3["S3 Private Bucket\nAES256 encrypted\nFile binaries\nIAM role access only"]
        IAM["IAM Instance Profile\ns3:GetObject / PutObject / DeleteObject\nuploads/* prefix only"]
        CW["CloudWatch\nCPU alarms + structured logs"]
    end

    Browser --> ALB
    ALB --> EC2_1
    ALB --> EC2_2
    EC2_1 --> RDS
    EC2_2 --> RDS
    EC2_1 -->|"boto3 via IMDSv2"| S3
    EC2_2 -->|"boto3 via IMDSv2"| S3
    IAM -.->|"attached via ASG"| EC2_1
    IAM -.->|"attached via ASG"| EC2_2
    EC2_1 -.->|"logs + metrics"| CW
    EC2_2 -.->|"logs + metrics"| CW
    CW -.->|"scale policies"| ASG
```

---

## Process Stack on Each EC2 Instance

```
systemd  (unit: /etc/systemd/system/filevault.service)
  User=filevault, Group=www-data
  EnvironmentFile=/opt/filevault/.env
  └── Gunicorn  (port 8000, 5 sync workers on t3.micro: 2×vCPU+1)
        preload_app=True  (memory-shared model code across workers)
        └── Flask application  (wsgi:application)

Nginx  (port 80)
  ├── location /static/  → serve from /opt/filevault/static/  (7-day cache)
  └── location /         → proxy_pass http://127.0.0.1:8000
        proxy_read_timeout 120s  (accommodate large file uploads)
        X-Forwarded-For, X-Forwarded-Proto, X-Real-IP forwarded to Flask
```

---

## Application Code Structure

```
app.py               Application factory: create_app(config_class=None)
                     Initialises extensions, registers blueprints, ProxyFix, /health
config.py            Config / DevelopmentConfig / ProductionConfig / get_config()
extensions.py        db (SQLAlchemy), bcrypt (Bcrypt), login_manager (LoginManager)
wsgi.py              WSGI entry point: application = create_app()
gunicorn_config.py   bind, workers, timeout, keepalive, preload_app, logging

models/
  user.py            User model - bcrypt helpers, role check, file_count property
  uploaded_file.py   UploadedFile model - soft delete, display helpers, to_dict()

controllers/
  auth.py            /auth  - register, login, logout
  user.py            /user  - dashboard, files, upload, download, delete, profile
  admin.py           /admin - dashboard, users, user detail, files, toggle_active

services/
  storage_service.py upload_file() / generate_presigned_url() / delete_file()
                     boto3 client factory - uses IAM role when no explicit keys set
```

---

## Request Lifecycle

### Authentication

```
1.  POST /auth/login
2.  Nginx receives on :80, proxy_pass to Gunicorn :8000
3.  Flask auth controller extracts email + password from form
4.  SQLAlchemy: SELECT * FROM users WHERE email = :email AND is_active = true
5.  bcrypt.check_password_hash(user.password_hash, submitted_password)
6.  Flask-Login: login_user(user, remember=remember)
7.  Flask sets session cookie (httponly, samesite=Lax, secure=True in production)
8.  302 redirect - admin → /admin/dashboard, user → /user/dashboard
```

### File Upload

```
1.  POST /user/upload  (multipart/form-data, max 16 MB)
2.  Flask: filename.rsplit('.', 1)[-1].lower() in ALLOWED_EXTENSIONS
3.  Flask: request.content_type checked against ALLOWED_MIMETYPES
4.  werkzeug.utils.secure_filename(original_filename)
5.  storage_service.upload_file(file_obj, safe_name, content_type, user_id)
      s3_key = f"uploads/{user_id}/{uuid4()}.{ext}"
      boto3.client('s3').upload_fileobj(
          file_obj, bucket, s3_key,
          ExtraArgs={'ContentType': content_type, 'ServerSideEncryption': 'AES256'}
      )
6.  INSERT INTO uploaded_files (user_id, s3_key, file_url, file_size, ...)
7.  Commit to RDS
8.  302 redirect to dashboard
```

### File Download

```
1.  GET /user/file/<id>/download
2.  SELECT * FROM uploaded_files WHERE id=:id AND is_deleted=false
3.  Ownership check: file.user_id == current_user.id OR current_user.is_admin()
    Failure → abort(403)
4.  storage_service.generate_presigned_url(s3_key, expiration=3600)
      boto3.generate_presigned_url('get_object', Params={...}, ExpiresIn=3600)
5.  302 redirect to presigned URL
6.  Browser downloads directly from S3 - no application tier bandwidth used
```

---

## Security Group Rules

| Group | Direction | Protocol | Port | Source / Destination |
|-------|-----------|----------|------|---------------------|
| alb-sg | Inbound | TCP | 80 | 0.0.0.0/0 |
| alb-sg | Outbound | All | All | 0.0.0.0/0 |
| app-sg | Inbound | TCP | 80 | alb-sg |
| app-sg | Inbound | TCP | 22 | allowed_ssh_cidr |
| app-sg | Outbound | All | All | 0.0.0.0/0 |
| rds-sg | Inbound | TCP | 5432 | app-sg |
| rds-sg | Outbound | All | All | 0.0.0.0/0 |

RDS has `publicly_accessible = false` - the security group is a second layer of protection, not the only one.

---

## IAM Credential Flow (No Static Keys)

```
EC2 Instance Metadata Service (IMDSv2 required, http_tokens=required)
  │
  └── PUT http://169.254.169.254/latest/api/token
        → session token (TTL 6h)
        → GET .../iam/security-credentials/<role-name>
              → temporary AccessKeyId / SecretAccessKey / Token
                  (auto-refreshed by boto3 before expiry)

storage_service._s3_client():
    kwargs = {"region_name": "ap-south-1"}
    if AWS_ACCESS_KEY_ID and AWS_SECRET_ACCESS_KEY:   ← local dev only
        kwargs["aws_access_key_id"] = ...
        kwargs["aws_secret_access_key"] = ...
    return boto3.client("s3", **kwargs)               ← uses IMDS in production
```

---

## Database Schema

```sql
CREATE TABLE users (
    id            SERIAL PRIMARY KEY,
    username      VARCHAR(80)  UNIQUE NOT NULL,
    email         VARCHAR(120) UNIQUE NOT NULL,
    password_hash VARCHAR(255) NOT NULL,
    role          VARCHAR(20)  DEFAULT 'user',    -- 'user' | 'admin'
    is_active     BOOLEAN      DEFAULT TRUE,
    created_at    TIMESTAMP,
    updated_at    TIMESTAMP
);

CREATE TABLE uploaded_files (
    id                SERIAL PRIMARY KEY,
    user_id           INTEGER REFERENCES users(id) ON DELETE CASCADE,
    original_filename VARCHAR(255),
    stored_filename   VARCHAR(255),
    s3_key            VARCHAR(512),               -- NULL for local storage
    file_url          TEXT,
    file_type         VARCHAR(20),                -- 'pdf' | 'image'
    content_type      VARCHAR(100),
    file_size         INTEGER,
    uploaded_at       TIMESTAMP,
    is_deleted        BOOLEAN DEFAULT FALSE        -- soft delete
);
```

---

## S3 Key Structure

```
s3://BUCKET_NAME/
  uploads/
    1/                           ← user_id = 1
      3f2504e0-4f89-11d3.pdf     ← UUID-based - original name never used
      a87ff679-a2f3-451a.jpg
    2/                           ← user_id = 2
      c4ca4238-a0b9-2382.png
```

The `original_filename` column in `uploaded_files` preserves the display name. The S3 key is UUID-only - filename collisions and path traversal attacks are structurally impossible.

---

## Monitoring

| Signal | Source | Consumer |
|--------|--------|----------|
| HTTP health | `GET /health` every 15s | ALB target group |
| CPU utilization | CloudWatch EC2 namespace | Scale-out / scale-in alarms |
| Application logs | stdout → journald | CloudWatch Agent → CloudWatch Logs |
| Systemd events | journald | `journalctl -u filevault` on instance |
