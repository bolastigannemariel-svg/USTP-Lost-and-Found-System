"""USTP Lost & Found — browser application, no external Python dependencies."""
import base64, binascii, datetime, hashlib, hmac, json, os, secrets, sqlite3, time, threading, mimetypes
from pathlib import Path
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from http.cookies import SimpleCookie
from urllib.parse import urlsplit
ROOT=Path(__file__).resolve().parent
DATA=Path(os.environ.get("DATA_DIR",ROOT/"data"))
DB=DATA/"lostfound.db"
CATEGORIES=["Electronics","Bags","Clothing","School Supplies","Accessories","Others"]
LOCATIONS=["Library","Classroom","Cafeteria","Main Building","Others"]
ROLES=["Admin","Faculty","Student"]
MAX_BODY=6*1024*1024
class Issue(Exception):
    def __init__(self,message,status=400): self.message,self.status=message,status
def connect():
    db=sqlite3.connect(DB, timeout=15)
    db.row_factory=sqlite3.Row
    db.execute("PRAGMA foreign_keys=ON")
    return db
def hashpw(password):
    salt=secrets.token_hex(16)
    result=hashlib.pbkdf2_hmac("sha256",password.encode(),bytes.fromhex(salt),310000).hex()
    return salt+":"+result
def verify(password,stored):
    try:
        salt,digest=stored.split(":")
        result=hashlib.pbkdf2_hmac("sha256",password.encode(),bytes.fromhex(salt),310000).hex()
        return hmac.compare_digest(result,digest)
    except (ValueError,TypeError): return False
def setup():
    DATA.mkdir(parents=True,exist_ok=True)
    with connect() as db:
        db.execute("PRAGMA journal_mode=WAL")
        db.executescript((ROOT/"schema.sql").read_text())
        if not db.execute("SELECT 1 FROM users LIMIT 1").fetchone():
            keys=[]
            for ident,name,role in [("admin","System Administrator","Admin"),("faculty","Demo Faculty","Faculty"),("student","Demo Student","Student")]:
                pw=secrets.token_urlsafe(15)
                db.execute("INSERT INTO users(identifier,email,name,password,role) VALUES(?,?,?,?,?)",(ident,ident+"@example.invalid",name,hashpw(pw),role))
                keys.append(f"{role}: ID={ident}  Password={pw}")
            p=DATA/"first-login.txt"
            p.write_text("Private first-login credentials. Change passwords before sharing the website.\n"+"\n".join(keys)+"\n")
            p.chmod(0o600)
        for k,v in [("system_name","Lost and Found Management System"),("organization","USTP"),("default_role","Student"),("theme","Light")]:
            db.execute("INSERT OR IGNORE INTO settings VALUES(?,?)",(k,v))
def rows(db,q,params=()): return [dict(r) for r in db.execute(q,params)]
def one(db,q,params=()):
    r=db.execute(q,params).fetchone()
    return dict(r) if r else None
def field(d,k,maxlen=255,required=True):
    v=d.get(k,"")
    if not isinstance(v,str): raise Issue("Invalid "+k+".")
    v=v.strip()
    if (required and not v) or len(v)>maxlen: raise Issue(f"Please enter a valid {k.replace('_',' ')} (max {maxlen} characters).")
    return v
def choice(d,k,options):
    v=field(d,k)
    if v not in options: raise Issue("Invalid "+k+".")
    return v
def number(d,k):
    v=d.get(k)
    if isinstance(v,bool) or not isinstance(v,int) or v<1: raise Issue("Invalid record ID.")
    return v
def password(d,k="password"):
    p=d.get(k)
    if not isinstance(p,str) or not 12<=len(p)<=128: raise Issue("Password must contain 12–128 characters.")
    return p
def photo(d):
    raw=d.get("photo")
    if not raw: return None,None
    if not isinstance(raw,str) or "," not in raw: raise Issue("Invalid photo.")
    try: b=base64.b64decode(raw.split(",",1)[1],validate=True)
    except (ValueError,binascii.Error): raise Issue("Invalid photo.")
    if len(b)>4*1024*1024: raise Issue("Photo must be 4 MB or less.")
    if b.startswith(b"\x89PNG\r\n\x1a\n"): mime="image/png"
    elif b.startswith(b"\xff\xd8\xff"): mime="image/jpeg"
    elif b.startswith(b"RIFF") and b[8:12]==b"WEBP": mime="image/webp"
    elif b.startswith((b"GIF87a",b"GIF89a")): mime="image/gif"
    else: raise Issue("Choose a JPEG, PNG, WebP or GIF image.")
    return b,mime
