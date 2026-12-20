using System;
using System.IO;
using System.Linq;
using System.Collections.Generic;
using System.Threading.Tasks;
using System.Windows;
using System.Windows.Controls;
using Path=System.IO.Path;
namespace Fugavia {
partial class Studio {
    O StudioScope(string tool,O x){
        O focus=x.ContainsKey("track")?StudioTrack(x.S("track")):Track;
        if(tool=="select_track"){
            SelectTrack(focus);
            if(x.ContainsKey("panel")){
                if(x.S("panel")=="settings"){
                    // Return editable settings without opening a modal dialog.
                    ShowTrack();RefreshView();
                }else Tab(x.S("panel"));
            }
            ShowTrack();RefreshView();return StudioStatus();
        }
        if(tool=="set_analysis_scope"){
            if(focus!=null)SelectTrack(focus);
            scopeAll=x.S("scope")=="all";Selection();RefreshView();
            return new O("scope",x.S("scope"),"track",tid);
        }
        int target=Array.IndexOf(targetKeys,x.S("target",TargetKind));
        int span=Array.IndexOf(spanKeys,x.S("span",SpanKind));
        var edit=x.ContainsKey("edit")?new HashSet<string>(x.A("edit").Cast<string>()):new HashSet<string>(editableIds);
        var refs=x.ContainsKey("reference")?new HashSet<string>(x.A("reference").Cast<string>()):
            x.ContainsKey("edit")?new HashSet<string>():new HashSet<string>(referenceIds);
        Need(target==1||(!x.ContainsKey("edit")&&!x.ContainsKey("reference")));
        if(target==1){
            Need(edit.Count>0&&!edit.Overlaps(refs),"編集パートを指定し、参照パートとの重複を外してください。");
            foreach(string id in edit.Concat(refs))StudioTrack(id);
        }
        Need(!x.ContainsKey("first")&&!x.ContainsKey("last")||span==2);
        int first=x.I("first",firstBar),last=x.I("last",lastBar);
        if(span==2)Need(first>=1&&first<=last&&last<=65536&&last*tempo.Bar<=1000000);
        bool interval=x.ContainsKey("start")||x.ContainsKey("end");
        if(interval)StudioInterval(x);
        Need(!x.B("fx_selection")||interval||Selected,"先に範囲を指定してください。");
        var selectedNotes=new List<L>();
        if(x.ContainsKey("indices")){
            Need(focus!=null&&span==3&&x.A("indices").Count>0);
            foreach(var index in x.A("indices")){
                int n=Convert.ToInt32(index);Need(n>=0&&n<focus.A("notes").Count);
                selectedNotes.Add((L)focus.A("notes")[n]);
            }
        }
        if(focus!=null)SelectTrack(focus);
        targetIndex=target;spanIndex=span;firstBar=first;lastBar=last;
        editableIds.Clear();editableIds.UnionWith(edit);referenceIds.Clear();referenceIds.UnionWith(refs);
        if(interval){chosen.Clear();SetRange(x.N("start"),x.N("end"),false);}
        if(selectedNotes.Count!=0){chosen.Clear();foreach(var n in selectedNotes)chosen.Add(n);}
        if(x.ContainsKey("fx_selection")){
            rangeFx=x.B("fx_selection");if(rangeOption!=null)rangeOption.IsChecked=rangeFx;
        }
        ScopeChanged();RefreshView();return StudioStatus();
    }
    int studioPairSerial=-1;
    async Task<O> StudioTransport(McpProtocol peer,long version,string tool,O x){
        string op=x.S("action"),side=x.S("side");
        bool audition=tool=="audition_original",pattern=tool=="listen_pattern";
        Need(x.N("beat")>=0&&x.N("beat")<=1000000);
        if(side=="stop"||op=="pause"){Silence();return StudioStatus();}
        if(op=="home"){Stop(true);return StudioStatus();}
        if(pattern){
            StudioInterval(x);
            if(x.ContainsKey("track"))SelectTrack(StudioTrack(x.S("track")));
            Silence();chosen.Clear();SetRange(x.N("start"),x.N("end"));
            left=Math.Max(0,a-tempo.Bar);
            if(b-a>WidthBeats*.85)scale=Bound((timeline.ActualWidth-Rail)/(b-a+2*tempo.Bar),.5,128);
            Align();RefreshView();
            if(op=="select")return StudioStatus();
            loop=op=="loop";StyleBtn(loopBtn,loop?2:0);
        }else if(op=="seek"){
            Need(x.ContainsKey("beat"));
            if(!playing){Seek(x.N("beat"));return StudioStatus();}
        }else if(op=="metronome"||op=="loop"){
            Need(x.ContainsKey("enabled"));
            if(op=="loop"){
                if(x.ContainsKey("start")||x.ContainsKey("end")){
                    StudioInterval(x);chosen.Clear();SetRange(x.N("start"),x.N("end"),false);
                }
                loop=x.B("enabled");StyleBtn(loopBtn,loop?2:0);
            }else{click=x.B("enabled");StyleBtn(clickBtn,click?2:0);}
            if(!playing)return StudioStatus();
        }
        McpSync();version=mcpVersion;
        bool useOld=side=="original";
        if(audition&&playing&&studioPairSerial==serial&&!x.ContainsKey("beat")){
            await engine.Ask("compare",new O("serial",serial,"side",useOld));return new O("playing",true,"side",side,"cursor",cur);
        }
        var old=audition?await ReadOriginal():null;
        if(audition)Need(old!=null,"この曲の原案はまだありません。");
        StudioGuard(peer,version);
        bool paired=audition&&Json.Print(doc["tempo"])==Json.Print(old["tempo"])&&Json.Print(doc["meter"])==Json.Print(old["meter"]);
        var score=useOld&&!paired?old:doc;
        var tm=new Tempo(score);
        double at=x.N("beat",audition&&!playing&&Selected?a:cur);
        bool looping=!audition&&loop&&Selected;
        if(looping&&(at<a||at>=b))at=a;
        double limit=pattern||looping?b:Math.Max(tm.End,paired?new Tempo(old).End:0)+4096;
        if(!pattern&&op=="play"&&(x.ContainsKey("start")||x.ContainsKey("end"))){
            StudioInterval(x);at=x.N("start");limit=x.N("end");looping=false;
        }
        Need(at>=0&&at<limit&&score.A("tracks").Count>0);
        var packet=new O("doc",score.Copy(),"at",at,"a",a,"b",b,"reference",-1,"loop",looping,"click",!audition&&click,
            "mcpEnd",limit);
        if(paired){packet["proposal"]=old;packet["side"]=useOld;}
        await engine.Ask("studio-audio",packet);
        StudioGuard(peer,version);
        Silence();restartTimer.Stop();cur=anchor=at;StartTransport();mcpRangePlay=true;mcpAudibleTempo=tm;
        int token=serial;packet["serial"]=token;
        if(paired)studioPairSerial=token;
        try{await engine.Ask("play",packet);}catch{if(serial==token)Silence();throw;}
        RefreshView();
        return new O("playing",playing,"side",side,"cursor",cur,"loop",looping,"metronome",click);
    }
}
}
