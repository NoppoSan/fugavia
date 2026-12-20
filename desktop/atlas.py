"""Fill gaps in a transcription with pitch estimates. Never persist the input audio."""
import math
import numpy as np
from scipy import fft
from library import F

def fill(notes,x,percussion):
    # Cover audible attacks missed by the note model. Label weak, spectral estimates separately.
    total=len(x)
    level=1e-5
    for i in range(0,total,F):level=max(level,float(np.max(abs(x[i:i+F]))))
    more=[]
    end=0
    for start,stop,_,_ in sorted(notes)+[[total/F,total/F,0,0]]:
        a=int(end*F);b=int(start*F)
        while b-a>int(.093*F):
            z=min(b,a+int(.46*F))
            chunk=x[a:z].mean(axis=1)
            peak=float(np.max(abs(chunk)))
            if peak>max(.0008,level*.016):
                loud=np.flatnonzero(abs(chunk)>peak*.12)
                if loud.size:
                    q=max(0,int(loud[0])-300)
                    if len(chunk)-q>.032*F:
                        y=chunk[q:q+8192]
                        power=abs(fft.rfft(y*np.hanning(len(y)),8192))
                        k=round(69+12*math.log2((np.argmax(power[6:520])+6)*F/8192/440))
                        if percussion:k=36 if k<50 else 38 if k<78 else 46
                        more.append([(a+q)/F,z/F,int(np.clip(k,21,108)),int(np.clip(24+68*np.sqrt(peak/level),24,99))])
            a=z
        end=max(end,stop)
    return sorted(notes+more),len(more)