def log(db,u,action,details=""): db.execute("INSERT INTO activity(user_id,action,details) VALUES(?,?,?)",(u["id"],action,details))
def note(db,uid,msg): db.execute("INSERT INTO notifications(user_id,message) VALUES(?,?)",(uid,msg[:500]))
def notify_staff(db,msg):
    for r in db.execute("SELECT id FROM users WHERE role IN ('Admin','Faculty') AND active=1"): note(db,r[0],msg)
def require(u,*roles):
    if u["role"] not in roles: raise Issue("You do not have permission for this action.",403)
def item_visible(u,i): return u["role"] in ("Admin","Faculty") or i["approval"]=="Approved" or i["posted_by"]==u["id"]
def state(db,u):
    staff=u["role"]!="Student"
    items=rows(db,"SELECT i.id,i.name,i.category,i.status,i.location,i.description,i.contact,i.posted_by,i.found_by,i.approval,i.date_posted,i.date_found,(i.photo IS NOT NULL) AS has_photo,p.name AS poster FROM items i JOIN users p ON p.id=i.posted_by ORDER BY i.id DESC")
    items=[i for i in items if item_visible(u,i)]
    # Keep contact details private to staff and the person who posted the item.
    for i in items:
        if not staff and i["posted_by"]!=u["id"]: i["contact"]=""
    claims=rows(db,"SELECT c.*,i.name AS item_name,i.status AS item_status,u.name AS claimant,h.id AS handover_id FROM claims c JOIN items i ON i.id=c.item_id JOIN users u ON u.id=c.user_id LEFT JOIN handovers h ON h.claim_id=c.id "+("" if staff else "WHERE c.user_id=? ")+"ORDER BY c.id DESC",() if staff else (u["id"],))
    handovers=rows(db,"SELECT h.*,i.name AS item_name,u.name AS claimant,f.name AS officer FROM handovers h JOIN claims c ON c.id=h.claim_id JOIN items i ON i.id=c.item_id JOIN users u ON u.id=c.user_id JOIN users f ON f.id=h.handed_over_by ORDER BY h.id DESC") if staff else []
    return {"user":u,"items":items,"claims":claims,"handovers":handovers,"users":rows(db,"SELECT id,identifier,email,name,role,active FROM users ORDER BY id") if u["role"]=="Admin" else [],"logs":rows(db,"SELECT a.*,COALESCE(u.name,'System') AS actor FROM activity a LEFT JOIN users u ON u.id=a.user_id ORDER BY a.id DESC LIMIT 500") if u["role"]=="Admin" else [],"notifications":rows(db,"SELECT * FROM notifications WHERE user_id=? ORDER BY id DESC LIMIT 100",(u["id"],)),"settings":dict(db.execute("SELECT key,value FROM settings")),"categories":CATEGORIES,"locations":LOCATIONS}
