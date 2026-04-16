# FileVault - Project Report

**Course / Submission:** Cloud Infrastructure & Application Deployment  
**Project Name:** FileVault - Secure File Management System  
**Stack:** Flask · PostgreSQL (RDS) · AWS S3 · EC2 · ALB · ASG · Terraform

---

## 1. Project Overview

FileVault is a production-grade, cloud-native web application that provides secure file storage and retrieval with role-based access control. Users can register, authenticate, upload files (PDF and common image formats), and retrieve them on demand. Administrators can inspect all users and files through a dedicated management dashboard.

The application is built on Flask with a clear separation between authentication, file management, administration, and storage concerns. All binary file data is stored in a private AWS S3 bucket; file metadata (owner, type, size, upload timestamp, S3 key) is persisted in PostgreSQL. This split keeps the relational database lean and allows files to be served directly via time-limited S3 presigned URLs without routing traffic back through the application tier.

**Key features:**

- Session-based authentication with bcrypt-hashed passwords  
- Role-based access control (RBAC): `user` and `admin` roles  
- File upload with extension and MIME type validation, 16 MB limit  
- S3 object storage with AES256 server-side encryption and presigned URL delivery  
- Per-user S3 key namespace: `uploads/{user_id}/{uuid}.ext`  
- Admin dashboard: user management, global file inspection, search and filter  
- AWS-native deployment: ALB, Auto Scaling Group, RDS PostgreSQL 15, private S3  
- Full Terraform infrastructure-as-code for repeatable deployments  
- `/health` endpoint for ALB target group health checks (tests app and database)

---

## 2. Architecture Diagram

### Textual Overview

```
Internet
    |
    v
[ Application Load Balancer ]  (public, port 80)
    |                |
    v                v
[ EC2 Instance 1 ] [ EC2 Instance 2 ]   (Auto Scaling Group, min=1 / desired=2 / max=3)
  Nginx → Gunicorn → Flask App
    |         |
    v         v
[ RDS PostgreSQL ]   [ S3 Private Bucket ]
  (metadata)           (file binaries)
```

### Mermaid Diagram

```mermaid
graph TD
    Browser["Browser / Client"]
    ALB["Application Load Balancer\n(Internet-facing, port 80)"]
    EC2_1["EC2 Instance 1\nNginx + Gunicorn + Flask"]
    EC2_2["EC2 Instance 2\nNginx + Gunicorn + Flask"]
    RDS["RDS PostgreSQL 15\n(Private, port 5432)"]
    S3["S3 Private Bucket\n(AES256 encrypted)"]
    CW["CloudWatch\n(CPU alarms, logging)"]

    Browser --> ALB
    ALB --> EC2_1
    ALB --> EC2_2
    EC2_1 --> RDS
    EC2_2 --> RDS
    EC2_1 -->|"boto3 via IAM role"| S3
    EC2_2 -->|"boto3 via IAM role"| S3
    EC2_1 -.->|"metrics + logs"| CW
    EC2_2 -.->|"metrics + logs"| CW
    CW -.->|"scale-out / scale-in"| ALB
```

### Request Flow

**Page request:**  
Browser → ALB (HTTP:80) → EC2 app security group (HTTP:80) → Nginx (port 80) → Gunicorn (port 8000) → Flask route handler → SQLAlchemy → RDS (TCP:5432) → Jinja2 rendered HTML → response chain reversed.

**File upload:**  
Multipart POST → Flask validates extension and MIME type → `storage_service.upload_file()` → boto3 `put_object` to S3 with `ServerSideEncryption: AES256` → S3 key + URL stored in `uploaded_files` table.

**File download:**  
Flask ownership check (user_id match or admin role) → `storage_service.generate_presigned_url()` → 302 redirect to 1-hour presigned S3 URL → browser downloads directly from S3.

---

## 3. Architecture Explanation

### Application Load Balancer

