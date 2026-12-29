"""Optional local quantized MiniLM embedding encoder. No network at runtime."""
from dataclasses import dataclass
from pathlib import Path
import hashlib, os, threading

MODEL_ID="sentence-transformers/all-MiniLM-L6-v2"
DIM=384
MODEL_SHA256="b941bf19f1f1283680f449fa6a7336bb5600bdcd5f84d10ddc5cd72218a0fd21"
TOKENIZER_SHA256="be50c3628f2bf5bb5e3a7f17b1f74611b2561a3a27eeab05e5aa30f411572037"
LOCK=threading.RLock()
_state={}
def model_dir():return Path(os.environ.get("VAULT_SEMANTIC_MODEL","models/minilm-l6-v2")).resolve()
def configured():
    p=model_dir()
    return (p/"model.onnx").is_file() and (p/"tokenizer.json").is_file()

@dataclass
class Encoder:
    session:object
    tokenizer:object
    names:set
    def encode(self,texts):
        import numpy as np
        result=[]
        with LOCK:
            for start in range(0,len(texts),16):
                batch=self.tokenizer.encode_batch([str(t)[:16000] for t in texts[start:start+16]])
                ids=np.asarray([e.ids for e in batch],dtype=np.int64)
                mask=np.asarray([e.attention_mask for e in batch],dtype=np.int64)
                types=np.asarray([e.type_ids for e in batch],dtype=np.int64)
                supplied={"input_ids":ids,"attention_mask":mask,"token_type_ids":types}
                output=self.session.run(None,{k:v for k,v in supplied.items() if k in self.names})[0]
                if output.ndim!=3 or output.shape[-1]!=DIM:raise ValueError("Unexpected local model tensor.")
                pooled=(output*mask[:,:,None]).sum(axis=1)/np.maximum(mask.sum(axis=1,keepdims=True),1)
                pooled/=np.maximum(np.linalg.norm(pooled,axis=1,keepdims=True),1e-12)
                if not np.isfinite(pooled).all():raise ValueError("Invalid local embedding values.")
                result.extend(pooled.astype("float32").tolist())
        return result

def encoder():
    if not configured():return None
    path=model_dir()
    key=str(path)
    with LOCK:
        if key in _state:return _state[key]
        try:
            import onnxruntime as ort
            ort.disable_telemetry_events()
            from tokenizers import Tokenizer
            # Only use the approved, exact checkpoint downloaded during setup.
            for file,expected in [(path/"model.onnx",MODEL_SHA256),(path/"tokenizer.json",TOKENIZER_SHA256)]:
                actual=hashlib.sha256(file.read_bytes()).hexdigest()
                if actual!=expected:raise ValueError("Model checksum mismatch.")
            options=ort.SessionOptions();options.intra_op_num_threads=2;options.inter_op_num_threads=1
            session=ort.InferenceSession(str(path/"model.onnx"),sess_options=options,providers=["CPUExecutionProvider"])
            tokenizer=Tokenizer.from_file(str(path/"tokenizer.json"))
            tokenizer.enable_truncation(max_length=256);tokenizer.enable_padding(pad_id=tokenizer.token_to_id("[PAD]") or 0,pad_token="[PAD]")
            names={x.name for x in session.get_inputs()}
            if not {"input_ids","attention_mask"}<=names or names-{"input_ids","attention_mask","token_type_ids"}:
                raise ValueError("Unexpected encoder inputs.")
            _state[key]=Encoder(session,tokenizer,names)
        except Exception:
            # Fail closed to lexical retrieval; never auto-fetch weights or call a cloud model.
            _state[key]=None
        return _state[key]

def status():
    if not configured():return {"ready":False,"mode":"lexical","reason":"Install the optional local embedding model to enable semantic retrieval."}
    if encoder() is None:return {"ready":False,"mode":"lexical","reason":"Local model unavailable or checksum/dependency check failed. See setup instructions."}
    return {"ready":True,"mode":"semantic_hybrid","model":MODEL_ID,"dimensions":DIM,"offline":True}
