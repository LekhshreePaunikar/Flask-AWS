# FileVault - Demo Guide

---

## What This Demo Covers

| Capability | What to Show |
|-----------|-------------|
| Authentication | Registration, login, session cookie, logout |
| RBAC | Admin vs user role - different dashboards and access rights |
| File upload | PDF and image upload with validation, 16 MB limit |
| S3 presigned URLs | Time-limited download link from S3 |
| Ownership enforcement | User A cannot access User B's files |
| Admin dashboard | Global view of users, files, search and filter |
| Health endpoint | ALB health check passing |
| Auto Scaling | CPU-based scale-out (optional, stress test) |
| IAM - no static keys | EC2 has no AWS credentials in `.env` |

---

## Before You Start

Verify the application is healthy:

```bash
curl http://<ALB_DNS>/health
# Expected: {"status":"healthy","timestamp":"...","env":"production"}
```

Both ALB target instances should be in "healthy" state in the AWS Console under EC2 → Load Balancers → Target Groups.

---

## Step-by-Step Demo Script

### 1. Show the Architecture Diagram

Open `docs/architecture.md` or render the Mermaid diagram at mermaid.live.

Point out:
- ALB as the single public entry point
- Two EC2 instances behind it (ASG handles scaling)
- EC2 accesses S3 via IAM role - no credentials stored anywhere
- RDS has no public endpoint - reachable only from app-sg

---

### 2. Open the Application

```
URL: http://<ALB_DNS_NAME>
```

The root URL redirects to `/auth/login`. Unauthenticated access to all protected routes is blocked by `@login_required`.

---

### 3. Register a Regular User

- Click "Create one" on the login page
- Fill in: `user1@demo.com` / `DemoPass123!` / username `user1`
- Submit - lands on the User Dashboard

Explain: passwords are stored as bcrypt hashes (cost factor 12). The `users` table has no plaintext password column.

---

### 4. Upload Files as user1

From the User Dashboard:
- Click "Upload File" (or drag-and-drop area)
- Upload a PDF (any file ≤ 16 MB)
- Upload a JPG or PNG image
- Both appear in "Recent Uploads" with filename, type, size, timestamp

Explain:
- The binary is stored in S3 under key `uploads/1/<uuid>.pdf`
- Only metadata (filename, type, size, s3_key) is written to RDS
- Attempting to upload an `.exe` or `.html` file returns an error - extension and MIME type are both validated

---

### 5. Download a File

- Click the download button on any uploaded file
- Observe: the browser navigates to a URL starting with `https://s3.ap-south-1.amazonaws.com/...&X-Amz-Signature=...`

Explain:
- Flask generates a presigned URL (1-hour TTL) and returns a 302 redirect
- The browser downloads directly from S3 - no file data passes through the EC2 instance
- Copy the presigned URL; open it in incognito after 1 hour to demonstrate the 403 expiry

---

### 6. Demonstrate Ownership Enforcement

- Note the file ID from the download URL: `/user/file/3/download`
- Log out
- Register `user2@demo.com` / `DemoPass123!`
- Manually navigate to `/user/file/3/download`
- Result: **403 Forbidden** - user2 cannot access user1's file

This check is in `controllers/user.py`:
```python
if record.user_id != current_user.id and not current_user.is_admin():
    abort(403)
```

---

### 7. Admin Dashboard

- Log out
- Log in as admin: credentials from `terraform.tfvars` (`admin_email` / `admin_password`)
- Redirected to Admin Dashboard (role-based redirect on login)

Show each section:

**Dashboard stats:**
- Total users, total uploaded files, total admin accounts

**Users list (`/admin/users`):**
- Search bar filters by email or username in real time
- Each row shows registration date, role, file count, active status
- Click "Toggle Active" to deactivate a user (they cannot log in while inactive)

**Files list (`/admin/files`):**
- Filter by file type (PDF / image) or by user
- Shows S3 key column: `uploads/1/a1b2c3d4.pdf` - note the per-user prefix

**User detail (`/admin/user/<id>`):**
- All files uploaded by one user with full metadata
- S3 keys visible for audit purposes

---

### 8. Show S3 Key Structure

In the admin files list, the "S3 Key" column shows:

```
uploads/1/a1b2c3d4-e5f6-7890-abcd-1234.pdf
```

The user_id prefix (`1/`) provides per-user namespace isolation in S3. Future lifecycle policies can be scoped to individual users by adding an `s3:prefix` condition.

---

### 9. Verify the Health Endpoint

```bash
curl http://<ALB_DNS>/health
```

```json
{"status": "healthy", "timestamp": "2026-04-15T10:30:00Z", "env": "production"}
```

The endpoint runs `SELECT 1` against RDS. If the database is unreachable:
```json
{"status": "unhealthy", "reason": "database_unreachable"}
```
...the ALB marks the instance as unhealthy and stops routing traffic to it.

To demonstrate: stop the filevault service on one instance:
```bash
sudo systemctl stop filevault
```
The ALB deregisters that instance after 2 failed health checks (30 seconds). Restart with `sudo systemctl start filevault`.

---

### 10. Show IAM - No Static Credentials

SSH into a running instance:

```bash
ssh -i ~/.ssh/filevault-key.pem ubuntu@<INSTANCE_IP>

# Show .env - no AWS keys present
cat /opt/filevault/.env | grep AWS_ACCESS

# Output: empty - no line

# Show boto3 uses the IAM role instead
/opt/filevault/venv/bin/python3 -c "
import boto3, json
client = boto3.client('sts', region_name='ap-south-1')
identity = client.get_caller_identity()
print(json.dumps(identity, indent=2))
"
```

The output shows the IAM role ARN (not a user ARN), proving credentials come from the instance metadata service.

---

### 11. Auto Scaling Demo (Optional - ~5 minutes)

```bash
# SSH into an instance
sudo apt-get install -y stress

# Pin CPU at 100% for 3 minutes
stress --cpu 2 --timeout 180 &

# In another terminal, watch CloudWatch
aws cloudwatch get-metric-statistics \
  --namespace AWS/EC2 \
  --metric-name CPUUtilization \
  --period 60 \
  --statistics Average \
  --start-time $(date -u -v-5M +%FT%TZ) \
  --end-time $(date -u +%FT%TZ) \
  --region ap-south-1
```

Watch in AWS Console: EC2 → Auto Scaling Groups → `filevault-prod-asg` → Activity.

After ~2 minutes (2 × 60s above 60%), a third instance launches. The scale-in alarm fires after the load drops below 20% for 15 minutes (3 × 300s).

---

## Resetting Demo State

To clear uploaded files between demos without destroying infrastructure:

```bash
# Empty the uploads prefix in S3
aws s3 rm s3://<YOUR_BUCKET>/uploads/ --recursive --region ap-south-1

# Remove demo users and files from RDS (keeps admin account)
psql $DATABASE_URL -c "
  DELETE FROM uploaded_files;
  DELETE FROM users WHERE role != 'admin';
"
```