The ALB is the single public entry point. It distributes traffic across all healthy EC2 instances in the ASG, drains connections before deregistering an instance (30-second delay), and performs active health checks against `/health` every 15 seconds. This insulates clients from individual instance failures and allows rolling deployments without downtime.

### Auto Scaling Group

The ASG maintains two EC2 instances at baseline and scales to a maximum of three when CPU load is sustained above 60%. The minimum of one instance ensures the application remains reachable even during scale-in. Instance launches use a Launch Template that injects the bootstrap script at first boot, eliminating manual configuration. Rolling instance refreshes guarantee at least 50% of capacity is healthy during updates.

### S3 for File Storage

Storing binary objects in S3 separates application state from compute. EC2 instances are stateless - any instance can handle any request because no files live on the instance disk. S3's durability (eleven 9s) and built-in encryption exceed what a local disk approach could offer. Presigned URLs offload download bandwidth entirely from the application tier; the browser fetches directly from S3 after receiving a 302 redirect.

### RDS PostgreSQL

File metadata (owner, original filename, content type, size, S3 key, upload timestamp) is relational data with foreign key relationships to users. PostgreSQL provides ACID guarantees for user sessions and file records. The application connects through SQLAlchemy's connection pool (`pool_pre_ping`, `pool_recycle=300`) to tolerate RDS idle-connection drops. Keeping binaries in S3 and metadata in RDS keeps table sizes manageable and query performance predictable.

### Separation of Concerns

| Layer | Responsibility |
|-------|---------------|
| Nginx | TLS termination (future), static asset serving, reverse proxy to Gunicorn |
| Gunicorn | WSGI server, process management, worker concurrency |
| Flask controllers | HTTP routing, input validation, authentication enforcement, response rendering |
| Storage service | S3 / local abstraction - route handlers never import boto3 directly |
| SQLAlchemy models | Schema definition, relationship management, password hashing helpers |
| Terraform | All AWS resource provisioning - no manual console steps required |

---

## 4. Deployment Steps (High-Level)

### Phase A: Prepare

1. Push the project repository to GitHub - the EC2 bootstrap script clones it directly.
2. Run `aws configure` to set credentials and default region (`ap-south-1`).
3. Create an EC2 key pair (`aws ec2 create-key-pair`) for SSH access; store the `.pem` file at `~/.ssh/`.

### Phase B: Configure Terraform

Copy `deploy/terraform/terraform.tfvars.example` to `terraform.tfvars` and fill in:
- `git_repo_url` - your GitHub repository
- `flask_secret_key` - generate with `python -c "import secrets; print(secrets.token_hex(32))"`
- `db_password` - a strong random string
- `admin_email`, `admin_password` - initial superuser credentials
- `s3_bucket_name` - globally unique (append your AWS account ID)
- `allowed_ssh_cidr` - your IP address with `/32`

### Phase C: Provision Infrastructure

```
cd deploy/terraform
terraform init
terraform plan   # review what will be created
terraform apply  # ~8–10 minutes
```

Terraform creates: S3 bucket, IAM role + instance profile, RDS instance, ALB + target group + listener, Launch Template, Auto Scaling Group, two CloudWatch CPU alarms.

### Phase D: EC2 Bootstrap (Automatic)

Each EC2 instance runs `userdata.tftpl` on first boot. This script:
- Installs Python 3.11, Nginx, Git, libpq-dev, Amazon CloudWatch Agent
- Creates the `filevault` system user
- Clones the application repository to `/opt/filevault`
- Creates a Python virtual environment and installs `requirements.txt`
- Writes `/opt/filevault/.env` (chmod 600) with the Terraform-injected secrets
- Copies the Nginx config and systemd service file
- Waits for the RDS endpoint to become reachable (retries for ~3 minutes)
- Runs `init_db.sh` to create tables and seed the admin account
- Starts and enables the `filevault` systemd service

### Phase E: Verify

```bash
curl http://<ALB_DNS>/health
# Expected: {"status":"healthy","timestamp":"...","env":"production"}
```

