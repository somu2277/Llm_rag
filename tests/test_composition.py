"""Deterministic multi-passage answers with complete citation and permission checks."""
import tempfile,unittest
from fastapi.testclient import TestClient
from backend.app.answering import compose_answer,decompose
from backend.app.auth import create_account
from backend.app.database import settings,init_db,connect
from backend.app.engine import queue_upload,process_one
from backend.app.main import create_app

PW="Synthetic-composer-test-123"
def whole_text(result):
    return "\n".join("".join(s["text"] for s in p) for p in result["answer"]["paragraphs"])
def item(text,doc=1,title="Algorithms",locator="Page 1"):
    return {"text":text,"document_id":doc,"title":title,"version":1,"locator":locator}
class CompositionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp=tempfile.TemporaryDirectory();cls.addClassCleanup(cls.tmp.cleanup)
        db,storage=settings(cls.tmp.name);init_db(db)
        uid=create_account(db,"admin",PW,"admin",["employee"])
        for key,body,group in [
          ("Algorithms","Binary search works on sorted arrays. Binary search requires sorted input.\nThe time complexity of binary search is O(log n).\nA stack stores elements in LIFO order.","employee"),
          ("Vault","VaultSearch stores documents locally. It ranks document chunks before showing evidence. This system displays source citations.","employee"),
          ("Annual","Annual leave is 18 days per calendar year.","employee"),
          ("OtherAnnual","Annual leave is 20 days per calendar year.","employee"),
          ("Confidential","Binary search security code is secret moonstone. VaultSearch internal access keys are restricted.","finance")]:
            queue_upload(db,storage,filename=key+".txt",data=body.encode(),key=key,title=key,department="General",groups=[group],actor=uid);process_one(db,storage)
        with connect(db) as c:cls.ids={row["source_key"]:row["id"] for row in c.execute("SELECT source_key,id FROM documents")}
        cls.client=TestClient(create_app(cls.tmp.name,start_worker=False));cls.addClassCleanup(cls.client.close)
        login=cls.client.post("/api/v1/auth/login",json={"username":"admin","password":PW});cls.client.headers.update({"X-CSRF-Token":login.json()["csrf"]})
    def ask(self,q,**kw):
        r=self.client.post("/api/v1/search",json={"question":q,"limit":8,**kw});self.assertEqual(r.status_code,200,r.text);return r.json()
    def test_compose_same_subject(self):
        answer=compose_answer("Explain binary search",[item("Binary search works on sorted arrays."),item("Binary search requires sorted input.")])
        p=answer["paragraphs"][0]
        self.assertEqual("".join(x["text"] for x in p),"Binary search works on sorted arrays and requires sorted input.")
        self.assertEqual([x["citations"] for x in p],[[1],[2]])
    def test_multi_part_retrieval(self):
        q="What is binary search and its time complexity?"
        r=self.ask(q,document_id=self.ids["Algorithms"])
        self.assertEqual(r["status"],"matched")
        text=whole_text(r)
        self.assertIn("sorted arrays",text)
        self.assertIn("O(log n)",text)
        self.assertIn("Its time complexity",text)
        self.assertFalse(r["answer"]["partial"],r)
        self.assertNotIn("moonstone",str(r))
        for p in r["answer"]["paragraphs"]:
            for part in p:
                self.assertTrue(all(1<=i<=len(r["evidence"]) for i in part["citations"]))
    def test_adjacent_context_not_keyword_sentence(self):
        r=self.ask("Explain VaultSearch",document_id=self.ids["Vault"])
        text=whole_text(r)
        self.assertIn("stores documents locally",text)
        self.assertIn("ranks document chunks",text)
        self.assertIn("displays source citations",text)
        self.assertTrue(any(x.get("evidence_type")=="adjacent_context" for x in r["evidence"]))
        self.assertNotIn("restricted",text)
    def test_partial_composite(self):
        r=self.ask("What is binary search and what is quantum teleportation?",document_id=self.ids["Algorithms"])
        self.assertTrue(r["answer"]["partial"])
        self.assertTrue(any("quantum" in x.lower() for x in r["answer"]["unanswered_parts"]))
        self.assertNotIn("teleportation",whole_text(r))
    def test_conflicting_numeric_values(self):
        r=self.ask("How many days of annual leave?")
        self.assertTrue(r["answer"]["multiple_values"])
        text=whole_text(r)
        self.assertIn("Annual states:",text)
        self.assertIn("OtherAnnual states:",text)
        self.assertIn("18 days",text);self.assertIn("20 days",text)
    def test_duplicate_facts_retain_citations(self):
        r=compose_answer("Explain training",[item("Training is required annually.",1,"Policy A"),item("Training is required annually.",2,"Policy B")])
        self.assertEqual(len(r["paragraphs"][0]),1)
        self.assertEqual(r["paragraphs"][0][0]["citations"],[1,2])
    def test_table_to_sentence(self):
        r=compose_answer("What are the meal allowance details?",[item("Item: Internet; Amount: 750 INR; Period: Monthly",1,"Benefits","Page 2, Table 1, Row 2")])
        self.assertEqual(r["paragraphs"][0][0]["text"],"For Internet, the amount is 750 INR and the period is Monthly.")
        self.assertEqual(r["paragraphs"][0][0]["citations"],[1])
    def test_no_fabrication_or_context_leak(self):
        r=self.ask("What is the moonstone security code?")
        self.assertFalse(r["answer"])
        self.assertFalse(r["evidence"]);self.assertNotIn("secret moonstone",str(r))
        r=self.ask("What is the space complexity of binary search?",document_id=self.ids["Algorithms"])
        self.assertFalse(r["answer"])
        self.assertFalse(r["evidence"])
    def test_simple_question_not_overdecomposed(self):
        self.assertEqual(decompose("Explain research and development"),["Explain research and development"])

if __name__=="__main__":unittest.main()
