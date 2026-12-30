"""Opaque server-side sessions; salted scrypt password hashing; local authentication."""
import hashlib, hmac, re, secrets, time
from .database import connect, audit

SESSION_TTL=8*60*60
COOKIE="vault_session"
USER_RE=re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9_.-]{2,39}$")
GROUP_RE=re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9_.-]{0,39}$")
N=2**15
def hash_password(password, *, demo_bootstrap=False):
    minimum=8 if demo_bootstrap else 12
    if not minimum<=len(password)<=128: raise ValueError(f"Password must contain {minimum}–128 characters.")
    salt=secrets.token_bytes(16)
    digest=hashlib.scrypt(password.encode(),salt=salt,n=N,r=8,p=1,maxmem=64*1024*1024)
    return f"scrypt${salt.hex()}${digest.hex()}"

def verify_password(password,encoded):
    if not encoded or len(password)>128:return False
    try:
        algo,salt,digest=encoded.split("$")
        if algo!="scrypt":return False
        value=hashlib.scrypt(password.encode(),salt=bytes.fromhex(salt),n=N,r=8,p=1,maxmem=64*1024*1024)
        return hmac.compare_digest(value,bytes.fromhex(digest))
    except (ValueError,TypeError):return False

def clean_groups(db,names):
    cleaned=sorted(set(names))
    if not cleaned or len(cleaned)>50 or any(not GROUP_RE.fullmatch(x) for x in cleaned):raise ValueError("Choose at least one valid access group.")
    known={r[0] for r in db.execute("SELECT name FROM groups")}
    if not set(cleaned)<=known:raise ValueError("Unknown access group.")
    return cleaned

def create_account(db_path,username,password,role,groups,actor=None,*,demo_bootstrap=False):
    if not USER_RE.fullmatch(username) or role not in {"admin","employee"}:raise ValueError("Invalid username or role.")
    if demo_bootstrap and (username!="admin" or role!="admin" or actor is not None):
        raise ValueError("Demo bootstrap is limited to the initial administrator.")
    hashed=hash_password(password,demo_bootstrap=demo_bootstrap)
    with connect(db_path) as db:
        gs=clean_groups(db,groups)
        cursor=db.execute("INSERT INTO accounts(username,password_hash,role) VALUES (?,?,?)",(username,hashed,role))
        uid=cursor.lastrowid
        db.executemany("INSERT INTO account_groups(account_id,group_name) VALUES (?,?)",[(uid,g) for g in gs])
        audit(db,actor,"create_account",uid)
        return uid

def token_hash(token):return hashlib.sha256(token.encode()).hexdigest()

def identity(db_path,raw):
    if not raw or len(raw)>100:return None
    with connect(db_path) as db:
        row=db.execute("SELECT a.id,a.username,a.role,s.csrf FROM sessions s JOIN accounts a ON a.id=s.account_id WHERE s.token_hash=? AND s.expires>? AND a.active=1",(token_hash(raw),int(time.time()))).fetchone()
        if not row:return None
        val=dict(row)
        val["groups"]=[r[0] for r in db.execute("SELECT group_name FROM account_groups WHERE account_id=? ORDER BY group_name",(row["id"],))]
        return val

def sign_in(db_path,username,password):
    name=username.casefold()[:100];now=int(time.time())
    with connect(db_path) as db:
        attempt=db.execute("SELECT * FROM login_failures WHERE username=?",(name,)).fetchone()
        if attempt and attempt["count"]>=5 and now-attempt["first_attempt"]<300:
            return None,"locked"
        account=db.execute("SELECT * FROM accounts WHERE username=? AND active=1",(name,)).fetchone()
    # A dummy hash keeps password checking work similar for absent accounts.
    dummy="scrypt$"+"00"*16+"$"+"00"*64
    valid=verify_password(password,account["password_hash"] if account else dummy)
    with connect(db_path) as db:
        db.execute("BEGIN IMMEDIATE")
        if not account or not valid:
            db.execute("INSERT INTO login_failures(username,count,first_attempt) VALUES (?,1,?) ON CONFLICT(username) DO UPDATE SET count=CASE WHEN excluded.first_attempt-login_failures.first_attempt>=300 THEN 1 ELSE login_failures.count+1 END, first_attempt=CASE WHEN excluded.first_attempt-login_failures.first_attempt>=300 THEN excluded.first_attempt ELSE login_failures.first_attempt END",(name,now))
            audit(db,None,"login",None,"denied")
            return None,"invalid"
        live=db.execute("SELECT id FROM accounts WHERE id=? AND active=1 AND password_hash=?",(account["id"],account["password_hash"])).fetchone()
        if not live:return None,"invalid"
        raw=secrets.token_urlsafe(32);csrf=secrets.token_urlsafe(24)
        db.execute("DELETE FROM login_failures WHERE username=?",(name,))
        db.execute("DELETE FROM sessions WHERE expires<=?",(now,))
        db.execute("INSERT INTO sessions VALUES (?,?,?,?)",(token_hash(raw),account["id"],csrf,now+SESSION_TTL))
        audit(db,account["id"],"login")
    return raw,"ok"

def sign_out(db_path,raw,actor):
    with connect(db_path) as db:
        db.execute("DELETE FROM sessions WHERE token_hash=?",(token_hash(raw),))
        audit(db,actor,"logout")
