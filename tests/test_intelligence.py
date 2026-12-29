"""Regression tests for table analysis, comparisons, and optional real semantic retrieval."""
import os,tempfile,unittest
from pathlib import Path
from fastapi.testclient import TestClient
from backend.app.auth import create_account
from backend.app.database import settings,init_db
from backend.app.engine import queue_upload,process_one
from backend.app.main import create_app
from backend.app.intelligence import pdf_tables
from backend.app.semantic import configured,encoder
from backend.app.vectors import semantic_index_status,reconcile
from backend.app.retrieval import search

PW="Synthetic-intelligence-test-123"
class IntelligenceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp=tempfile.TemporaryDirectory();cls.addClassCleanup(cls.temp.cleanup)
        cls.db,storage=settings(cls.temp.name);init_db(cls.db)
        actor=create_account(cls.db,"admin",PW,"admin",["employee"])
        cls.ids={}
        table=Path(__file__).parent/"fixtures"/"example_benefits_table.pdf"
        for key,filename,raw,title,group in [
            ("benefits",table.name,table.read_bytes(),"Benefits schedule","employee"),
            ("training","training.txt",b"Training credits: 12 hours per employee. Employees attend approved learning sessions.","Training","employee"),
            ("baseline","baseline.txt",b"Training credits: 8 hours per employee.","Baseline","employee"),
            ("restricted","restricted.txt",b"Training credits: confidential 99 hours per employee.","Confidential Finance","finance")
        ]:
            queue_upload(cls.db,storage,filename=filename,data=raw,key=key,title=title,department="HR",groups=[group],actor=actor);process_one(cls.db,storage)
        from backend.app.database import connect
        with connect(cls.db) as db:cls.ids={r["source_key"]:r["id"] for r in db.execute("SELECT id,source_key FROM documents")}
        cls.client=TestClient(create_app(cls.temp.name,start_worker=False));cls.addClassCleanup(cls.client.close)
        login=cls.client.post("/api/v1/auth/login",json={"username":"admin","password":PW});cls.client.headers.update({"X-CSRF-Token":login.json()["csrf"]})

    def test_pdf_table_exact_cells(self):
        path=Path(__file__).parent/"fixtures"/"example_benefits_table.pdf"
        tables=pdf_tables(path.read_bytes())["tables"]
        self.assertEqual(tables[0]["headers"],["Item","Amount","Period"])
        self.assertEqual(tables[0]["rows"][0]["cells"],["Internet","750 INR","Monthly"])
        self.assertEqual(tables[0]["page"],1)

    def test_table_index_and_overview(self):
        response=self.client.get(f"/api/v1/documents/{self.ids['benefits']}/analysis")
        self.assertEqual(response.status_code,200,response.text)
        analysis=response.json();self.assertTrue(analysis["tables"])
        self.assertTrue(analysis["overview"])
        answer=self.client.post("/api/v1/search",json={"question":"internet amount period","document_id":self.ids["benefits"]}).json()
        self.assertTrue(answer["evidence"],answer)
        self.assertTrue(any("750 INR" in row["text"] and "Table 1" in row["locator"] for row in answer["evidence"]),answer)

    def test_compare_direct_evidence(self):
        r=self.client.post("/api/v1/documents/compare",json={"question":"training credits hours","document_ids":[self.ids["training"],self.ids["baseline"]]})
        self.assertEqual(r.status_code,200,r.text)
        docs=r.json()["documents"]
        self.assertIn("12 hours",str(docs[0]["evidence"]))
        self.assertIn("8 hours",str(docs[1]["evidence"]))
        self.assertEqual(docs[0]["evidence"][0]["document_id"],self.ids["training"])
        self.assertIn("not inferred",r.json()["notice"])

    def test_analysis_and_compare_acl(self):
        self.assertEqual(self.client.get(f"/api/v1/documents/{self.ids['restricted']}/analysis").status_code,404)
        r=self.client.post("/api/v1/documents/compare",json={"question":"training credits","document_ids":[self.ids["training"],self.ids["restricted"]]})
        self.assertEqual(r.status_code,404)
        self.assertNotIn("99 hours",r.text)

    def test_compare_needs_unique_ids(self):
        r=self.client.post("/api/v1/documents/compare",json={"question":"training credits","document_ids":[self.ids["training"],self.ids["training"]]})
        self.assertEqual(r.status_code,422)

    def test_semantic_status(self):
        r=self.client.get("/api/v1/semantic/status");self.assertEqual(r.status_code,200)
        self.assertIn("ready",r.json());self.assertNotIn("path",r.json())

    @unittest.skipUnless(configured(),"Optional local MiniLM assets not installed")
    def test_real_semantic_paraphrase_and_access(self):
        self.assertIsNotNone(encoder())
        reconcile(self.db)
        status=semantic_index_status(self.db);self.assertTrue(status["ready"]);self.assertGreater(status["points"],0)
        r=self.client.post("/api/v1/search",json={"question":"How much training time do employees receive?","document_id":self.ids["training"]}).json()
        self.assertTrue(r["semantic_active"])
        self.assertFalse(r["evidence"],"Paraphrase must not be presented as a proven exact answer.")
        self.assertTrue(r["related_evidence"],r)
        self.assertIn("12 hours",r["related_evidence"][0]["text"])
        self.assertNotIn("99 hours",str(r))
        denied=self.client.post("/api/v1/search",json={"question":"How much training time do employees receive?","document_id":self.ids["restricted"]}).json()
        self.assertFalse(denied["evidence"]);self.assertFalse(denied.get("related_evidence"))
        unrelated=self.client.post("/api/v1/search",json={"question":"What is the orbital period of Neptune?"}).json()
        self.assertFalse(unrelated["evidence"]);self.assertFalse(unrelated["related_evidence"])
if __name__=="__main__":unittest.main()
