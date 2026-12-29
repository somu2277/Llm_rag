"""Offline operator CLI: initialize, demo accounts, reviewed folder and SQLite snapshots."""
from pathlib import Path
import argparse,csv,getpass,io,json,re,secrets,sqlite3
from .database import settings,init_db,connect
from .auth import create_account,hash_password
from .engine import queue_upload,process_one
from .parsers import SUPPORTED

def drain(db,storage):
    n=0
    while process_one(db,storage):n+=1
    return n

def demo(db,storage):
    base=Path(__file__).resolve().parents[2]/"tests"/"fixtures"
    with connect(db) as conn:existing={r[0] for r in conn.execute("SELECT username FROM accounts")}
    passwords={}
    for username,role,groups in [("admin","admin",["employee"]),("employee","employee",["employee"]),("finance","employee",["employee","finance"])]:
        if username not in existing:
            password=secrets.token_urlsafe(15)
            create_account(db,username,password,role,groups)
            passwords[username]=password
    files=[("hr_leave_policy.txt","HR Leave Policy","HR",["employee"]),("it_support_sla.txt","IT Support SLA","IT",["employee"]),("finance_expense_policy.txt","Finance Expense Policy","Finance",["finance"]),("example_training_policy.pdf","Training Policy","HR",["employee"])]
    for name,title,department,groups in files:
        with connect(db) as conn:exists=conn.execute("SELECT id FROM documents WHERE source_key=?",("demo:"+name,)).fetchone()
        if exists:continue
        queue_upload(db,storage,filename=name,data=(base/name).read_bytes(),key="demo:"+name,title=title,department=department,groups=groups,actor=None,source_type="demo")
    drain(db,storage)
    return passwords

def folder_sync(db,storage,folder,source,department,groups):
    root=Path(folder).resolve()
    if not root.is_dir():raise ValueError("Folder not found.")
    if not re.fullmatch(r"[a-zA-Z0-9_.-]{1,40}",source):raise ValueError("Invalid source name.")
    items=[]
    for p in sorted(root.rglob("*")):
        if not p.is_file() or p.is_symlink() or root not in p.resolve().parents or p.suffix.lower() not in SUPPORTED:continue
        if len(items)>=200:raise ValueError("Folder import cap of 200 files reached; import narrower folders.")
        if p.stat().st_size>20*1024*1024:continue
        relative=p.relative_to(root).as_posix()
        key=f"folder:{source}:{relative}"
        if len(key)>240:continue
        items.append(queue_upload(db,storage,filename=p.name,data=p.read_bytes(),key=key,title=p.stem[:120],department=department,groups=groups,actor=None,source_type="folder"))
    return items

def sqlite_view(db,storage,path,view,source,department,groups):
    file=Path(path).resolve()
    if not file.is_file():raise ValueError("SQLite source is missing.")
    if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]{0,63}",view) or not re.fullmatch(r"[A-Za-z0-9_.-]{1,40}",source):raise ValueError("Invalid approved view or source name.")
    with sqlite3.connect(file.as_uri()+"?mode=ro",uri=True) as origin:
        origin.execute("PRAGMA query_only=ON")
        origin.execute("PRAGMA trusted_schema=OFF")
        if not origin.execute("SELECT 1 FROM sqlite_master WHERE type='view' AND name=?",(view,)).fetchone():raise ValueError("Only a named database VIEW may be imported.")
        out=io.StringIO();writer=csv.writer(out)
        rs=origin.execute('SELECT * FROM "'+view+'" LIMIT 10001')
        writer.writerow([d[0] for d in rs.description])
        for n,row in enumerate(rs,1):
            if n>10000:raise ValueError("View exceeds 10,000 row snapshot cap.")
            writer.writerow([str(v) if v is not None else "" for v in row])
    data=out.getvalue().encode("utf-8")
    return queue_upload(db,storage,filename=view+".csv",data=data,key=f"sqlite:{source}:{view}",title=view,department=department,groups=groups,actor=None,source_type="sqlite_view")

def main():
    p=argparse.ArgumentParser(description="VaultSearch advanced local operator")
    p.add_argument("--data-dir")
    sub=p.add_subparsers(dest="command",required=True)
    sub.add_parser("demo")
    sub.add_parser("process")
    sub.add_parser("rebuild-vectors")
    init=sub.add_parser("create-admin");init.add_argument("username")
    reset=sub.add_parser("reset-password");reset.add_argument("username")
    folder=sub.add_parser("sync-folder");folder.add_argument("folder");folder.add_argument("--source",required=True);folder.add_argument("--department",default="General");folder.add_argument("--group",action="append",required=True)
    sql=sub.add_parser("import-sqlite-view");sql.add_argument("database");sql.add_argument("view");sql.add_argument("--source",required=True);sql.add_argument("--department",default="General");sql.add_argument("--group",action="append",required=True)
    a=p.parse_args();db,storage=settings(a.data_dir);init_db(db)
    if a.command=="demo":
        pw=demo(db,storage)
        print("New synthetic demo credentials (shown once):");print(json.dumps(pw,indent=2))
        print("Existing accounts were not reset. Keep these passwords private.")
    elif a.command=="create-admin":
        pw=getpass.getpass("Password (12+ characters): ")
        create_account(db,a.username,pw,"admin",["employee"])
        print("Admin created.")
    elif a.command=="reset-password":
        pw=hash_password(getpass.getpass("New password (12+ characters): "))
        with connect(db) as conn:
            row=conn.execute("SELECT id FROM accounts WHERE username=?",(a.username,)).fetchone()
            if not row:raise ValueError("Account not found.")
            conn.execute("UPDATE accounts SET password_hash=? WHERE id=?",(pw,row["id"]))
            conn.execute("DELETE FROM sessions WHERE account_id=?",(row["id"],))
        print("Password changed and sessions revoked.")
    elif a.command=="process":print("Processed",drain(db,storage),"jobs.")
    elif a.command=="rebuild-vectors":
        from .vectors import reconcile
        print(json.dumps(reconcile(db),indent=2))
    elif a.command=="sync-folder":
        ids=folder_sync(db,storage,a.folder,a.source,a.department,a.group);print("Queued",ids,"Processed",drain(db,storage))
    elif a.command=="import-sqlite-view":
        jid=sqlite_view(db,storage,a.database,a.view,a.source,a.department,a.group);print("Queued",jid,"Processed",drain(db,storage))
if __name__=="__main__":main()
