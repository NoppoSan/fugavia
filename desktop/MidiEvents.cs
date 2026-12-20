using System;
using System.Collections.Generic;
using System.Linq;
using System.Diagnostics;

namespace Fugavia {
// All timing and pairing is independent of WinRT and of UI refresh frequency.
sealed class MidiTake {
    static readonly int[] Pads={36,38,42,46,41,43,45,48,37,39,44,49,50,51,54,56};
    readonly Tempo tempo;
    readonly double origin;
    readonly Dictionary<int,Queue<L>> keys=new Dictionary<int,Queue<L>>();
    public readonly SortedDictionary<int,L> Notes=new SortedDictionary<int,L>();
    public readonly Dictionary<int,O> Automation=new Dictionary<int,O>();
    public int Count{get;private set;}
    public int Events{get;private set;}
    public bool Full{get;private set;}
    public MidiTake(Tempo map,double start){tempo=map;origin=tempo.Sec(start);}
    public static bool Decode(byte[] data,int channel,int padBase,out int n){
        n=0;
        if(data==null||data.Length!=3||data[1]>127||data[2]>127)return false;
        int kind=data[0]&240;
        if(channel>=0&&(data[0]&15)!=channel)return false;
        n=data[1];
        if(kind==176)return n==1||n==11||n==64;
        if(kind!=128&&kind!=144)return false;
        if(padBase>=0){
            int i=n-padBase;
            if(i<0||i>=Pads.Length)return false;
            n=Pads[i];
        }
        return true;
    }
    public void Feed(double seconds,int status,int n,int v){
        if(Full||seconds<0)return;
        double at=tempo.Beat(origin+seconds);
        if(at>999999||Count>=240000||Events>=149998||seconds>6400){Full=true;return;}
        int ch=status&15,kind=status&240,key=ch*128+n;
        if(kind==176){
            Events++;
            if(!Automation.ContainsKey(ch))Automation[ch]=new O();
            var cc=Automation[ch];var ctrl=n.ToString();
            if(!cc.ContainsKey(ctrl))cc[ctrl]=new L();
            cc.A(ctrl).Add(new L(at,v));return;
        }
        if(kind==144&&v>0){
            if(!keys.ContainsKey(key))keys[key]=new Queue<L>();
            if(!Notes.ContainsKey(ch))Notes[ch]=new L();
            L row=new L(at,.01,n,v,ch);
            Notes[ch].Add(row);keys[key].Enqueue(row);Count++;
        }else if(keys.ContainsKey(key)&&keys[key].Count>0){
            End(keys[key].Dequeue(),at);
        }
    }
    static void End(L row,double at){row[1]=Math.Max(.005,Math.Min(99999,at-row.N(0)));}
    public void Finish(double seconds){
        double at=Math.Min(1000000,tempo.Beat(origin+Math.Max(0,seconds)));
        foreach(var q in keys.Values)while(q.Count>0)End(q.Dequeue(),at);
        foreach(O cc in Automation.Values){
            L pedal=cc.A("64");
            if(pedal.Count>0&&pedal.Lines.Last().I(1)>=64)pedal.Add(new L(at,0));
        }
    }
}

sealed class MidiSignal {
    public double When;
    public byte[] Data;
    public MidiSignal(double seconds,int code,int key,int vel){
        When=seconds;Data=new byte[]{(byte)code,(byte)key,(byte)vel};
    }
    public static List<MidiSignal> Score(O track,Tempo tempo,double start,int channel){
        var list=new List<MidiSignal>();
        int ch=channel&15;
        double origin=tempo.Sec(start);
        foreach(L note in track.A("notes").Lines){
            double end=note.N(0)+note.N(1);
            if(end<=start)continue;
            list.Add(new MidiSignal(Math.Max(0,tempo.Sec(note.N(0))-origin),144+ch,note.I(2),note.I(3)));
            list.Add(new MidiSignal(tempo.Sec(end)-origin,128+ch,note.I(2),0));
        }
        if(list.Count==0)return list;
        double tail=list.Max(s=>s.When);
        foreach(int ctrl in new[]{1,11,64}){
            L previous=null;
            foreach(L point in track.D("cc").A(ctrl.ToString()).Lines){
                double at=tempo.Sec(point.N(0))-origin;
                if(at<=0)previous=point;
                else if(at<=tail)list.Add(new MidiSignal(at,176+ch,ctrl,point.I(1)));
            }
            if(previous!=null)list.Add(new MidiSignal(0,176+ch,ctrl,previous.I(1)));
        }
        // Release a previous attack before retriggering at the same instant.
        return list.OrderBy(s=>s.When).ThenBy(s=>(s.Data[0]&240)==144?1:0).ToList();
    }
}

// Remember exactly which notes this window has started, even for overlapping pitches.
sealed class MidiSender {
    readonly Action<byte[]> send;
    readonly int[] held=new int[128];
    readonly int channel;
    bool pedal;
    public MidiSender(Action<byte[]> write,int ch){send=write;channel=ch;}
    public void Play(byte[] msg){
        send(msg);
        int kind=msg[0]&240,pitch=msg[1];
        if(kind==144&&msg[2]>0)held[pitch]++;
        else if(kind==128||kind==144)held[pitch]=Math.Max(0,held[pitch]-1);
        else if(kind==176&&pitch==64)pedal=msg[2]>=64;
    }
    public void Stop(){
        if(pedal)try{send(new byte[]{(byte)(176+channel),64,0});}catch{}
        pedal=false;
        for(int i=0;i<held.Length;i++)while(held[i]>0){
            held[i]--;
            try{send(new byte[]{(byte)(128+channel),(byte)i,0});}catch{}
        }
    }
}
}