Once both instances pass health checks, the ALB begins routing traffic. The application URL is the `alb_dns_name` output printed by `terraform apply`.

---

## 5. IAM and Security Design

### IAM Least-Privilege Policy

The EC2 instances are assigned an IAM instance profile. The attached policy grants exactly:

```json
{
  "Statement": [
    {
      "Sid": "AllowObjectOperationsOnUploadsPrefix",
      "Effect": "Allow",
      "Action": ["s3:GetObject", "s3:PutObject", "s3:DeleteObject"],
      "Resource": "arn:aws:s3:::BUCKET/uploads/*"
    },
    {
      "Sid": "AllowListBucketOnUploadsPrefix",
      "Effect": "Allow",
      "Action": "s3:ListBucket",
      "Resource": "arn:aws:s3:::BUCKET",
      "Condition": {
        "StringLike": { "s3:prefix": "uploads/*" }
      }
    }
  ]
}
```

No other AWS API calls are permitted. The policy cannot describe EC2 instances, access RDS directly, create IAM entities, or read other S3 paths. The storage service (`services/storage_service.py`) creates the boto3 client using only the region - it passes no static credentials, relying on the boto3 default credential chain which picks up the instance profile via IMDSv2.

### IMDSv2 Enforcement

The Launch Template sets `http_tokens = "required"`. Any request to the EC2 Instance Metadata Service must include a session token obtained by a `PUT` request. This prevents Server-Side Request Forgery (SSRF) attacks from using `http://169.254.169.254` to steal instance credentials.

### Security Group Model

| Security Group | Inbound |
|---------------|---------|
| `alb-sg` | TCP:80 from 0.0.0.0/0 |
| `app-sg` | TCP:80 from `alb-sg` only; TCP:22 from `allowed_ssh_cidr` only |
| `rds-sg` | TCP:5432 from `app-sg` only |

RDS has `publicly_accessible = false` - no public endpoint exists even if the security group were misconfigured. EC2 instances accept HTTP only from the ALB, never from the internet directly.

### Application-Level Security

| Control | Implementation |
|---------|---------------|
| Password storage | bcrypt with cost factor 12 - `check_password_hash()` on every login |
| Session cookies | `httponly=True`, `samesite=Lax`, `secure=True` in production |
| File type validation | Extension whitelist (`ALLOWED_EXTENSIONS`) + MIME type whitelist (`ALLOWED_MIMETYPES`) checked before any S3 write |
| Filename sanitisation | `werkzeug.utils.secure_filename()` on every upload; stored filename is a UUID - original name never touches disk |
| Ownership enforcement | `file.user_id != current_user.id and not current_user.is_admin()` → `abort(403)` on download and delete |
| Admin access | `@admin_required` decorator on all admin blueprint routes; any non-admin role → 403 |
| ProxyFix middleware | Enabled in `ProductionConfig`; reads `X-Forwarded-For` and `X-Forwarded-Proto` from ALB so Flask sees the real client IP and scheme |

### Known Gaps (Documented, Not Yet Implemented)

| Gap | Severity | Recommended Fix |
|-----|----------|-----------------|
| CSRF protection | High | Wire `Flask-WTF CSRFProtect` (package already in requirements.txt) |
| HTTPS / TLS | High | Add ACM certificate and an HTTPS listener on the ALB (commented block in `alb.tf`) |
| Rate limiting on `/auth/login` | Medium | Add `Flask-Limiter` (5 attempts / 15 min per IP) |
| Secrets management | Medium | Replace `.env` with AWS SSM Parameter Store reads; remove secrets from user data |
| Email verification | Medium | Add email confirmation flow on registration |
| Audit logging | Low | Add `AuditLog` model recording download and delete events with IP address |

---

## 6. Auto Scaling Strategy

### Configuration

