"""Explicit operator-only download of approved, pinned local model files."""
import hashlib, os, tempfile, urllib.request
from pathlib import Path
from .semantic import MODEL_SHA256,TOKENIZER_SHA256,model_dir

BASE="https://huggingface.co/sentence-transformers/all-MiniLM-L6-v2/resolve/1110a243fdf4706b3f48f1d95db1a4f5529b4d41/"
FILES=[("tokenizer.json","tokenizer.json",TOKENIZER_SHA256,2_000_000),("onnx/model_quint8_avx2.onnx","model.onnx",MODEL_SHA256,40_000_000)]
def install():
    root=model_dir();root.mkdir(parents=True,exist_ok=True)
    for remote,name,expected,limit in FILES:
        target=root/name
        if target.is_file() and hashlib.sha256(target.read_bytes()).hexdigest()==expected:continue
        handle,tmp=tempfile.mkstemp(prefix=".download-",dir=root);os.close(handle)
        try:
            h=hashlib.sha256();size=0
            with urllib.request.urlopen(BASE+remote,timeout=60) as response,open(tmp,"wb") as out:
                while chunk:=response.read(65536):
                    size+=len(chunk)
                    if size>limit:raise RuntimeError("Model download exceeds expected size.")
                    h.update(chunk);out.write(chunk)
            if h.hexdigest()!=expected:raise RuntimeError("Downloaded file checksum mismatch.")
            os.replace(tmp,target)
            print("Verified",name)
        finally:Path(tmp).unlink(missing_ok=True)
    print("Local embedding checkpoint ready.")
if __name__=="__main__":install()
