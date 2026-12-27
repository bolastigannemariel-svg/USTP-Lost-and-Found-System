# USTP Lost and Found Management System
Browser-based conversion of the supplied Java Swing / MySQL NetBeans project for IT213 Platform Technologies.

## Features
- Administrator: dashboard, create/edit/activate/deactivate accounts and reset passwords, manage items, verify ownership claims, handovers, reports, activity logs and system settings.
- Faculty: post/search items, review student reports, approve/reject ownership claims, record handovers.
- Student: report lost/found items with an optional photo, search approved items, submit ownership claims, check claim status and notifications.
- Persistent SQLite storage, password hashing, role checks and session cookies. Reports can be exported as CSV (Excel-compatible) or printed/saved as PDF in the browser.
- Responsive website with the original USTP logo and navy/gold theme. No public registration: administrator creates accounts.

## Upload to a different GitHub account
1. Sign in to your second GitHub account (an InPrivate browser window works).
2. Create a new repository, for example `USTP-Lost-and-Found-System`. Do not upload the ZIP itself.
3. Extract this ZIP. Upload the CONTENTS of this project directory (including Dockerfile, compose.yaml, server.py, schema.sql, static/, tests/, README.md and .gitignore/.dockerignore) to the new repository root. Never upload a live database or credentials.
4. Copy its HTTPS clone link using the green **Code** button.

## Launch using the existing Ubuntu VMware server
Open a new Windows CMD, connect to Ubuntu:
```bash
ssh deployadmin@192.168.227.129
```
If the VM IP changed, check `hostname -I` in Ubuntu. Then:
```bash
git clone YOUR_NEW_GITHUB_REPOSITORY_URL
cd USTP-Lost-and-Found-System
sudo docker compose up -d --build
sudo docker compose ps
```
Use the actual cloned directory name in the cd command. Wait until the app is healthy. The Docker service binds **Ubuntu port 8081**, distinct from the Inventory System (3389), and uses a separate named volume `ustp-lost-found_records`. If 8081 is already occupied, change only the Windows/Ubuntu host port in compose.yaml and the tunnel target.

### First login
In the Ubuntu project folder:
```bash
sudo docker compose exec app cat /data/first-login.txt
```
On first initialization, the server creates **admin**, **faculty**, and **student** accounts with unique randomly generated passwords. The credentials are not committed to GitHub; do not photograph or record them. Login uses account ID or email. Change all three passwords via My Account or Admin > Manage Users before sharing the URL. After replacing the generated passwords, remove the private first-login file:
```bash
sudo docker compose exec app rm /data/first-login.txt
```
If you need real users, create their accounts under Manage Users.

### Access on Windows (local test)
In a **new Windows CMD** (not the Ubuntu shell):
```bash
ssh -N -L 8081:127.0.0.1:8081 deployadmin@192.168.227.129
```
Open http://localhost:8081 while that CMD runs. Sign in, then test each role.

### Public website (Wi-Fi / mobile data, demo only)
Cloudflare must already be installed on Ubuntu. From the project folder in a separate SSH terminal, run:
```bash
nohup cloudflared tunnel --protocol http2 --url http://127.0.0.1:8081 > ~/lost-found-tunnel.log 2>&1 < /dev/null &
sleep 10
grep -oE 'https://[a-zA-Z0-9-]+\.trycloudflare\.com' ~/lost-found-tunnel.log | tail -1
```
Use the actual HTTPS URL printed. This app uses relative API calls, so no hardcoded Cloudflare address needs changing. A new temporary URL can be issued after restarting the tunnel. The Ubuntu VM, Docker and internet must remain running. A separate log and tunnel avoid changing the existing Inventory public link. Confirm the link opens on laptop and phone with mobile data. Quick Tunnel is temporary and not a production hosting service. Use authorized test data only; have school/instructor approval before exposing the application.

### Data and backups
The original ZIP includes schema and Java source but no exported MySQL rows. This conversion starts with the three accounts and **no fabricated inventory or claim records**. Existing MySQL rows/photos require an exported database and migration, which is not included. Never run `docker compose down -v` unless you intend to delete all new data. Normal rebuilds retain the SQLite volume.
Take a SQLite-safe backup before important changes:
```bash
sudo docker compose exec app python -c "import sqlite3; a=sqlite3.connect('/data/lostfound.db'); b=sqlite3.connect('/tmp/lostfound-backup.db'); a.backup(b); b.close(); a.close()"
sudo docker compose cp app:/tmp/lostfound-backup.db ./lostfound-backup.db
```
That file contains sensitive user information and password hashes. Store privately; never push it to GitHub.

### Local Python development (optional)
Python 3.12, standard library only:
```bash
python server.py
```
Open http://localhost:8080 and read data/first-login.txt privately. Stop with Ctrl+C.

## Verification
- Python syntax and JavaScript syntax checked.
- API smoke workflow tested: sign-in for all roles, student posting, staff review, report found, claim approval, handover, user activation/deactivation, authorization and logout.
- Docker build and real browser visual testing still need verification on the target Ubuntu machine.
- Use non-sensitive demonstration data. This is a classroom project rather than a production-hardened school service.