| Parameter | Value |
|-----------|-------|
| Minimum instances | 1 |
| Desired instances | 2 |
| Maximum instances | 3 |
| Scale-out trigger | CPU > 60% for 2 consecutive 60-second periods |
| Scale-in trigger | CPU < 20% for 3 consecutive 300-second periods |
| Scale increment | +1 / -1 instance per alarm transition |

### Rationale

**Minimum of 1** keeps the application reachable during off-peak hours without paying for two idle instances. **Desired of 2** provides baseline redundancy - if one instance fails a health check, the other continues serving traffic while a replacement boots. **Maximum of 3** caps unexpected cost from a traffic spike or runaway process.

**CPU as the scaling metric** is appropriate for this workload: the primary compute cost is bcrypt password hashing (CPU-bound) and Gunicorn worker contention under concurrent uploads. A CPU threshold of 60% triggers scale-out early enough that new instances are warm before saturation. The scale-in threshold (20%) and longer evaluation period (15 minutes total) prevent thrashing - the application must sustain low load for an extended window before reducing capacity.

**Instance warmup of 120 seconds** accounts for the time between a new instance joining the ASG and it being ready to serve requests (systemd service start, first database connection). This prevents a newly launched instance from being counted in the ASG's load calculations before it is fully functional.

---

## 7. Cost Estimation

### Monthly Breakdown (ap-south-1, demo workload)

| Resource | Configuration | Est. Cost/Month |
|----------|--------------|-----------------|
| EC2 × 2 | t3.micro (2 vCPU, 1 GB), on-demand | ~$16 ($8 each) |
| Application Load Balancer | Per-hour charge + LCU | ~$18 |
| RDS PostgreSQL 15 | db.t3.micro, 20 GB gp2, single-AZ, on-demand | ~$15 |
| S3 | 10 GB storage + 100K requests | ~$0.30 |
| CloudWatch | 2 alarms + standard metrics | ~$0.20 |
| Data transfer (out) | 10 GB | ~$0.85 |
| **Estimated total** | | **~$50/month** |

### Free Tier Adjustment

Within the AWS 12-month free tier: EC2 t2.micro (750 hr/month free) and RDS db.t2.micro (750 hr/month free) bring the monthly cost to approximately **$18–$20** (ALB charges still apply and are not free-tier eligible).

### Cost Reduction Options

| Measure | Monthly Saving |
|---------|---------------|
| Set `asg_desired_capacity = 1` (single instance) | −$8 |
| RDS Reserved Instance, 1-year, no upfront | ~50% off RDS (−$7) |
| Stop non-critical instances outside business hours | −$10 to −$12 |
| Switch from on-demand to Spot instances (ASG mixed policy) | −30–50% on EC2 |
| CloudFront in front of ALB (fewer ALB LCUs) | −$2–$5 |

---

## 8. Design Decisions and Tradeoffs

| Decision | Choice | Rationale |
|----------|--------|-----------|
| Web framework | Flask | Lightweight, explicit, minimal magic. Appropriate for a service with a bounded feature set. Django would add ORM conventions and admin scaffolding that conflict with custom RBAC requirements. |
| Storage abstraction | `storage_service.py` | Controllers never import boto3. Swapping S3 for local storage (dev) or a different provider requires only an environment variable change. |
| Binary storage | S3 | EC2 instances remain stateless - any instance can serve any request. S3 provides 11 9s durability at minimal cost. Local disk storage would make instances stateful and break auto-scaling. |
| Metadata storage | RDS PostgreSQL | Relational integrity for user → file ownership is enforced at the database level. Foreign key constraints prevent orphaned file records. |
| Auth credentials on EC2 | IAM instance profile | boto3's default credential chain reads from the instance metadata service. No credentials appear in environment variables, user data, or source code. Rotation is automatic. |
| ALB vs. direct EC2 | ALB | Health checks, connection draining, and sticky sessions require a load balancer. Direct EC2 exposure with an Elastic IP would preclude auto-scaling. |
| VPC strategy | Default VPC | Avoids NAT Gateway cost ($32+/month). Acceptable for a demo; production should use a custom VPC with private subnets and a NAT Gateway for defence in depth. |
| Config management | `DevelopmentConfig` / `ProductionConfig` | A single `FLASK_ENV` variable selects the appropriate class. Production adds secure cookies, disables debug, and enforces a real `SECRET_KEY`. The base `Config` class holds safe defaults shared by both environments. |
| SQLite compatibility | Kept | Base `Config` omits `pool_size` / `max_overflow` (SQLite-incompatible). These are added only in `ProductionConfig`. This allows the test suite to run with an in-memory SQLite database. |

