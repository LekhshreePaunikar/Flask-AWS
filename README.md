# Build and Deploy a Scalable Secure Web App on AWS

A Secure file management web application built with Flask, PostgreSQL, and AWS S3.
Supports user authentication, role-based access control (RBAC), and file upload/download
with metadata stored in PostgreSQL and binaries stored in S3.

---

## Quick Start (Local Development)

### Prerequisites
- Python 3.11+
- PostgreSQL running locally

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

Create an environment file named `.env`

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

## Project Structure

```
filevault/
├── app.py                      Application factory, health endpoint
├── config.py                   Dev / Production config classes
├── extensions.py               Flask extension instances (db, bcrypt, login)
├── wsgi.py                     Gunicorn WSGI entry point
├── gunicorn_config.py          Gunicorn worker / timeout settings
├── requirements.txt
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
|
|
├── README.md                   Project Structure and Application Usage Guide
├── SETUP.md                    Project Setup both Local and Deployment
├── Project_Report.pdf          Project description and Screen Shots

```

---

## Architecture

```
Browser --> ALB --> ASG (EC2 × 2) --> Flask/Gunicorn
                                 ├── RDS PostgreSQL (metadata)
                                 └── S3 private bucket (files, IAM role)
```

---

## Application Usage Guide

### User Flow

1. **Register / Login**
   - Navigate to `/auth/register` to create an account  
   - Login via `/auth/login`  
   - After login, users are redirected to `/user/dashboard` :contentReference[oaicite:0]{index=0}  

2. **Dashboard**
   - View recent uploaded files and total file count  
   - Shows latest 10 uploads for the logged-in user :contentReference[oaicite:1]{index=1}  

3. **Upload Files**
   - Upload files (PDF, PNG, JPG, GIF) from dashboard  
   - Files are validated and stored via storage service (S3 in production) :contentReference[oaicite:2]{index=2}  

4. **Manage Files**
   - View all files at `/user/files` with filtering (PDF/Image)  
   - Download files via `/user/file/<id>/download` (uses presigned URLs in S3)  
   - Delete files via `/user/file/<id>/delete` (soft delete) :contentReference[oaicite:3]{index=3}  

5. **Profile Management**
   - Update username/email and change password at `/user/profile`  
   - Includes validation for uniqueness and password rules :contentReference[oaicite:4]{index=4}  

---

### Admin Flow

1. **Admin Login**
   - Login via `/auth/login` using admin credentials  
   - Automatically redirected to `/admin/dashboard` :contentReference[oaicite:5]{index=5}  

2. **Admin Dashboard**
   - View system-wide metrics:
     - Total users
     - Total files
     - Total admins  
   - Displays recent users and recent uploads :contentReference[oaicite:6]{index=6}  

3. **User Management**
   - View all users at `/admin/users` with search support  
   - View individual user details at `/admin/user/<id>`  
   - Activate/Deactivate users via `/admin/user/<id>/toggle_active` :contentReference[oaicite:7]{index=7}  

4. **File Management**
   - View all uploaded files at `/admin/files`  
   - Filter by:
     - File type (PDF/Image)
     - User
     - Search (filename/email/username)  
   - Provides complete system visibility :contentReference[oaicite:8]{index=8}  

---

### Access Control

- Authentication handled via Flask-Login (`login_required`)  
- Admin routes protected using custom `admin_required` decorator  
- Users can only access their own files  
- Admins have full system-wide access :contentReference[oaicite:9]{index=9}  

---
