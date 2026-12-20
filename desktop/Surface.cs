using System;
using System.IO;
using System.Text;
using System.Linq;
using System.Collections.Generic;
using System.Threading.Tasks;
using System.Globalization;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Controls.Primitives;
using System.Windows.Input;
using System.Windows.Media;
using System.Windows.Media.Imaging;
using System.Windows.Threading;
using System.Windows.Interop;
using System.Runtime.InteropServices;
using Microsoft.Win32;
using Brush=System.Windows.Media.Brush;
using Button=System.Windows.Controls.Button;
using System.Diagnostics;
namespace Fugavia {
partial class Studio {

    const double Rail=206,Ruler=33,CCHeight=40;
    class Surface:FrameworkElement {
        public readonly bool Piano;
        readonly Studio app;
        public Surface(Studio parent,bool piano){
            app=parent;Piano=piano;ClipToBounds=true;Focusable=true;SnapsToDevicePixels=true;
            MouseDown+=(o,e)=>{Focus();app.PointerDown(this,e);};MouseMove+=(o,e)=>app.PointerMove(this,e);
            MouseUp+=(o,e)=>app.PointerUp(this,e);MouseWheel+=(o,e)=>app.Wheel(this,e);
            LostMouseCapture+=delegate{app.EndDrag();};
        }
        protected override void OnRender(DrawingContext context){base.OnRender(context);app.Paint(this,context);}
    }
    sealed class Wave {public byte[] bins;public double length;}
    Dictionary<string,Wave> peaks=new Dictionary<string,Wave>();
    HashSet<string> waiting=new HashSet<string>();
    int generation;
    async void QueueWaves(){
        if(doc==null)return;
        int g=generation;string id=doc.S("id");
        foreach(string src in doc.A("tracks").Rows.SelectMany(t=>t.A("clips").Rows).Select(c=>c.S("src")).Distinct().ToArray()){
            if(g!=generation||closing)return;
            if(peaks.ContainsKey(src)||waiting.Contains(src))continue;
            waiting.Add(src);
            try{
                var data=await engine.Ask("peaks",new O("id",id,"src",src));
                if(g!=generation)return;
                peaks[src]=new Wave{bins=Convert.FromBase64String(data.S("data")),length=data.N("seconds")};
                timeline.InvalidateVisual();navigator.InvalidateVisual();
            }catch(Exception ex){Notify(ex.Message);}
            finally{if(g==generation)waiting.Remove(src);}
        }
    }
    static Dictionary<string,Pen> pens=new Dictionary<string,Pen>();
    static Pen PenFor(string color,double w=1){
        string key=color+w;Pen pen;
        if(!pens.TryGetValue(key,out pen)){pen=new Pen(C(color),w);pen.Freeze();pens[key]=pen;}return pen;
    }
    static void Fill(DrawingContext d,string color,double x,double y,double w,double h,double r=0){
        if(w<=0||h<=0)return;
        var rc=new Rect(x,y,w,h);if(r==0)d.DrawRectangle(C(color),null,rc);else d.DrawRoundedRectangle(C(color),null,rc,r,r);
    }
    static void Segment(DrawingContext d,string color,double x,double y,double x2,double y2,double w=1){
        d.DrawLine(PenFor(color,w),new Point(x,y),new Point(x2,y2));
    }
    static string Alpha(string hex,string value){return "#"+value+hex.Substring(1);}
    static readonly Dictionary<string,FormattedText> texts=new Dictionary<string,FormattedText>();
    static void Label(DrawingContext d,string text,double x,double y,double size=12,string color=Txt,bool bold=false,double max=0,bool mono=false){
        if(string.IsNullOrEmpty(text))return;
        size=TypeSize(size);
        string tag=color+size+"|"+max+"|"+bold+mono+"|"+text;FormattedText fmt;
        if(!texts.TryGetValue(tag,out fmt)){
            if(texts.Count>1600)texts.Clear();
            fmt=new FormattedText(text,CultureInfo.CurrentUICulture,FlowDirection.LeftToRight,new Typeface(mono?Mono:UI,FontStyles.Normal,bold?FontWeights.SemiBold:FontWeights.Normal,FontStretches.Normal),size,C(color),1.0);
            if(max>0){fmt.MaxTextWidth=max;fmt.MaxLineCount=1;fmt.Trimming=TextTrimming.CharacterEllipsis;}
            texts[tag]=fmt;
        }
        d.DrawText(fmt,new Point(x,y));
    }
    double X(double beat){return Rail+(beat-left)*scale;}
    double BeatAt(double x){return Math.Max(0,left+(x-Rail)/scale);}
    void Paint(Surface target,DrawingContext d){
        double w=target.ActualWidth,h=target.ActualHeight;
        if(w<=0||h<=0)return;
        Fill(d,Bg,0,0,w,h);
        if(tempo==null||doc==null||w<Rail+1)return;
        bool piano=target.Piano;
        double y0=piano?0:Ruler;
        if(piano){
            if(Track==null){Label(d,"トラックを選択してください",26,28,13,Muted);return;}
            DrawPiano(d,w,h);
        }else{
            Fill(d,"#202226",0,0,Rail,h);
            Fill(d,"#282B2F",0,0,w,Ruler);
            Label(d,Selected?BarText(a,b,tempo.Bar):"選択範囲なし",15,7,12,Selected?Mint:Muted,true);
            var tracks=Current.A("tracks");
            BeginLaneFrame();
            for(int i=Math.Max(0,(int)(panY/Lane));i<tracks.Count;i++){
                double y=Ruler+i*Lane-panY;if(y>h)break;
                d.PushClip(new RectangleGeometry(new Rect(0,Ruler,w,Math.Max(0,h-Ruler))));
                DrawTrack(d,tracks.D(i),i,y,w);
                d.Pop();
            }
            RequestLaneTile();
            if(tracks.Count==0){
                Label(d,"音声やMIDIファイルをここにドロップ",Rail+42,h*.38,19,Txt,true);
                Label(d,"「＋」で楽器を選んで、ピアノロールに音符を描くこともできます。",Rail+42,h*.38+39,13,Muted);
            }
        }
        d.PushClip(new RectangleGeometry(new Rect(Rail,0,w-Rail,h)));
        double every=tempo.Bar;
        while(every*scale<50)every*=2;
        double from=Math.Max(0,Math.Floor(left/every)*every),to=BeatAt(w);
        if(scale>=11){
            double unit=4/doc.A("meter").N(1);while(unit*scale<9)unit*=2;
            for(double j=from;j<=to;j+=unit)Segment(d,"#224F555C",X(j),y0,X(j),h);
        }
        for(double j=from;j<=to;j+=every){
            double rx=Math.Round(X(j))+.5;
            Segment(d,"#6B4A5056",rx,y0,rx,h);
            if(!piano){
                Segment(d,"#64696E",rx,Ruler-7,rx,Ruler);
                Label(d,((int)Math.Round(j/tempo.Bar)+1).ToString(),rx+5,5,11.5,Paper,true,0,true);
            }
        }
        if(Selected){
            double x=X(a),width=X(b)-x;
            Fill(d,"#13FCBE66",x,0,width,h);
            if(!piano)Fill(d,Gold,x,0,width,3);
            Segment(d,"#C4F3B560",x,0,x,h);Segment(d,"#C4F3B560",x+width,0,x+width,h);
        }
        if(!piano){
            foreach(var m in doc.A("markers").Lines){
                double v=X(m.N(0));if(v<Rail-130||v>w)continue;
                Label(d,m.S(1),v+6,17,11,Muted,false,Math.Max(70,Math.Min(180,tempo.Bar*scale*2-10)));
            }
        }
        DrawGroups(d,piano,h);DrawMcpPoint(d,piano,h);
        double pos=X(cur);Segment(d,Gold,pos,0,pos,h,1.35);
        if(!piano){var head=new StreamGeometry();using(var g=head.Open()){g.BeginFigure(new Point(pos-6,1),true,true);g.LineTo(new Point(pos+6,1),true,false);g.LineTo(new Point(pos,10),true,false);}head.Freeze();d.DrawGeometry(C(Gold),null,head);}
        d.Pop();Segment(d,Line,Rail,0,Rail,h);
    }
    void DrawTrack(DrawingContext d,O t,int i,double y,double w){
        bool active=t.S("id")==tid,mute=t.B("mute"),solo=t.B("solo");
        string col=t.S("color",Mint);
        if(active)Fill(d,"#323337",0,y,w,Lane-1);
        else if(i%2==1)Fill(d,"#1B1D21",Rail,y,w-Rail,Lane-1);
        Fill(d,col,0,y,3,Lane-1);
        double centre=Lane==68?17:Lane==44?16:13;
        Label(d,(i+1).ToString("00"),11,y+centre-7,11,active?Paper:Muted,false,0,true);
        Label(d,t.S("name"),33,y+centre-9,12,mute&&!solo?Muted:Txt,active,Lane==68?142:100);
        Label(d,"···",183,y+centre-13,17,Muted,true);
        double btnY=Lane==68?35:centre-10;
        double mx=Lane==68?36:136,sx=Lane==68?64:158;
        {Fill(d,mute?"#71424B":"#313439",mx,y+btnY,20,19,2);Label(d,"M",mx+5,y+btnY+1,11,mute?"#FFC3C5":Muted,true);}
        Fill(d,solo?"#645032":"#313439",sx,y+btnY,20,19,2);Label(d,"S",sx+6,y+btnY+1,11,solo?"#FFD59B":Muted,true);
        if(Lane==68){
            Fill(d,"#42454A",98,y+44,56,4,2);
            double vol=Bound((t.N("vol")+48)/54,0,1);
            Fill(d,Alpha(col,"C0"),98,y+44,56*vol,4,2);d.DrawEllipse(C(Txt),null,new Point(98+56*vol,y+46),4,4);
            Label(d,t.N("vol").ToString("0.0"),161,y+39,11,Muted,false,41,true);
        }
        if(Lane>28){
            Fill(d,"#373B40",33,y+Lane-8,157,2);
            Fill(d,col,33,y+Lane-8,157*Bound(1+Math.Log10(.001+meters.N(t.S("id")))/3,0,1),2);
        }
        d.PushClip(new RectangleGeometry(new Rect(Rail,y+2,w-Rail,Lane-4)));
        if(mute&&!solo)d.PushOpacity(.52);
        bool instrument=InstrumentLane(t);
        if(laneMode!=2&&instrument)DrawInstrumentWave(d,t,y,w,col);
        if(ShowsRecordedClips(t))foreach(O clip in t.A("clips").Rows){
            double at=clip.N("at"),sec=tempo.Sec(at),x=X(at),end=X(tempo.Beat(sec+clip.N("len")));
            if(end<Rail||x>w)continue;
            bool sel=active&&clip.S("id")==clipid;
            Fill(d,Alpha(col,sel?"4C":"24"),x,y+3,end-x,Lane-6,1.5);
            Wave p;
            if(peaks.TryGetValue(clip.S("src"),out p)){
                int low=(int)Math.Ceiling(Math.Max(Rail,x)),hi=(int)Math.Min(end,w);
                var shape=new StreamGeometry();double center=y+Lane*.5;
                var amps=new double[Math.Max(0,hi-low+1)];double ratio=p.bins.Length/Math.Max(.0001,p.length),gain=Math.Pow(10,clip.N("gain")/20);
                using(var g=shape.Open()){
                    g.BeginFigure(new Point(low,center),true,true);
                    double sign=clip.B("reverse")?-1:1,origin=clip.N("start")+(sign<0?clip.N("len"):0);
                    for(int k=low;k<=hi;k++){
                        double t0=tempo.Sec(BeatAt(k))-sec,t1=tempo.Sec(BeatAt(k+1))-sec;
                        int j0=(int)((origin+sign*t0)*ratio),j1=(int)((origin+sign*t1)*ratio);
                        int value=0;
                        for(int j=Math.Max(0,Math.Min(j0,j1));j<=Math.Min(p.bins.Length-1,Math.Max(j0,j1));j++)value=Math.Max(value,p.bins[j]);
                        double fade=Bound(Math.Min(t0/Math.Max(.0001,clip.N("in")),(clip.N("len")-t0)/Math.Max(.0001,clip.N("out"))),0,1);
                        amps[k-low]=Math.Min(Lane*.5-4,Math.Pow(value/255.0,.76)*Lane*1.06*gain*fade);
                        g.LineTo(new Point(k,center-amps[k-low]),true,false);
                    }
                    for(int k=hi;k>=low;k--)g.LineTo(new Point(k,center+amps[k-low]),true,false);
                }
                shape.Freeze();d.DrawGeometry(C(Alpha(col,"AD")),null,shape);
            }else Segment(d,Alpha(col,"90"),x,y+Lane*.5,end,y+Lane*.5);
            if(sel)d.DrawRectangle(null,PenFor(col,1.8),new Rect(x,y+3,end-x,Lane-6));
        }
        if(laneMode==2&&t.A("notes").Count==0&&t.A("clips").Count>0)
            Label(d,"音符なし（録音のみ）",Rail+10,y+Lane*.5-8,11,Muted);
        if(laneMode!=1){
            var ns=t.A("notes").Lines.Where(n=>n.N(0)+n.N(1)>=left&&n.N(0)<=BeatAt(w)).ToList();
            if(ns.Count>0){
                double lo=ns.Min(n=>n.N(2)),hi=ns.Max(n=>n.N(2)),mid=(hi+lo)*.5;
                var shade=t.A("clips").Count>0&&laneMode==0?"#D2EAF0F9":col;
                double band=instrument&&laneMode==0?Lane*.5:Lane;
                foreach(var n in ns)Fill(d,shade,X(n.N(0)),y+band*.5-1-(n.N(2)-mid)*Math.Min(3,(band-8)/Math.Max(1,hi-lo)),Math.Max(1.7,n.N(1)*scale-.55),2.4,1);
            }
        }
        foreach(L change in t.A("automation").Lines)Segment(d,Gold,X(change.N(0)),y+Lane-5,X(change.N(1)),y+Lane-5,2);
        if(mute&&!solo)d.Pop();d.Pop();Segment(d,"#32353A",0,y+Lane-1,w,y+Lane-1);
    }
    void DrawPiano(DrawingContext d,double w,double h){
        O t=Current.A("tracks").Rows.FirstOrDefault(z=>z.S("id")==tid);if(t==null)return;
        double bottom=Math.Max(5,h-CCHeight);
        Fill(d,Base,0,0,Rail,h);
        Label(d,"MIDI 音源",12,11,11,Muted);
        Label(d,t.S("mode")=="audio"?"音声クリップ":config.D("voices").S(t.S("voice"),"機材を確認"),12,31,13,Txt,true,Rail-86);
        if(bottom>77)Label(d,t.S("mode")=="midi"?"MIDI":t.S("mode")=="audio"?"録音のみ":"録音 ＋ 変更部",12,58,11,Muted,false,Rail-90);
        if(bottom>94)Label(d,t.A("notes").Count+" 音",12,78,11,Muted,false,Rail-90);
        if(bottom>126)Label(d,"設定を開く  ›",12,104,11,Txt);
        for(int i=0;i*KeyHeight<bottom;i++){
            int k=(int)keyTop-i;if(k<0)break;
            double y=i*KeyHeight,sz=Math.Min(bottom-y,KeyHeight);
            bool dark=new[]{1,3,6,8,10}.Contains(k%12);
            Fill(d,dark?"#181A1E":"#202328",Rail,y,w-Rail,sz-1);
            Fill(d,"#CDD0D3",Rail-65,y,65,sz-.8);
            if(dark)Fill(d,"#303338",Rail-65,y,41,sz-1,1.8);
            if(k%12==0&&sz>4)Label(d,Pitch(k),Rail-25,y-2,10,"#303338",true,0,true);
        }
        Fill(d,"#181A1D",Rail,bottom,w-Rail,CCHeight);
        Segment(d,Line,0,bottom,w,bottom);
        Label(d,cc=="vel"?"VELOCITY":"CC "+cc,12,bottom+12,11,Muted,true,0,true);
        Label(d,chosen.Count>0?chosen.Count+" 音を選択":"",12,bottom+25,11,Mint);
        d.PushClip(new RectangleGeometry(new Rect(Rail,0,Math.Max(1,w-Rail),h)));
        foreach(L n in t.A("notes").Lines){
            double x=X(n.N(0)),len=Math.Max(3,n.N(1)*scale-1),y=(keyTop-n.N(2))*KeyHeight;
            if(x+len<Rail||x>w)continue;
            string color=chosen.Contains(n)?Gold:t.S("color",Mint);
            if(y>=0&&y+1<bottom)Fill(d,color,x,y+1,len,Math.Min(KeyHeight-1.2,bottom-y-1),1.3);
            if(cc=="vel"){
                double amp=(CCHeight-9)*n.N(3)/127;
                Fill(d,Alpha(color,"C0"),x,h-amp,Math.Min(5,Math.Max(2,len)),amp,1);
            }
        }
        if(cc!="vel"){
            double px=Rail,py=h-4-(cc=="11"?CCHeight-10:0);
            foreach(L pt in t.D("cc").A(cc).Lines){
                double nx=X(pt.N(0)),ny=h-4-(CCHeight-10)*pt.N(1)/127;
                Segment(d,Mint,px,py,nx,cc=="64"?py:ny,1.4);
                if(cc=="64")Segment(d,Mint,nx,py,nx,ny);
                if(nx>=Rail&&nx<=w)d.DrawEllipse(C(Mint),null,new Point(nx,ny),3.3,3.3);
                px=nx;py=ny;if(nx>w)break;
            }
            if(px<w)Segment(d,Mint,px,py,w,py);
        }
        if(drag=="box"){
            var r=new Rect(startPoint,lastPoint);d.DrawRectangle(C("#2676E4C4"),PenFor(Mint),r);
        }
        d.Pop();
    }

}
}