---

## 9. Security Considerations

### Implemented Protections

**Identity and session management:** Passwords are stored as bcrypt hashes with cost factor 12 - brute-force attacks are computationally expensive. Flask-Login manages sessions; session cookies carry `httponly`, `samesite=Lax`, and (in production) `secure` flags to resist XSS and CSRF.

**Access control:** Two decorator layers enforce access. `@login_required` redirects unauthenticated requests to the login page. `@admin_required` returns 403 to authenticated non-admins. Within user routes, an ownership check (`file.user_id != current_user.id`) prevents horizontal privilege escalation between regular users.

**File handling:** The allowed extension set (`pdf`, `png`, `jpg`, `jpeg`, `gif`) is validated alongside the MIME type from the `Content-Type` header. `werkzeug.utils.secure_filename()` strips path traversal characters from the original filename. The stored filename on disk and in S3 is always a UUID - the original name is recorded in the database only for display.

**Network isolation:** The RDS instance has no public endpoint. EC2 instances accept inbound connections on port 80 only from the ALB security group. The security group configuration is enforced by Terraform and is not modifiable through the application.

**Credential management:** No AWS access keys appear in the application source, `.env` template, or EC2 user data. The IAM role policy is scoped to `s3:GetObject`, `s3:PutObject`, and `s3:DeleteObject` on the `uploads/*` prefix only.

### Recommended Additions for Production

| Control | Impact |
|---------|--------|
| HTTPS via ACM + ALB HTTPS listener | Encrypts all traffic in transit; prevents credential interception on the wire |
| AWS WAF on ALB | Rate limiting, SQL injection and XSS filtering at the edge before traffic reaches EC2 |
| Flask-WTF CSRF tokens | Prevents cross-site request forgery on all state-changing POST routes |
| AWS SSM Parameter Store | Removes secrets from user data and `.env` files; supports rotation without re-deploying |
| Multi-AZ RDS | Automatic standby failover; reduces RTO from minutes to seconds |
| VPC with private subnets | EC2 instances unreachable from the internet even without security groups |
| S3 versioning | Recovers from accidental overwrites or corrupted uploads |

---

## 10. Conclusion

FileVault demonstrates a production-minded approach to cloud application development: the application code is environment-agnostic (STORAGE_MODE, FLASK_ENV), the infrastructure is fully codified in Terraform, and the security model applies defence-in-depth from the network layer (security groups, private RDS) through the application layer (RBAC, ownership checks) to the storage layer (AES256 encryption, IAM least-privilege policy).

The architecture makes deliberate tradeoffs for a demo context - single-AZ RDS, HTTP-only ALB, default VPC - and documents each gap with a concrete remediation path. Promoting this deployment to production requires: enabling HTTPS via ACM, adding CSRF protection, migrating secrets to SSM Parameter Store, and enabling multi-AZ on RDS. None of these changes require modifying the application code; they are infrastructure and configuration concerns.

The project is structured so that a developer can clone the repository, fill in `terraform.tfvars`, run `terraform apply`, and have a fully functional, auto-scaling, load-balanced application running in AWS in under fifteen minutes.

---

*Generated from actual implementation - `app.py`, `config.py`, `services/storage_service.py`, `deploy/terraform/`, `deploy/systemd/`, `deploy/nginx/`.*