def operate(db,u,d):
    a=d.get("action")
    if a=="post":
        name=field(d,"name",100); category=choice(d,"category",CATEGORIES); status=choice(d,"status",["Lost","Found"]); loc=choice(d,"location",LOCATIONS); desc=field(d,"description",2000); contact=field(d,"contact",100); img,mime=photo(d)
        approval="Pending" if u["role"]=="Student" else "Approved"
        id=db.execute("INSERT INTO items(name,category,status,location,description,contact,posted_by,found_by,date_found,approval,photo,mime) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",(name,category,status,loc,desc,contact,u["id"],u["id"] if status=="Found" else None,datetime.date.today().isoformat() if status=="Found" else None,approval,img,mime)).lastrowid
        log(db,u,"Item posted",f"#{id} {name}")
        if approval=="Pending": notify_staff(db,f"New item awaiting review: {name}.")
        return "Item submitted for faculty review." if approval=="Pending" else "Item posted successfully."
    if a in ("review","delete_item","edit_item","report_found","claim"):
        id=number(d,"id")
        i=one(db,"SELECT id,name,status,approval,posted_by,found_by FROM items WHERE id=?",(id,))
        if not i or not item_visible(u,i): raise Issue("Item not found.",404)
        if a=="review":
            require(u,"Admin","Faculty")
            if i["approval"]!="Pending": raise Issue("Item already reviewed.")
            decision=choice(d,"decision",["Approved","Rejected"])
            db.execute("UPDATE items SET approval=? WHERE id=?",(decision,id)); note(db,i["posted_by"],f"Your post for {i['name']} was {decision.lower()}."); log(db,u,"Item "+decision.lower(),i["name"]); return "Review saved."
        if a=="delete_item":
            require(u,"Admin")
            db.execute("DELETE FROM items WHERE id=?",(id,)); log(db,u,"Item deleted",i["name"]); return "Item deleted."
        if a=="edit_item":
            require(u,"Admin")
            db.execute("UPDATE items SET name=?,category=?,location=?,description=?,contact=? WHERE id=?",(field(d,"name",100),choice(d,"category",CATEGORIES),choice(d,"location",LOCATIONS),field(d,"description",2000),field(d,"contact",100),id)); log(db,u,"Item updated",i["name"]); return "Item updated."
        if a=="report_found":
            if i["status"]!="Lost" or i["approval"]!="Approved": raise Issue("Only approved lost items can be reported found.")
            img,mime=photo(d); contact=field(d,"contact",100)
            approval="Pending" if u["role"]=="Student" else "Approved"
            db.execute("UPDATE items SET status='Found',found_by=?,date_found=CURRENT_DATE,contact=?,approval=?,photo=COALESCE(?,photo),mime=COALESCE(?,mime) WHERE id=?",(u["id"],contact,approval,img,mime,id)); note(db,i["posted_by"],f"{i['name']} has been reported found."); notify_staff(db,f"{i['name']} has been reported found."); log(db,u,"Item reported found",i["name"]); return "Found report submitted."
        require(u,"Student")
        if i["approval"]!="Approved" or i["status"]!="Found" or (i["posted_by"]==u["id"] and i["found_by"]==u["id"]): raise Issue("This item is not available to claim.")
        if db.execute("SELECT 1 FROM claims WHERE item_id=? AND user_id=? AND status IN ('Pending','Approved')",(id,u["id"])).fetchone(): raise Issue("You already have an active claim.")
        date=field(d,"date_found",10)
        try: datetime.date.fromisoformat(date)
        except ValueError: raise Issue("Select a valid date.")
        db.execute("INSERT INTO claims(item_id,user_id,date_found,reason) VALUES(?,?,?,?)",(id,u["id"],date,field(d,"reason",2000)))
        note(db,i["posted_by"],f"A claim was submitted for {i['name']}."); notify_staff(db,f"New ownership claim for {i['name']}."); log(db,u,"Claim submitted",i["name"]); return "Claim request submitted."
    if a in ("decide_claim","handover"):
        require(u,"Admin","Faculty")
        c=one(db,"SELECT c.*,i.name,i.status AS item_status,i.approval,i.posted_by FROM claims c JOIN items i ON i.id=c.item_id WHERE c.id=?",(number(d,"id"),))
        if not c: raise Issue("Claim not found.",404)
        if a=="decide_claim":
            if c["status"]!="Pending": raise Issue("Claim already reviewed.")
            decision=choice(d,"decision",["Approved","Rejected"])
            if decision=="Approved" and (c["item_status"]!="Found" or c["approval"]!="Approved"): raise Issue("Item is no longer available.")
            db.execute("UPDATE claims SET status=? WHERE id=?",(decision,c["id"]))
            if decision=="Approved":
                db.execute("UPDATE items SET status='Claimed' WHERE id=?",(c["item_id"],))
                for alt in rows(db,"SELECT user_id FROM claims WHERE item_id=? AND id<>? AND status='Pending'",(c["item_id"],c["id"])): note(db,alt["user_id"],f"Another claim for {c['name']} was approved.")
                db.execute("UPDATE claims SET status='Rejected' WHERE item_id=? AND id<>? AND status='Pending'",(c["item_id"],c["id"]))
            note(db,c["user_id"],f"Your claim for {c['name']} was {decision.lower()}."); note(db,c["posted_by"],f"An ownership claim for {c['name']} was {decision.lower()}."); log(db,u,"Claim "+decision.lower(),c["name"]); return "Claim updated."
        if c["status"]!="Approved" or c["item_status"]!="Claimed": raise Issue("Only approved claims awaiting handover can be returned.")
        db.execute("INSERT INTO handovers(claim_id,handed_over_by,notes) VALUES(?,?,?)",(c["id"],u["id"],field(d,"notes",500,False)))
        db.execute("UPDATE items SET status='Returned' WHERE id=?",(c["item_id"],)); note(db,c["user_id"],f"Handover recorded for {c['name']}."); log(db,u,"Item returned",c["name"]); return "Handover recorded."
    if a in ("add_user","edit_user","reset_password","toggle_user"):
        require(u,"Admin")
        if a=="add_user":
            if db.execute("SELECT 1 FROM users WHERE identifier IN (?,?) OR email IN (?,?)",(d.get("identifier"),d.get("email"),d.get("identifier"),d.get("email"))).fetchone(): raise Issue("Account ID or email already exists.")
            db.execute("INSERT INTO users(identifier,email,name,password,role) VALUES(?,?,?,?,?)",(field(d,"identifier",50),field(d,"email",255).lower(),field(d,"name",100),hashpw(password(d)),choice(d,"role",ROLES))); log(db,u,"Account created",d["identifier"]); return "Account created."
        uid=number(d,"id"); target=one(db,"SELECT id,identifier,role,active FROM users WHERE id=?",(uid,))
        if not target: raise Issue("Account not found.",404)
        if a=="edit_user":
            role=choice(d,"role",ROLES)
            if db.execute("SELECT 1 FROM users WHERE id<>? AND (identifier IN (?,?) OR email IN (?,?))",(uid,d.get("identifier"),d.get("email"),d.get("identifier"),d.get("email"))).fetchone(): raise Issue("Account ID or email already exists.")
            if uid==u["id"] and role!="Admin": raise Issue("You cannot change your own administrator role.")
            db.execute("UPDATE users SET identifier=?,email=?,name=?,role=? WHERE id=?",(field(d,"identifier",50),field(d,"email",255).lower(),field(d,"name",100),role,uid)); log(db,u,"Account updated",target["identifier"]); return "Account updated."
        if a=="reset_password":
            db.execute("UPDATE users SET password=? WHERE id=?",(hashpw(password(d)),uid)); db.execute("DELETE FROM sessions WHERE user_id=?",(uid,)); log(db,u,"Password reset",target["identifier"]); return "Password reset."
        if uid==u["id"]: raise Issue("You cannot deactivate your own account.")
        db.execute("UPDATE users SET active=1-active WHERE id=?",(uid,)); db.execute("DELETE FROM sessions WHERE user_id=?",(uid,)); log(db,u,"Account status changed",target["identifier"]); return "Account status changed."
    if a=="settings":
        require(u,"Admin")
        vs={"system_name":field(d,"system_name",100),"organization":field(d,"organization",100),"default_role":choice(d,"default_role",["Student","Faculty"]),"theme":choice(d,"theme",["Light","Dark"])}
        for k,v in vs.items(): db.execute("INSERT INTO settings VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",(k,v))
        log(db,u,"Settings updated"); return "Settings saved."
    if a=="read_notifications":
        db.execute("UPDATE notifications SET is_read=1 WHERE user_id=?",(u["id"],)); return "Notifications marked as read."
    if a=="change_password":
        current=field(d,"current",128)
        if not verify(current,db.execute("SELECT password FROM users WHERE id=?",(u["id"],)).fetchone()[0]): raise Issue("Current password is incorrect.")
        db.execute("UPDATE users SET password=? WHERE id=?",(hashpw(password(d)),u["id"])); db.execute("DELETE FROM sessions WHERE user_id=?",(u["id"],)); return "Password changed. Please sign in again."
    raise Issue("Unknown action.")
