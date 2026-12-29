import json,sqlite3,tempfile,time,unittest
from pathlib import Path
from fastapi.testclient import TestClient
from backend.app.main import create_app
from backend.app.database import settings,connect,init_db
from backend.app.auth import create_account,hash_password,verify_password
from backend.app.engine import queue_upload,process_one
from backend.app.cli import folder_sync,sqlite_view,drain

PASSWORD="Test-only-Password!42"
class AdvancedTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.root=Path(self.temp.name)
        self.db,self.storage=settings(self.root)
        init_db(self.db)
        self.admin_id=create_account(self.db,"admin",PASSWORD,"admin",["employee"])
        self.emp_id=create_account(self.db,"employee",PASSWORD,"employee",["employee"])
        self.fin_id=create_account(self.db,"finance",PASSWORD,"employee",["employee","finance"])
        self.app=create_app(self.root,start_worker=False)
        self.admin=TestClient(self.app);self.emp=TestClient(self.app);self.fin=TestClient(self.app)
        for client,username in [(self.admin,"admin"),(self.emp,"employee"),(self.fin,"finance")]:
            r=client.post("/api/v1/auth/login",json={"username":username,"password":PASSWORD})
            self.assertEqual(r.status_code,200,r.text)
            client.headers.update({"X-CSRF-Token":r.json()["csrf"]})
        self.hr=self.enqueue("hr","HR Policy","HR",["employee"],"Full-time employees receive 18 days of annual leave per calendar year.")
        self.finance=self.enqueue("fin","Finance Policy","Finance",["finance"],"Expense reimbursements must be submitted within 30 calendar days of purchase.")
        drain(self.db,self.storage)
        with connect(self.db) as conn:
            self.hr_id=conn.execute("SELECT id FROM documents WHERE source_key='hr'").fetchone()[0]
            self.fin_doc_id=conn.execute("SELECT id FROM documents WHERE source_key='fin'").fetchone()[0]
    def tearDown(self):
        for c in [self.admin,self.emp,self.fin]:c.close()
        self.temp.cleanup()
    def enqueue(self,key,title,department,groups,text):
        return queue_upload(self.db,self.storage,filename=key+".txt",data=text.encode(),key=key,title=title,department=department,groups=groups,actor=self.admin_id)
    def ask(self,client,q,**kw):
        r=client.post("/api/v1/search",json={"question":q,**kw});self.assertEqual(r.status_code,200,r.text);return r.json()
    def test_auth_required(self):
        anonymous=TestClient(self.app)
        self.assertEqual(anonymous.post("/api/v1/search",json={"question":"annual leave"}).status_code,401)
        self.assertEqual(anonymous.get("/api/v1/admin/stats").status_code,401)
        self.assertEqual(anonymous.get("/api/v1/documents").status_code,401)
    def test_employee_search_and_citation(self):
        r=self.ask(self.emp,"How many days of annual leave do I get?")
        self.assertEqual(r["status"],"matched")
        self.assertIn("18 days",r["evidence"][0]["text"])
        self.assertEqual(r["evidence"][0]["locator"],"Line 1")
    def test_abstention(self):
        self.assertEqual(self.ask(self.emp,"parental leave allowance")["status"],"insufficient_evidence")
    def test_filter_department_type(self):
        self.assertEqual(self.ask(self.emp,"annual leave days",department="HR",file_type="txt")["status"],"matched")
        self.assertEqual(self.ask(self.emp,"annual leave days",department="Finance")["evidence"],[])
        self.assertEqual(self.ask(self.emp,"annual leave days",file_type="pdf")["evidence"],[])
    def test_group_isolation(self):
        self.assertEqual(self.ask(self.emp,"reimbursement deadline",groups=["finance"])["evidence"],[])
        self.assertIn("30 calendar days",self.ask(self.fin,"reimbursement deadline")["evidence"][0]["text"])
        self.assertEqual(self.ask(self.admin,"reimbursement deadline")["evidence"],[])
    def test_download_and_preview_acl(self):
        route=f"/api/v1/documents/{self.fin_doc_id}"
        self.assertEqual(self.emp.get(route).status_code,404)
        self.assertEqual(self.emp.get(route+"/download").status_code,404)
        self.assertEqual(self.admin.get(route).status_code,404)
        response=self.fin.get(route+"/download")
        self.assertEqual(response.status_code,200)
        self.assertIn(b"30 calendar days",response.content)
        self.assertEqual(self.fin.get(route).json()["excerpts"][0]["locator"],"Line 1")
    def test_library_isolation(self):
        ids={x["id"] for x in self.emp.get("/api/v1/documents").json()["items"]}
        self.assertEqual(ids,{self.hr_id})
    def test_admin_only(self):
        self.assertEqual(self.emp.get("/api/v1/admin/documents").status_code,403)
        self.assertEqual(self.emp.post("/api/v1/admin/groups",json={"name":"bad"}).status_code,403)
    def test_csrf_and_origin(self):
        self.assertEqual(self.emp.post("/api/v1/search",json={"question":"annual leave"},headers={"X-CSRF-Token":"invalid"}).status_code,403)
        self.assertEqual(self.admin.post("/api/v1/admin/groups",json={"name":"bad"},headers={"Origin":"https://other.example"}).status_code,403)
    def test_upload_via_http(self):
        r=self.admin.post("/api/v1/admin/documents",data={"title":"Training Policy","source_key":"training","department":"HR","groups":"employee"},files={"file":("training.txt",b"Training credits are 12 hours per employee.","text/plain")})
        self.assertEqual(r.status_code,202,r.text);process_one(self.db,self.storage)
        self.assertEqual(self.ask(self.emp,"training credits hours")["status"],"matched")
        jobs=self.admin.get("/api/v1/admin/jobs").json()["items"];self.assertEqual(jobs[0]["status"],"complete")
    def test_versions_and_duplicate(self):
        self.enqueue("hr","HR Policy","HR",["employee"],"Employees receive 20 days of annual leave.");process_one(self.db,self.storage)
        r=self.ask(self.emp,"annual leave days");self.assertEqual(r["evidence"][0]["version"],2);self.assertIn("20 days",r["evidence"][0]["text"])
        self.enqueue("hr","HR Policy","HR",["employee"],"Employees receive 20 days of annual leave.");process_one(self.db,self.storage)
        docs=self.admin.get("/api/v1/admin/documents").json()["items"]
        doc=next(x for x in docs if x["source_key"]=="hr");self.assertEqual(len(doc["versions"]),2)
    def test_acl_update_blocks_pending_job(self):
        job=self.enqueue("hr","HR Policy","HR",["employee"],"Employees receive 50 days of annual leave.")
        self.assertEqual(self.admin.put(f"/api/v1/admin/documents/{self.hr_id}/acl",json={"groups":["hr"]}).status_code,200)
        process_one(self.db,self.storage)
        self.assertEqual(self.ask(self.emp,"annual leave days")["evidence"],[])
        with connect(self.db) as conn:self.assertEqual(conn.execute("SELECT status FROM jobs WHERE id=?",(job,)).fetchone()[0],"failed")
    def test_retire(self):
        self.assertEqual(self.admin.post(f"/api/v1/admin/documents/{self.hr_id}/retire").status_code,200)
        self.assertEqual(self.ask(self.emp,"annual leave days")["evidence"],[])
        self.assertEqual(self.emp.get(f"/api/v1/documents/{self.hr_id}/download").status_code,404)
    def test_bad_upload_failed_without_overwriting(self):
        job=queue_upload(self.db,self.storage,filename="broken.pdf",data=b"not pdf",key="hr",title="HR Policy",department="HR",groups=["employee"],actor=self.admin_id)
        process_one(self.db,self.storage)
        with connect(self.db) as conn:self.assertEqual(conn.execute("SELECT status FROM jobs WHERE id=?",(job,)).fetchone()[0],"failed")
        self.assertIn("18 days",self.ask(self.emp,"annual leave days")["evidence"][0]["text"])
    def test_user_groups_revoke_session(self):
        r=self.admin.put(f"/api/v1/admin/accounts/{self.fin_id}",json={"role":"employee","groups":["employee"],"active":True})
        self.assertEqual(r.status_code,200,r.text)
        self.assertEqual(self.fin.get("/api/v1/me").status_code,401)
        r=self.fin.post("/api/v1/auth/login",json={"username":"finance","password":PASSWORD});self.fin.headers.update({"X-CSRF-Token":r.json()["csrf"]})
        self.assertEqual(self.ask(self.fin,"reimbursement deadline")["evidence"],[])
    def test_prevent_self_demotion(self):
        r=self.admin.put(f"/api/v1/admin/accounts/{self.admin_id}",json={"role":"employee","groups":["employee"],"active":True})
        self.assertEqual(r.status_code,409)
    def test_create_account_and_group(self):
        self.assertEqual(self.admin.post("/api/v1/admin/groups",json={"name":"legal"}).status_code,200)
        r=self.admin.post("/api/v1/admin/accounts",json={"username":"newperson","password":"Another-Password!234","groups":["legal"],"role":"employee"})
        self.assertEqual(r.status_code,201,r.text)
        c=TestClient(self.app);self.assertEqual(c.post("/api/v1/auth/login",json={"username":"newperson","password":"Another-Password!234"}).status_code,200)
        c.close()
    def test_feedback_and_audit_no_query(self):
        self.ask(self.emp,"annual leave days")
        self.assertEqual(self.emp.post("/api/v1/feedback",json={"document_id":self.hr_id,"useful":True}).status_code,200)
        self.assertEqual(self.emp.post("/api/v1/feedback",json={"document_id":self.fin_doc_id,"useful":True}).status_code,404)
        events=self.admin.get("/api/v1/admin/audit").json()["items"]
        self.assertTrue(any(e["event"]=="feedback" for e in events))
        self.assertNotIn("annual leave days",json.dumps(events))
    def test_folder_source(self):
        folder=self.root/"imports";folder.mkdir();(folder/"training.txt").write_text("Training credits are 12 hours per employee.")
        ids=folder_sync(self.db,self.storage,folder,"training","HR",["employee"]);self.assertEqual(len(ids),1);drain(self.db,self.storage)
        e=self.ask(self.emp,"training credits hours")["evidence"][0];self.assertEqual(e["source_type"],"folder")
    def test_sqlite_view_source(self):
        source=self.root/"source.db"
        with sqlite3.connect(source) as c:
            c.executescript("CREATE TABLE internal(name TEXT, amount INTEGER);INSERT INTO internal VALUES('Travel credit',500);CREATE VIEW approved AS SELECT name, amount FROM internal;")
        j=sqlite_view(self.db,self.storage,source,"approved","benefits","HR",["employee"]);drain(self.db,self.storage)
        e=self.ask(self.emp,"travel credit amount")["evidence"][0];self.assertIn("500",e["text"]);self.assertEqual(e["source_type"],"sqlite_view")
        with self.assertRaises(ValueError):sqlite_view(self.db,self.storage,source,"internal","benefits","HR",["employee"])
    def test_logout(self):
        self.assertEqual(self.emp.post("/api/v1/auth/logout").status_code,200)
        self.assertEqual(self.emp.get("/api/v1/me").status_code,401)
    def test_no_plain_password(self):
        with connect(self.db) as c:p=c.execute("SELECT password_hash FROM accounts WHERE id=?",(self.emp_id,)).fetchone()[0]
        self.assertNotIn(PASSWORD,p);self.assertTrue(verify_password(PASSWORD,p))
    def test_web_entrypoint(self):
        r=self.emp.get("/");self.assertEqual(r.status_code,200);self.assertIn("VaultSearch",r.text)
        self.assertIn("script-src 'self'",r.headers["content-security-policy"])
        self.assertEqual(self.emp.get("/assets/app.js").status_code,200)
        self.assertEqual(self.emp.get("/assets/style.css").status_code,200)

class WorkerTests(unittest.TestCase):
    def test_running_worker_publishes(self):
        with tempfile.TemporaryDirectory() as root:
            db,storage=settings(root);init_db(db)
            create_account(db,"admin",PASSWORD,"admin",["employee"])
            with TestClient(create_app(root,start_worker=True)) as c:
                r=c.post("/api/v1/auth/login",json={"username":"admin","password":PASSWORD})
                c.headers.update({"X-CSRF-Token":r.json()["csrf"]})
                r=c.post("/api/v1/admin/documents",data={"title":"Live Test","source_key":"live","department":"IT","groups":"employee"},files={"file":("live.txt",b"Support response is 15 minutes.","text/plain")})
                self.assertEqual(r.status_code,202,r.text)
                for i in range(50):
                    if c.get("/api/v1/admin/jobs").json()["items"][0]["status"]=="complete":break
                    time.sleep(.1)
                self.assertEqual(c.get("/api/v1/admin/jobs").json()["items"][0]["status"],"complete")
                self.assertEqual(c.post("/api/v1/search",json={"question":"support response minutes"}).json()["status"],"matched")
if __name__=="__main__":unittest.main()
