"""WASAPI sink, isolated from the project and DSP. No microphone access."""
from library import APP,must
import subprocess,struct,threading,queue
def _pipe(proc,pending,done):
    try:
        while True:
            data=proc.stdout.read(4)
            if len(data)!=4:break
            done.put(struct.unpack('<I',data)[0])
            block=pending.get()
            if block is None:break
            proc.stdin.write(block);proc.stdin.flush()
    except OSError:pass
    finally:
        done.put(None)
        try:proc.stdin.close();proc.wait(timeout=.5)
        except Exception:proc.kill()
        proc.stdout.close()
def write_preview(sink, audio):
    """One native packet holds at most one second. Return the final queued frame count."""
    must(len(audio)>0)
    for pos in range(0,len(audio),44100):
        queued=sink.write(audio[pos:pos+44100])
    return queued

class Output:
    proc=None
    def __init__(self):
        self.pending=queue.Queue();self.done=queue.Queue()
        self.proc=subprocess.Popen([str(APP/'native/fugavia-output.exe')],stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,creationflags=subprocess.CREATE_NO_WINDOW)
        self.thread=threading.Thread(target=_pipe,args=(self.proc,self.pending,self.done),daemon=True)
        self.thread.start()
        self.size=self.receive()
    def receive(self):
        try:n=self.done.get(timeout=4)
        except queue.Empty:n=None
        if n is None:
            self.close()
            raise ValueError('Windows 出力を開始できません。既定の再生機器を確認するか、ブラウザ出力を選んでください')
        return n
    def write(self,audio,repeat=1):
        n=len(audio)*repeat
        must(0<n<=44100 and self.proc and self.proc.poll() is None,'再生機器を確認してください')
        self.pending.put(struct.pack('<I',n)+audio.tobytes()*repeat)
        return self.receive()
    def close(self):
        proc,self.proc=self.proc,None
        if proc:
            self.pending.put(None)
            self.thread.join(.5)
            if proc.poll() is None:proc.kill()
    def __del__(self):self.close()
