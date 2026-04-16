# FileVault - AWS Deployment Guide

---

## Prerequisites

| Tool | Minimum Version | Purpose |
|------|----------------|---------|
| Terraform | 1.6 | Infrastructure provisioning |
| AWS CLI v2 | 2.15 | AWS authentication, key pair creation |
| Python | 3.11 | Local development and test runner |
| Git | any | Push source to GitHub before deploying |

---

## Step 1 - AWS CLI Authentication

```bash
aws configure
# AWS Access Key ID:      <your IAM user key>
# AWS Secret Access Key:  <your IAM user secret>
# Default region:         ap-south-1
# Output format:          json

# Verify identity
aws sts get-caller-identity
```

The IAM user running Terraform needs permissions to create EC2, RDS, S3, IAM, ALB, ASG, and CloudWatch resources.

---

## Step 2 - Push Code to GitHub

The EC2 bootstrap script (`userdata.tftpl`) clones the repository on first boot. The repository must be accessible before running `terraform apply`.

```bash
cd /path/to/TEST_PROJET
git init
git add .
git commit -m "Initial FileVault commit"
git remote add origin https://github.com/YOUR_USERNAME/filevault.git
git push -u origin main
```

---

## Step 3 - Create an EC2 Key Pair (Recommended)

```bash
aws ec2 create-key-pair \
  --region ap-south-1 \
  --key-name filevault-key \
  --query "KeyMaterial" \
  --output text > ~/.ssh/filevault-key.pem

chmod 400 ~/.ssh/filevault-key.pem
```

Without a key pair, you cannot SSH into instances. Set `key_pair_name = ""` in tfvars to skip SSH entirely.

---

## Step 4 - Configure Terraform Variables

```bash
cd deploy/terraform
cp terraform.tfvars.example terraform.tfvars
```

Edit `terraform.tfvars`:

```hcl
project_name     = "filevault"
environment      = "prod"
aws_region       = "ap-south-1"

# Restrict SSH to your IP address
allowed_ssh_cidr = "YOUR_IP/32"

instance_type    = "t3.micro"
key_pair_name    = "filevault-key"

# Your GitHub repository URL
git_repo_url  = "https://github.com/YOUR_USERNAME/filevault.git"
git_branch    = "main"

# Generate: python -c "import secrets; print(secrets.token_hex(32))"
flask_secret_key = "64_hex_chars_here"

admin_email    = "admin@yourdomain.com"
admin_password = "StrongAdminPass123!"
admin_username = "admin"

db_instance_class = "db.t3.micro"
db_name           = "filevault"
db_username       = "filevault"
db_password       = "StrongDBPass123!"

# Must be globally unique - append your AWS account ID or random suffix
s3_bucket_name = "filevault-uploads-prod-123456789012"
```

**Critical:** `flask_secret_key` and `db_password` must never be committed to source control. `terraform.tfvars` is listed in `.gitignore`.

---

## Step 5 - Deploy with Terraform

```bash
cd deploy/terraform

# Download the AWS provider plugin
terraform init

# Preview all resources to be created
terraform plan

# Deploy (~8–12 minutes)
terraform apply
```

Resources created in order:

1. S3 bucket (private, AES256 encrypted)
2. IAM role, policy, instance profile (least-privilege S3 access)
3. Security groups: alb-sg, app-sg, rds-sg
4. RDS PostgreSQL 15 (db.t3.micro, 20 GB, single-AZ)
5. Application Load Balancer, target group, HTTP listener
6. Launch Template (Ubuntu 22.04, IMDSv2 required, encrypted gp3 EBS)
7. Auto Scaling Group (min=1, desired=2, max=3)
8. CloudWatch alarms (scale-out at CPU > 60%, scale-in at CPU < 20%)

After `apply`, Terraform prints:

```
alb_dns_name     = "http://filevault-prod-alb-XXXXXXXX.ap-south-1.elb.amazonaws.com"
health_check_url = "http://filevault-prod-alb-XXXXXXXX.ap-south-1.elb.amazonaws.com/health"
rds_endpoint     = "filevault-prod-postgres.XXXXXX.ap-south-1.rds.amazonaws.com:5432"
s3_bucket_name   = "filevault-uploads-prod-123456789012"
```

---

## Step 6 - EC2 Bootstrap (Automatic)

Each EC2 instance runs `deploy/terraform/userdata.tftpl` at first boot. The script performs these steps automatically:

```
1. apt-get: python3.11, nginx, git, curl, libpq-dev, postgresql-client,
            amazon-cloudwatch-agent
2. Create system user: filevault (no shell, no sudo)
3. git clone <git_repo_url> --branch <git_branch> /opt/filevault
4. python3.11 -m venv /opt/filevault/venv
5. pip install -r /opt/filevault/requirements.txt
6. Write /opt/filevault/.env (chmod 600, owner filevault):
     FLASK_ENV=production
     SECRET_KEY=<flask_secret_key>
     DATABASE_URL=postgresql://...
     S3_BUCKET_NAME=<s3_bucket_name>
     STORAGE_MODE=s3
     PROXY_FIX=true
     ADMIN_EMAIL=<admin_email>
     ADMIN_PASSWORD=<admin_password>
7. Copy deploy/nginx/filevault.conf → /etc/nginx/sites-available/
   ln -s sites-available/filevault.conf sites-enabled/
   systemctl restart nginx
8. Copy deploy/systemd/filevault.service → /etc/systemd/system/
   systemctl daemon-reload
   systemctl enable filevault
9. Wait for RDS (up to 3 minutes, 18 × 10s retries)
10. Run scripts/init_db.sh - creates tables, seeds admin
11. systemctl start filevault
12. curl http://localhost/health  (smoke test)
```

Bootstrap logs are available on the instance:

```bash
sudo cat /var/log/cloud-init-output.log
sudo journalctl -u filevault -f
```

---

## Step 7 - Verify Deployment

```bash
# Health endpoint (may take 3–5 min while instances boot)
curl http://<ALB_DNS>/health
# → {"status":"healthy","timestamp":"2026-04-15T10:30:00Z","env":"production"}

# ALB target group: both instances should show "healthy"
# AWS Console → EC2 → Load Balancers → Target Groups → Targets

# Open the application
open http://<ALB_DNS>
```

---

## Step 8 - First Login

Navigate to `http://<ALB_DNS>` and log in with the credentials from `terraform.tfvars`:

- Email: value of `admin_email`  
- Password: value of `admin_password`

The admin account is created automatically by `init_db.sh` on first boot.

---

## Updating the Application

After pushing new code to GitHub:

```bash
cd deploy/terraform

# Replace the launch template - triggers an instance refresh
terraform apply -replace=aws_launch_template.app
```

The ASG performs a rolling replacement with at least 50% minimum healthy capacity. Watch progress at: EC2 → Auto Scaling Groups → `filevault-prod-asg` → Instance refresh.

---

## SSH Access (Debugging)

```bash
# Get a public IP from the ASG
aws ec2 describe-instances \
  --region ap-south-1 \
  --filters "Name=tag:aws:autoscaling:groupName,Values=filevault-prod-asg" \
  --query "Reservations[].Instances[].PublicIpAddress" \
  --output text

ssh -i ~/.ssh/filevault-key.pem ubuntu@<INSTANCE_IP>

# Tail application logs
sudo journalctl -u filevault -f

# Check nginx errors
sudo journalctl -u nginx -f

# Manual health check
curl http://localhost/health
```

---

## Local Development Setup

```bash
# 1. Create and activate virtual environment
python3 -m venv venv
source venv/bin/activate

# 2. Install dependencies
pip install -r requirements.txt

# 3. Configure environment
cp .env.example .env
# Edit .env: set DATABASE_URL to your local PostgreSQL

# 4. Create the local database
psql -U postgres -c "CREATE DATABASE filevault;"

# 5. Run development server (tables + admin created on first start)
python app.py
```

Open `http://localhost:5000`. Default admin: `admin@example.com` / `AdminPass123!` (from `.env`).

---

## Running the Smoke Test Suite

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
    assert c.get('/user/dashboard').status_code == 302   # redirects to login
    assert c.get('/admin/dashboard').status_code == 302  # redirects to login
print('All smoke tests passed.')
"
```

---

## Teardown

```bash
cd deploy/terraform

# Review what will be destroyed first
terraform plan -destroy

# Destroy all resources
terraform destroy
```

**Warning:** `terraform destroy` permanently deletes the RDS instance and all objects in the S3 bucket. For production use, set `skip_final_snapshot = false` in `rds.tf` and `force_destroy = false` in `s3.tf` before destroying.

---

## .gitignore Additions

The following must not be committed:

```
.env
deploy/terraform/terraform.tfvars
deploy/terraform/.terraform/
deploy/terraform/*.tfstate
deploy/terraform/*.tfstate.backup
deploy/terraform/.terraform.lock.hcl
```
