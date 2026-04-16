# FileVault - Security and Cost

---

## Security Implementation

### Authentication and Session Management

| Control | Implementation |
|---------|---------------|
| Password hashing | bcrypt with cost factor 12 via Flask-Bcrypt - plaintext never stored or logged |
| Login flow | `check_password_hash()` called on every login attempt - timing-safe comparison |
| Sessions | Flask-Login manages session cookies; `login_user()` / `logout_user()` |
| Session cookies (production) | `httponly=True`, `samesite=Lax`, `secure=True` - requires HTTPS connection |
| Remember-me | `REMEMBER_COOKIE_SECURE=True` in `ProductionConfig` |
| Account status | `is_active` flag - deactivated users cannot log in; admin can toggle via dashboard |

### Role-Based Access Control (RBAC)

Three enforcement layers on every protected route:

```python
# Layer 1 - unauthenticated users
@login_required          # → 302 redirect to /auth/login

# Layer 2 - authenticated non-admin users
@admin_required          # → abort(403)
def admin_only_route():
    ...

# Layer 3 - authenticated user accessing another user's resource
if record.user_id != current_user.id and not current_user.is_admin():
    abort(403)
```

All three layers must pass for a file download to succeed. Role assignment (`user` or `admin`) is stored in the database; `current_user.is_admin()` checks `self.role == "admin"`.

### File Upload Security

| Control | Where |
|---------|-------|
| Extension whitelist | `ALLOWED_EXTENSIONS = {"pdf", "png", "jpg", "jpeg", "gif"}` in `config.py` |
| MIME type whitelist | `ALLOWED_MIMETYPES` validated against `Content-Type` header - bypasses extension spoofing |
| Filename sanitisation | `werkzeug.utils.secure_filename()` strips path traversal sequences (`../`, absolute paths) |
| Stored filename | UUID-based - original filename never used on disk or in S3 |
| File size limit | `MAX_CONTENT_LENGTH = 16 * 1024 * 1024` (Flask); `client_max_body_size 16M` (Nginx) |
| S3 encryption | `ServerSideEncryption: AES256` on every `upload_fileobj` call |

### Network Security

```
Internet (TCP:80)
  ↓
ALB Security Group (alb-sg)
  ↓ TCP:80  (source: alb-sg only)
App Security Group (app-sg)
  ↓ TCP:5432  (source: app-sg only)
RDS Security Group (rds-sg)
```

- RDS `publicly_accessible = false` - no public endpoint exists
- EC2 instances accept HTTP only from the ALB security group; direct internet access to EC2 is not possible
- SSH (TCP:22) restricted to `allowed_ssh_cidr` variable - set to your IP with `/32`
- All outbound is allowed (required for package installation, S3 API, git clone)

### IAM Least-Privilege Policy

The EC2 IAM role policy (`deploy/terraform/iam.tf`) permits exactly:

```json
{
  "Statement": [
    {
      "Sid": "AllowObjectOperationsOnUploadsPrefix",
      "Effect": "Allow",
      "Action": [
        "s3:GetObject",
        "s3:PutObject",
        "s3:DeleteObject"
      ],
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

No other AWS actions are allowed: no EC2 Describe, no RDS access, no IAM changes, no CloudWatch put, no other S3 paths.

### IMDSv2 Enforcement

The Launch Template (`deploy/terraform/asg.tf`) sets `http_tokens = "required"`. IMDS requests must include a session token obtained via a prior `PUT` request. This closes the SSRF vector: a Server-Side Request Forgery attack against `http://169.254.169.254/latest/meta-data/iam/security-credentials/` fails because the attacker cannot supply the required session token.

### Credential Management

| Secret | Storage location | Access method |
|--------|-----------------|---------------|
| Flask `SECRET_KEY` | `/opt/filevault/.env` (chmod 600) | Environment variable |
| Database password | `/opt/filevault/.env` (chmod 600) | Environment variable |
| Admin password | `/opt/filevault/.env` (chmod 600, seed only) | Environment variable - used once at init |
| AWS credentials | **Not stored** - IAM role | boto3 IMDS credential chain |

The `.env` file is written by `userdata.tftpl` during bootstrap with `chmod 600` and owner `filevault`. It is never committed to source control.

### Production Cookie Configuration

Set in `ProductionConfig` (`config.py`):

```python
SESSION_COOKIE_SECURE   = True    # HTTPS only
SESSION_COOKIE_HTTPONLY = True    # JavaScript cannot read the cookie
SESSION_COOKIE_SAMESITE = "Lax"   # CSRF mitigation for cross-origin navigations
REMEMBER_COOKIE_SECURE  = True
```

### Nginx Security Headers

Set in `deploy/nginx/filevault.conf`:

```nginx
add_header X-Content-Type-Options  "nosniff";
add_header X-Frame-Options         "SAMEORIGIN";
add_header X-XSS-Protection        "1; mode=block";
add_header Referrer-Policy         "strict-origin-when-cross-origin";
```

---

## Known Security Gaps

| Gap | Severity | Remediation |
|-----|----------|-------------|
| No CSRF protection | High | Wire `Flask-WTF CSRFProtect` - package is already in `requirements.txt`; add `{% csrf_token %}` to all POST forms |
| HTTP only (no TLS) | High | Provision ACM certificate + add HTTPS listener in `alb.tf` (commented block already exists); redirect HTTP to HTTPS |
| No rate limiting on `/auth/login` | Medium | Add `Flask-Limiter` - 5 attempts per 15 minutes per IP; return 429 on breach |
| Secrets in user data | Medium | Migrate to AWS SSM Parameter Store; EC2 reads parameters at boot using IAM role |
| Single-AZ RDS | Medium | Set `multi_az = true` in `rds.tf` for automatic standby failover |
| No password complexity validation | Low | Add regex check in `auth.py` - require upper, lower, digit, special char |
| No audit log | Low | Add `AuditLog` model recording download/delete events with timestamp and IP |
| CORS allows all origins on S3 | Low | Restrict CORS `AllowedOrigins` to the ALB DNS name in `s3.tf` |
| No WAF | Low | Attach AWS WAF v2 to the ALB for SQL injection, XSS, and rate-rule protection |

---

## Cost Estimate

### Monthly Breakdown - ap-south-1, Demo Scale

| Resource | Configuration | Estimated Cost/Month |
|----------|--------------|---------------------|
| EC2 × 2 | t3.micro (2 vCPU, 1 GB), on-demand | ~$16 ($8 each) |
| Application Load Balancer | Per-hour + LCU charges | ~$18 |
| RDS PostgreSQL 15 | db.t3.micro, 20 GB gp2, single-AZ, on-demand | ~$15 |
| S3 storage | 10 GB + 100K requests | ~$0.30 |
| CloudWatch | 2 alarms + standard metrics | ~$0.20 |
| Data transfer out | 10 GB | ~$0.85 |
| **Monthly total** | | **~$50** |

### Free Tier Adjustment

Within the AWS 12-month free tier:
- EC2 t2.micro: 750 hr/month free (change `instance_type = "t2.micro"` in tfvars)
- RDS db.t2.micro: 750 hr/month free
- S3: 5 GB storage + 20K GET requests free

At free-tier scale: **~$18–$20/month** (ALB charges are not free-tier eligible).

### Cost Reduction Options

| Option | Monthly Saving |
|--------|---------------|
| Reduce desired capacity to 1 (`asg_desired_capacity = 1`) | −$8 |
| RDS Reserved Instance, 1-year, no upfront | ~50% off RDS cost (−$7) |
| Stop non-critical instances outside business hours | −$10 to −$12 |
| EC2 Spot instances via ASG mixed policy | −30–50% on EC2 |
| CloudFront distribution in front of ALB | Reduces ALB LCU charges; caches static assets at edge |
| S3 Intelligent-Tiering for old uploads | Minimal saving at demo scale; worthwhile at 1TB+ |

### Right-Sizing Notes

`t3.micro` provides 2 vCPUs and 1 GB of RAM. Gunicorn is configured for `2×CPU+1 = 5 workers`. Each worker handles one request at a time (sync worker class). At this configuration the instance saturates under ~50 concurrent uploads. For production traffic, consider `t3.small` (2 GB) or switch Gunicorn to `gevent` async workers to improve concurrency without changing instance size.

---

## Summary of Implemented Controls

| Category | Status |
|----------|--------|
| Password hashing (bcrypt) | Implemented |
| Session security (httponly, samesite, secure) | Implemented |
| RBAC (login_required, admin_required, ownership check) | Implemented |
| File type validation (extension + MIME) | Implemented |
| Filename sanitisation (werkzeug) | Implemented |
| S3 server-side encryption (AES256) | Implemented |
| S3 presigned URLs (time-limited download) | Implemented |
| IAM least-privilege policy | Implemented |
| IMDSv2 enforcement | Implemented |
| Security group isolation (3-tier) | Implemented |
| RDS not publicly accessible | Implemented |
| Secure cookies in production | Implemented |
| Nginx security headers | Implemented |
| CSRF protection | Not yet implemented |
| HTTPS / TLS | Not yet implemented |
| Rate limiting | Not yet implemented |
| WAF | Not yet implemented |
| Secrets Manager / SSM | Not yet implemented |
| Multi-AZ RDS | Not yet implemented |
