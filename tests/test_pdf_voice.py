import io,os,tempfile,unittest,wave
from pathlib import Path
from fastapi.testclient import TestClient
from backend.app.database import settings,connect,init_db
from backend.app.cli import demo,drain
from backend.app.auth import create_account
from backend.app.engine import queue_upload,process_one,retire
from backend.app.main import create_app
from backend.app.retrieval import search
from backend.app.vectors import client,count,COLLECTION,reconcile,sparse
from backend.app.voice import synthesize,transcribe,validate_audio,voice_status
from backend.app.parsers import extract
PW="Test-PDF-Password-12345"

def wav_sample(sec=1):
    buf=io.BytesIO()
    with wave.open(buf,"wb") as w:w.setnchannels(1);w.setsampwidth(2);w.setframerate(16000);w.writeframes(b"\x00\x00"*int(16000*sec))
    return buf.getvalue()

class PDFVoiceTests(unittest.TestCase):
    def setUp(self):
        self.t=tempfile.TemporaryDirectory();self.root=Path(self.t.name)
        self.db,self.storage=settings(self.root);init_db(self.db)
        self.user=create_account(self.db,"admin",PW,"admin",["employee"])
        self.c=TestClient(create_app(self.root,start_worker=False))
        r=self.c.post("/api/v1/auth/login",json={"username":"admin","password":PW});self.c.headers.update({"X-CSRF-Token":r.json()["csrf"]})
    def tearDown(self):self.c.close();self.t.cleanup()
    def test_pdf_upload_and_vector_citation(self):
        pdf=Path(__file__).parent/"fixtures"/"example_training_policy.pdf"
        r=self.c.post("/api/v1/admin/documents",data={"source_key":"training","title":"Training Policy","department":"HR","groups":"employee"},files={"file":(pdf.name,pdf.read_bytes(),"application/pdf")})
        self.assertEqual(r.status_code,202);process_one(self.db,self.storage)
        self.assertGreater(count(self.db),0)
        with client(self.db) as vc:
            pts,_=vc.scroll(COLLECTION,limit=10,with_payload=True,with_vectors=True)
            self.assertTrue(any("12 hours" in p.payload["text"] for p in pts));self.assertIn("lexical",pts[0].vector)
        result=self.c.post("/api/v1/search",json={"question":"training credits hours"}).json()
        self.assertIn(result["retrieval"],{"qdrant_sparse_plus_bm25","qdrant_semantic_sparse_plus_bm25"})
        self.assertEqual(result["evidence"][0]["locator"],"Page 1")
        self.assertIn("12 hours",result["evidence"][0]["text"])
        doc=result["evidence"][0]["document_id"]
        self.assertEqual(self.c.post("/api/v1/search",json={"question":"training credits hours","document_id":doc}).json()["status"],"matched")
        self.assertEqual(self.c.post("/api/v1/search",json={"question":"training credits hours","document_id":99999}).json()["evidence"],[])
        self.assertTrue(retire(self.db,doc,self.user));self.assertEqual(count(self.db),0)
    def test_reconcile(self):
        pdf=Path(__file__).parent/"fixtures"/"example_training_policy.pdf"
        queue_upload(self.db,self.storage,filename=pdf.name,data=pdf.read_bytes(),key="a",title="Training",department="HR",groups=["employee"],actor=self.user);drain(self.db,self.storage)
        with client(self.db) as c:c.delete_collection(COLLECTION)
        self.assertEqual(reconcile(self.db)["points"],1)
        self.assertEqual(search(self.db,"training credits hours",groups=["employee"])["status"],"matched")
    def test_wav_validation(self):
        self.assertEqual(len(validate_audio(wav_sample())),32000)
        with self.assertRaises(ValueError):validate_audio(b"not-a-wave")
    def test_voice_auth_and_status(self):
        self.assertEqual(TestClient(create_app(self.root,start_worker=False)).get("/api/v1/voice/status").status_code,401)
        self.assertEqual(self.c.get("/api/v1/voice/status").json()["offline"],True)
        self.assertEqual(self.c.post("/api/v1/voice/transcribe",files={"audio":("bad.wav",b"bogus","audio/wav")}).status_code,422)
    @unittest.skipUnless(voice_status()["speech_ready"],"Offline speech engine not available")
    def test_local_speech_audio(self):
        a=self.c.post("/api/v1/voice/speak",json={"text":"Training credits are twelve hours per employee."});self.assertEqual(a.status_code,200,a.text[:120] if a.status_code!=200 else "")
        self.assertEqual(a.content[:4],b"RIFF")
        self.assertEqual(a.headers["content-type"],"audio/wav")
        with wave.open(io.BytesIO(a.content),"rb") as w:self.assertGreater(w.getnframes(),0)
    @unittest.skipUnless(voice_status()["recognition_ready"] and voice_status()["speech_ready"],"Optional offline Vosk model or speech engine not installed")
    def test_real_offline_transcription(self):
        # Synthesize a public synthetic phrase locally, then transcribe its PCM using Vosk.
        raw=synthesize("annual leave policy")
        import numpy as np
        with wave.open(io.BytesIO(raw),"rb") as w:
            rate=w.getframerate();samples=np.frombuffer(w.readframes(w.getnframes()),dtype="<i2")
        out=np.interp(np.arange(int(len(samples)*16000/rate))*rate/16000,np.arange(len(samples)),samples).astype("<i2")
        b=io.BytesIO()
        with wave.open(b,"wb") as w:w.setnchannels(1);w.setsampwidth(2);w.setframerate(16000);w.writeframes(out.tobytes())
        result=self.c.post("/api/v1/voice/transcribe",files={"audio":("question.wav",b.getvalue(),"audio/wav")});self.assertEqual(result.status_code,200,result.text)
        self.assertTrue(result.json()["text"].strip(),result.json())
        print("Offline Vosk transcription:",result.json()["text"])
if __name__=="__main__":unittest.main()