attempts={}; lock=threading.Lock()
def limit_login(key):
    with lock:
        now=time.time()
        if len(attempts)>10000: attempts.clear()
        ts=[t for t in attempts.get(key,[]) if t>now-60]
        if len(ts)>=10: raise Issue("Too many login attempts. Try again in one minute.",429)
        attempts[key]=ts+[now]
class Handler(BaseHTTPRequestHandler):
    server_version="LostFound"
    def log_message(self,fmt,*args): print("%s %s"%(self.address_string(),fmt%args),flush=True)
    def response(self,status,body,typ="application/json; charset=utf-8",headers=()):
        if isinstance(body,str): body=body.encode()
        self.send_response(status)
        self.send_header("Content-Type",typ); self.send_header("Content-Length",str(len(body)))
        self.send_header("Cache-Control","no-store"); self.send_header("X-Content-Type-Options","nosniff")
        self.send_header("X-Frame-Options","DENY"); self.send_header("Referrer-Policy","no-referrer")
        self.send_header("Content-Security-Policy","default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; frame-ancestors 'none'; base-uri 'none'; form-action 'self'")
        for k,v in headers: self.send_header(k,v)
        self.end_headers()
        try: self.wfile.write(body)
        except (BrokenPipeError,ConnectionResetError): pass
    def j(self,status,obj,headers=()): self.response(status,json.dumps(obj,ensure_ascii=False),headers=headers)
    def token(self):
        try:
            c=SimpleCookie(self.headers.get("Cookie","")); return c["lf_session"].value if "lf_session" in c else ""
        except Exception: return ""
    def user(self,db):
        token=self.token()
        if not token: return None
        return one(db,"SELECT u.id,u.identifier,u.email,u.name,u.role FROM sessions s JOIN users u ON u.id=s.user_id WHERE s.token=? AND s.expires>? AND u.active=1",(hashlib.sha256(token.encode()).hexdigest(),int(time.time())))
    def cookie(self,t,age):
        secure=os.environ.get("SECURE_COOKIE")=="1" or self.headers.get("X-Forwarded-Proto")=="https"
        return ("Set-Cookie",f"lf_session={t}; Path=/; HttpOnly; SameSite=Strict; Max-Age={age}"+("; Secure" if secure else ""))
    def do_GET(self):
        path=urlsplit(self.path).path
        try:
            if path=="/health": return self.j(200,{"status":"ok"})
            if path=="/api/state":
                with connect() as db:
                    u=self.user(db)
                    if not u: return self.j(401,{"error":"Please sign in."})
                    return self.j(200,state(db,u))
            if path.startswith("/api/photo/"):
                with connect() as db:
                    u=self.user(db)
                    if not u: raise Issue("Please sign in.",401)
                    id=int(path.rsplit("/",1)[1])
                    i=one(db,"SELECT photo,mime,approval,posted_by FROM items WHERE id=?",(id,))
                    if not i or not i["photo"] or not item_visible(u,i): raise Issue("Photo not found.",404)
                    return self.response(200,i["photo"],i["mime"])
            files={"/":"index.html","/app.js":"app.js","/style.css":"style.css","/ustp-logo.png":"ustp-logo.png","/ustp-header.png":"ustp-header.png"}
            if path not in files: raise Issue("Not found.",404)
            f=ROOT/"static"/files[path]; return self.response(200,f.read_bytes(),mimetypes.guess_type(f.name)[0] or "application/octet-stream")
        except Issue as e: return self.j(e.status,{"error":e.message})
        except (ValueError,OverflowError): return self.j(400,{"error":"Invalid request."})
    def do_POST(self):
        try:
            if self.path!="/api": raise Issue("Not found.",404)
            if self.headers.get("X-LF-Request")!="1" or self.headers.get_content_type()!="application/json": raise Issue("Invalid request.",403)
            length=int(self.headers.get("Content-Length",0))
            if not 0<length<=MAX_BODY: raise Issue("Request is too large or empty.",413)
            d=json.loads(self.rfile.read(length))
            if not isinstance(d,dict): raise Issue("Invalid request.")
            action=d.get("action")
            with connect() as db:
                if action=="login":
                    ident=field(d,"identifier",255)
                    loginpw=d.get("password")
                    if not isinstance(loginpw,str) or len(loginpw)>128: raise Issue("Invalid credentials.",401)
                    limit_login(self.client_address[0]+":"+ident.lower())
                    u=one(db,"SELECT * FROM users WHERE identifier=? COLLATE NOCASE OR email=? COLLATE NOCASE",(ident,ident))
                    if not u or not u["active"] or not verify(loginpw,u["password"]): raise Issue("Invalid credentials or inactive account.",401)
                    token=secrets.token_urlsafe(32); db.execute("DELETE FROM sessions WHERE expires<=?",(int(time.time()),)); db.execute("INSERT INTO sessions VALUES(?,?,?)",(hashlib.sha256(token.encode()).hexdigest(),u["id"],int(time.time())+43200)); log(db,u,"Signed in"); db.commit()
                    return self.j(200,{"message":"Signed in."},[self.cookie(token,43200)])
                if action=="logout":
                    token=self.token(); db.execute("DELETE FROM sessions WHERE token=?",(hashlib.sha256(token.encode()).hexdigest(),)); db.commit(); return self.j(200,{"message":"Signed out."},[self.cookie("",0)])
                db.execute("BEGIN IMMEDIATE")
                u=self.user(db)
                if not u: raise Issue("Please sign in.",401)
                msg=operate(db,u,d); db.commit()
                return self.j(200,{"message":msg})
        except Issue as e: return self.j(e.status,{"error":e.message})
        except sqlite3.IntegrityError: return self.j(409,{"error":"That record conflicts with an existing record. Refresh and try again."})
        except (ValueError,OverflowError,TypeError): return self.j(400,{"error":"Invalid request."})
        except Exception as e:
            print("Request error:",type(e).__name__,flush=True)
            return self.j(500,{"error":"Server error. Please try again."})
if __name__=="__main__":
    setup()
    port=int(os.environ.get("PORT","8080"))
    print(f"Lost & Found listening on {port}. First-login credentials: {DATA/'first-login.txt'}",flush=True)
    ThreadingHTTPServer(("0.0.0.0",port),Handler).serve_forever()
