"""Local polyphonic monitoring. Only short channel messages cross the bridge."""
import queue
import threading
import numpy as np

import engine
import output_win
from library import F, must
from desktop.timbres import KITS
import equipment
from collections import Counter

BLOCK=384
CAP=32
TAIL=int(.095*F)

class Voices:
    def __init__(self,devices=None):
        self.devices=equipment.devices() if devices is None else devices
        self.keys=[]
        self.pedal=set()
        self.mod={}
        self.gain={}
        self.turn=0
        self.repeats=Counter()
        self.switches={}
        self.extra={}
        self.plugin=None
        self.events=[]
        self.pos=0

    def close(self):
        if self.plugin:self.plugin.close();self.plugin=None

    def feed(self,voice,status,pitch,value):
        op=status&240
        if voice not in engine.VOICES:
            if voice not in self.extra:
                device=self.devices.get(voice)
                must(device and device['kind']=='instrument','音源が見つかりません')
                self.extra[voice]=dict(device)
                if device['format'] in equipment.EXTERNAL:
                    self.plugin=equipment.Worker(device)
            if self.plugin:
                self.events.append((0,2 if op==176 else int(op==144 and value>0),pitch,value))
        ch=status&15
        if str(pitch) in self.extra.get(voice,{}).get('switches',{}) and op!=176:
            if op==144 and value:self.switches[voice,ch]=pitch
            return
        if op==176:
            if pitch==64:
                if value>=64:self.pedal.add(ch)
                else:
                    self.pedal.discard(ch)
                    for k in self.keys:
                        if k['ch']==ch and not k['down'] and k['tail'] is None:k['tail']=0
            if pitch==11:self.gain[ch]=value/127
            if pitch==1:self.mod[ch]=value/127
            return
        if op==144 and value:
            if len(self.keys)>=CAP:
                victim=next((x for x in self.keys if not x['down']),self.keys[0])
                self.keys.remove(victim)
            sw=self.switches.get((voice,ch),self.extra.get(voice,{}).get('defaultSwitch'))
            self.repeats[voice,pitch,sw]+=1
            self.turn=self.repeats[voice,pitch,sw]-1
            self.keys.append(dict(ch=ch,n=pitch,v=voice,vel=value,sw=sw,down=True,tail=None,
                                  drum=voice in KITS or voice in ('kit','taiko','timp') or self.extra.get(voice,{}).get('drum',False),pos=0,take=self.turn))
        else:
            for k in self.keys:
                if k['ch']==ch and k['n']==pitch and k['down']:
                    k['down']=False
                    if ch not in self.pedal and not k['drum']:k['tail']=0
                    break

    def render(self,count):
        y=np.zeros((count,2),'f')
        if self.plugin:
            y=self.plugin.process(y,self.pos,120,{},self.events).copy()
            self.events=[];self.pos+=count
        active=[]
        for k in self.keys:
            at=k['pos']
            ch=k['ch']
            if k['tail'] is None and at>=(2 if k['drum'] else 180)*F:k['tail']=0
            if self.plugin:
                if k['tail'] is None or k['tail']<TAIL:active.append(k)
                if k['tail'] is not None:k['tail']+=count
                continue
            extra=self.extra.get(k['v'])
            if extra and extra['format'] =='player':
                if 'monitor' not in k:
                    import library as lib
                    from desktop import live_voice
                    track=lib.track('Monitor',voice=k['v'])
                    track['notes']=[[0.,2. if k['v']=='live_lyric' else 6.,k['n'],k['vel'],0]]
                    tm=lib.Tempo(lib.create('Monitor'))
                    k['monitor']=live_voice.Voice(track,tm,extra)
                x=k['monitor'].render(at,count)
                y+=x*self.gain.get(ch,1) if k['tail'] is None else x*(self.gain.get(ch,1)*np.maximum(0,1-(k['tail']+np.arange(count))/TAIL)**2)[:,None]
                if k['tail'] is not None:k['tail']+=count
                k['pos']+=count
                if k['tail'] is None or k['tail']<TAIL:active.append(k)
                continue
            x=engine.pitched(k['v'],k['n'],181.,at,count,extra,{'_switch':k['sw']},vel=k['vel'],take=k['take'],stereo=bool(extra or k['v'] in engine.resonators.PATCHES))
            if x.ndim==1:x=x[:,None]
            if k['tail'] is not None:
                x=x*np.maximum(0,1-(k['tail']+np.arange(count))/TAIL)[:,None]**2
                k['tail']+=count
            if self.mod.get(ch):
                x=x*(1+.085*self.mod[ch]*np.sin((at+np.arange(count))*(2*np.pi*5.3/F))[:,None])
            y+=x*(.15*(k['vel']/100)**1.42*self.gain.get(ch,1))
            k['pos']+=count
            if k['tail'] is None or k['tail']<TAIL:active.append(k)
        self.keys=active
        np.tanh(y,out=y)
        return y

class Monitor:
    def __init__(self,devices):
        self.devices=devices
        self.events=queue.Queue(maxsize=2048)
        self.stop=threading.Event()
        self.error=None
        self.thread=threading.Thread(target=self.run,daemon=True,name='midi-live')

    def run(self):
        sink=voices=None
        try:
            voices=Voices(self.devices)
            sink=output_win.Output()
            while not self.stop.is_set():
                if not voices.keys:
                    event=self.events.get()
                    if event is None:break
                    voices.feed(*event)
                for _ in range(256):
                    try:event=self.events.get_nowait()
                    except queue.Empty:break
                    if event is None:return
                    voices.feed(*event)
                if voices.keys:
                    queued=sink.write(voices.render(BLOCK))
                    if queued>BLOCK*2:self.stop.wait((queued-BLOCK*2)/F)
        except Exception:
            self.error='試聴音を出力できません。Windowsの再生機器を確認してください。録音は続けられます。'
        finally:
            if voices:voices.close()
            if sink:sink.close()

    def close(self):
        self.stop.set()
        try:self.events.put_nowait(None)
        except queue.Full:pass
        self.thread.join(.65)

session=None
def command(data):
    global session
    if data.get('stop') is True:
        if session:session.close()
        session=None
        return {}
    if session and session.error:
        error=session.error
        session.close()
        session=None
        raise ValueError(error)
    if data.get('poll') is True:return {}
    devices=session.devices if session else equipment.devices()
    voice=data.get('voice')
    msg=data.get('msg')
    must(isinstance(voice,str) and (voice in engine.VOICES or
         devices.get(voice,{}).get('kind')=='instrument'),'登録済みの音源を選んでください。')
    must(isinstance(msg,list) and len(msg)==3 and all(type(x) is int for x in msg)
         and 0<=msg[1]<=127 and 0<=msg[2]<=127
         and ((msg[0]&~15) in (128,144) or ((msg[0]&~15)==176 and msg[1] in (1,11,64))),
         '未対応のMIDIメッセージです。')
    if not session:
        session=Monitor(devices)
        session.thread.start()
    try:session.events.put_nowait((voice,*msg))
    except queue.Full:
        session.close()
        session=None
        raise ValueError('入力が集中したため試聴を止めました。')
    return {}
