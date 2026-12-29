"""Local speech I/O. No browser cloud speech API and no audio retention."""
import ctypes,ctypes.util,io,json,os,platform,shutil,subprocess,tempfile,threading,wave
from pathlib import Path
MODEL_LOCK=threading.RLock()
MODELS={}
MAX_AUDIO=2*1024*1024
MAX_SECONDS=45
def model_path():
    return Path(os.environ.get("VAULT_VOSK_MODEL","models/vosk-model-small-en-us-0.15")).resolve()

def voice_status():
    system=platform.system()
    tts=(system=="Windows" or bool(shutil.which("espeak-ng") or shutil.which("espeak") or ctypes.util.find_library("flite")))
    return {"recognition_ready":(model_path()/"am").is_dir(),"speech_ready":tts,"offline":True,"max_seconds":MAX_SECONDS,"model":model_path().name}

def validate_audio(raw):
    if len(raw)>MAX_AUDIO:raise ValueError("Audio exceeds local limit.")
    try:
        with wave.open(io.BytesIO(raw),"rb") as wav:
            if wav.getnchannels()!=1 or wav.getsampwidth()!=2 or wav.getframerate()!=16000 or wav.getcomptype()!="NONE":
                raise ValueError("Audio must be mono PCM WAV, 16-bit, 16000 Hz.")
            if wav.getnframes()<1600 or wav.getnframes()>MAX_SECONDS*16000:
                raise ValueError("Record between 0.1 and 45 seconds.")
            data=wav.readframes(wav.getnframes())
            if len(data)!=wav.getnframes()*2:raise ValueError("Incomplete audio recording.")
            return data
    except (wave.Error,EOFError):raise ValueError("Invalid WAV recording.")

def transcribe(raw):
    pcm=validate_audio(raw)
    path=model_path()
    if not (path/"am").is_dir():raise RuntimeError("Offline recognition model is missing. Run Setup-Voice-Windows.cmd or set VAULT_VOSK_MODEL.")
    from vosk import Model,KaldiRecognizer,SetLogLevel
    with MODEL_LOCK:
        if str(path) not in MODELS:
            SetLogLevel(-1);MODELS[str(path)]=Model(str(path))
        rec=KaldiRecognizer(MODELS[str(path)],16000)
        result=[]
        for i in range(0,len(pcm),8000):
            if rec.AcceptWaveform(pcm[i:i+8000]):result.append(json.loads(rec.Result()).get("text",""))
        result.append(json.loads(rec.FinalResult()).get("text",""))
    return " ".join(filter(None,result)).strip()[:500]

def synthesize(text):
    text=text.strip()
    if not 1<=len(text)<=2200:raise ValueError("Speech text must contain 1–2200 characters.")
    with tempfile.TemporaryDirectory() as tmp:
        root=Path(tmp);inp=root/"speech.txt";out=root/"speech.wav";inp.write_text(text,encoding="utf-8")
        if platform.system()=="Windows":
            script="$ErrorActionPreference='Stop'; Add-Type -AssemblyName System.Speech; $s=New-Object System.Speech.Synthesis.SpeechSynthesizer; try { $s.SetOutputToWaveFile($env:VAULT_TTS_OUT); $s.Speak([IO.File]::ReadAllText($env:VAULT_TTS_IN)) } finally { $s.Dispose() }"
            env={**os.environ,"VAULT_TTS_IN":str(inp),"VAULT_TTS_OUT":str(out)}
            subprocess.run(["powershell.exe","-NoProfile","-NonInteractive","-Command",script],env=env,check=True,capture_output=True,timeout=30)
        elif speech:=shutil.which("espeak-ng") or shutil.which("espeak"):
            subprocess.run([speech,"-w",str(out),"-f",str(inp)],check=True,capture_output=True,timeout=30)
        elif ctypes.util.find_library("flite"):
            # Standard offline Flite library (Linux). No external process or API.
            with MODEL_LOCK:
                core=ctypes.CDLL(ctypes.util.find_library("flite"),mode=ctypes.RTLD_GLOBAL)
                voice=ctypes.CDLL(ctypes.util.find_library("flite_cmu_us_slt"),mode=ctypes.RTLD_GLOBAL)
                core.flite_init()
                voice.register_cmu_us_slt.argtypes=[ctypes.c_char_p];voice.register_cmu_us_slt.restype=ctypes.c_void_p
                v=voice.register_cmu_us_slt(None)
                if not v:raise RuntimeError("Local Flite voice unavailable.")
                core.flite_text_to_speech.argtypes=[ctypes.c_char_p,ctypes.c_void_p,ctypes.c_char_p];core.flite_text_to_speech.restype=ctypes.c_float
                core.flite_text_to_speech(text.encode(),v,os.fsencode(out))
        else:raise RuntimeError("Install an offline operating-system text-to-speech voice.")
        if not out.is_file() or out.stat().st_size<44:raise RuntimeError("Local speech engine did not produce audio.")
        return out.read_bytes()
