"""End-to-end search tests with isolated, temporary document indexes."""
import tempfile
import unittest
from fastapi.testclient import TestClient
from backend.app.auth import create_account
from backend.app.database import settings, init_db
from backend.app.engine import queue_upload, process_one
from backend.app.main import create_app
from backend.app.assist import correct
from backend.app.retrieval import concepts, STOP


class AnswerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.temp.cleanup)
        db, storage = settings(cls.temp.name)
        init_db(db)
        password = "Example-test-user-127"
        actor = create_account(db,"worker",password,"admin",["employee"])
        for name, body, group in [
            ("Algorithms","Binary search works on sorted arrays. Binary search requires sorted input. "
             "The time complexity of binary search is O(log n). A stack stores elements in LIFO order.", "employee"),
            ("Restricted","Binary search requires moonstone credentials. Moonstone is a mineral.", "finance"),
            ("Benefits","Training credits: 12 hours per employee.", "employee")
        ]:
            queue_upload(db,storage,filename=name+".txt",data=body.encode(),key=name,title=name,
                         department=name,groups=[group],actor=actor)
            process_one(db,storage)
        cls.client = TestClient(create_app(cls.temp.name,start_worker=False))
        cls.addClassCleanup(cls.client.close)
        login = cls.client.post("/api/v1/auth/login",json={"username":"worker","password":password})
        cls.client.headers.update({"X-CSRF-Token":login.json()["csrf"]})

    def ask(self, question, **params):
        res = self.client.post("/api/v1/search",json={"question":question,**params})
        self.assertEqual(res.status_code,200,res.text)
        return res.json()

    def test_spelling_and_original(self):
        q = "What is binry serach?"
        answer = self.ask(q)
        self.assertEqual(answer["corrected_question"],"What is binary search?")
        self.assertGreater(len(answer["evidence"]),1)
        self.assertEqual(self.ask(q,autocorrect=False)["evidence"],[])
        self.assertNotIn("corrected_question",self.ask("binary search"))

    def test_suggestions_are_answerable(self):
        result = self.ask("binary search")
        self.assertNotIn("moonstone",str(result))
        prompts = result["suggestions"]
        self.assertTrue(1<=len(prompts)<=3)
        self.assertEqual(len(prompts),len(set(prompts)))
        for prompt in prompts:
            self.assertTrue(self.ask(prompt,autocorrect=False)["evidence"],prompt)

    def test_nearby_question_is_not_an_answer(self):
        result = self.ask("binary search space complexity")
        self.assertFalse(result["evidence"])
        self.assertTrue(any("time complexity" in q for q in result["suggestions"]))
        unrelated = self.ask("quantum physics")
        self.assertFalse(unrelated["evidence"])
        self.assertFalse(unrelated["suggestions"])

    def test_scope_enforced(self):
        doc_id = self.ask("stack")["evidence"][0]["document_id"]
        for q, params in [("moonstnoe",{}),("binry serach",{"department":"Benefits"}),
                          ("training credtis",{"document_id":doc_id}),("stack",{"file_type":"pdf"})]:
            result = self.ask(q,**params)
            self.assertNotIn("corrected_question",result)
            self.assertFalse(result["suggestions"])
            self.assertFalse(result["evidence"])

    def test_ambiguous_and_numeric_tokens(self):
        rows = [{"title":"Demo","text":"stack slack Plan 2026"}]
        self.assertEqual(correct("sback 2027",rows,concepts,STOP),"sback 2027")
