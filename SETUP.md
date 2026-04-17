# Setup Guide

## Local Development

Follow the steps below to run the project locally:

### 1. Create and Activate Virtual Environment

```bash
python3 -m venv venv
source venv/bin/activate  
# On Windows:
venv\Scripts\activate
```

### 2. Install Dependencies

```bash
pip install -r requirements.txt
```

### 3. Configure Environment Variables

Create an environment file named `.env`:

```env
SECRET_KEY=bnchdflvfUkfut6UTD4dyfbni7d8kDF746kjnfTfui4kuukF
FLASK_ENV=development
FLASK_DEBUG=1
DATABASE_URL=postgresql+psycopg://postgres:postgres@localhost:5432/SGA_1
STORAGE_MODE=local

ADMIN_EMAIL=admin@example.com
ADMIN_USERNAME=admin
ADMIN_PASSWORD=AdminPass123!
```

### 4. Create PostgreSQL Database

```bash
psql -U postgres -c "CREATE DATABASE filevault;"
```

### 5. Run the Application

```bash
python app.py
```

Access the application at:

```
http://localhost:5000
```

> Note: Database tables and admin user are automatically created on first run.

---

# AWS Deployment Guide

## Configuration Changes

Update the following values in your `.env` file for production deployment:

| What to Change | Where |
|----------------|------|
| DATABASE_URL=postgresql://postgres:1!Postgres@flask-db.cp4c60mgub1c.ap-south-1.rds.amazonaws.com:5432/postgres | .env |
| FLASK_ENV=production | .env |
| STORAGE_MODE=s3 | .env |
| AWS_REGION=ap-south-1 | .env |
| S3_BUCKET_NAME=flask-uploads-123 | .env |
| ADMIN_EMAIL=admin@example.com | .env |
| ADMIN_USERNAME=admin | .env |
| ADMIN_PASSWORD=AdminPass123! | .env |

> Note: Do NOT set `AWS_ACCESS_KEY_ID` or `AWS_SECRET_ACCESS_KEY`.  
> Access is handled securely via IAM Role (`ec2-s3-role`) attached to the EC2 instance.

---

## Application Server

Run the Flask application using Gunicorn:

```bash
gunicorn -w 2 -b 0.0.0.0:8000 wsgi:app
```

---

## Load Balancer Configuration

- **Health Check Endpoint:** `/auth/login`  
- **Reason:** Root (`/`) redirects, so a stable endpoint is required  
- **Traffic Flow:** ALB --> EC2 (Port 8000)

---

## File Storage Configuration

- Files are stored in S3 using the following structure:

```
uploads/{user_id}/{uuid}.ext
```

- Secure file access is handled using presigned URLs:

```python
storage_service.generate_presigned_url(s3_key)
```

---

## Important Notes

- IAM Role (`ec2-s3-role`) is used instead of hardcoded AWS credentials  
- Gunicorn runs on port **8000**, and ALB forwards traffic to this port  
- Health checks must use `/auth/login` due to redirect behavior on root  
- `STORAGE_MODE` controls storage backend:
  - `local` --> local file system (development)
  - `s3` --> AWS S3 (production)

---

## Application Usage Guide

### User Flow

1. **Register/Login**
   - Open the application URL (via ALB DNS)
   - Register as a new user or login with existing credentials

2. **Upload Files**
   - After login, navigate to the upload section
   - Upload supported files (PDF/Image)
   - Files are stored securely in S3

3. **View & Access Files**
   - View uploaded files in the dashboard
   - Click to access files via secure presigned URLs

---

### Admin Flow

1. **Login as Admin**
   - Use seeded credentials:
     - Email: `admin@example.com`
     - Password: `AdminPass123!`

2. **Access Admin Dashboard**
   - Navigate to `/admin/dashboard`
   - View all registered users and uploaded files

3. **Manage System**
   - Monitor file uploads across users
   - Ensure system activity and access control

---

### Notes

- Role-Based Access Control (RBAC) ensures:
  - Users can access only their own files
  - Admin has full visibility across the system
- All file access is secured using presigned URLs (time-limited access)

---