"""Windows input selection, 44.1 kHz PCM16 mono/stereo. Only opened on Record."""
import ctypes as c
import threading,io,wave,time
from ctypes import wintypes as w
class Format(c.Structure):
    _pack_=1
    _fields_=[('tag',w.WORD),('channels',w.WORD),('rate',w.DWORD),('avg',w.DWORD),('block',w.WORD),('bits',w.WORD),('extra',w.WORD)]
class Header(c.Structure):
    _fields_=[('data',c.c_void_p),('length',w.DWORD),('recorded',w.DWORD),('user',c.c_size_t),('flags',w.DWORD),('loops',w.DWORD),('next',c.c_void_p),('reserved',c.c_size_t)]
class InputCaps(c.Structure):
    _fields_=[('mid',w.WORD),('pid',w.WORD),('version',w.DWORD),('name',w.WCHAR*32),
              ('formats',w.DWORD),('channels',w.WORD),('reserved',w.WORD)]

def inputs():
    """Read capabilities only; do not open an endpoint or capture audio."""
    dll=c.WinDLL('winmm',winmode=0x800)
    result=[dict(index=-1,name='Windows の既定入力')]
    for index in range(dll.waveInGetNumDevs()):
        info=InputCaps()
        if not dll.waveInGetDevCapsW(c.c_size_t(index),c.byref(info),c.sizeof(info)):
            result.append(dict(index=index,name=info.name))
    return result

def pcm(channels):
    if type(channels) is not int or channels not in (1,2):raise ValueError('モノラルかステレオを選択してください。')
    return Format(1,channels,44100,88200*channels,2*channels,16,0)

def wav(data,channels):
    buf=io.BytesIO()
    with wave.open(buf,'wb') as f:
        f.setparams((channels,2,44100,0,'NONE','NONE'));f.writeframes(data)
    return buf.getvalue()

def check(code):
    if code:raise ValueError('録音機器の接続とWindowsのマイク設定を確認してください（'+str(code)+'）')
class Recording:
    def __init__(self,index=-1,channels=1,name=None):
        f=pcm(channels)
        if type(index) is not int or not any(x['index']==index and (x['name']==name or (index==-1 and name is None)) for x in inputs()):
            raise ValueError('録音機器が変わりました。入力を選び直してください。')
        self.channels=channels
        self.dll=c.WinDLL('winmm',winmode=0x800)
        self.handle=w.HANDLE()
        self.data=bytearray()
        self.error=None
        self.stop=threading.Event()
        self.buffers=[];self.heads=[];self.idx=0
        check(self.dll.waveInOpen(c.byref(self.handle),w.UINT(index),c.byref(f),0,0,0))
        try:
            for _ in range(12):
                buf=c.create_string_buffer(17640);self.buffers.append(buf)
                h=Header(c.addressof(buf),17640)
                check(self.call('PrepareHeader',h));self.heads.append(h)
                check(self.call('AddBuffer',h))
            check(self.dll.waveInStart(self.handle))
            self.thread=threading.Thread(target=self._capture,daemon=True);self.thread.start()
        except Exception:self._release();raise
    def call(self,name,h):return getattr(self.dll,'waveIn'+name)(self.handle,c.byref(h),c.sizeof(h))
    def read(self,final=False):
        for _ in self.heads:
            h=self.heads[self.idx]
            if not h.flags&1:break
            if h.recorded:self.data+=c.string_at(h.data,h.recorded)
            h.recorded=0
            self.idx=(self.idx+1)%len(self.heads)
            if not final:check(self.call('AddBuffer',h))
    def _capture(self):
        try:
            while not self.stop.wait(.024):
                self.read()
                if len(self.data)>540000000:raise ValueError('録音は540 MBまでです')
        except Exception as exc:self.error=exc
    def _release(self):
        self.dll.waveInReset(self.handle)
        for h in self.heads:self.call('UnprepareHeader',h)
        self.dll.waveInClose(self.handle)
    def finish(self):
        self.stop.set();self.thread.join()
        try:
            self.dll.waveInStop(self.handle);self.dll.waveInReset(self.handle)
            self.read(True)
        finally:self._release()
        if self.error:raise self.error
        if not self.data:raise ValueError('録音データがありません')
        return wav(self.data,self.channels)
