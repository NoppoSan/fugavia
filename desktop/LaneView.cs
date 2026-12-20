using System;
using System.Linq;
using System.Collections.Generic;
using System.Threading.Tasks;
using System.Windows;
using System.Windows.Media;

namespace Fugavia {
partial class Studio {
    static readonly string[] LaneKeys={"both","wave","notes"};
    static readonly string[] LaneLabels={"波形 ＋ 音符","波形のみ","音符のみ"};
    static bool InstrumentLane(O t){return t.S("mode")=="midi"&&t.A("notes").Count>0;}
    bool ShowsRecordedClips(O t){return laneMode!=2&&!InstrumentLane(t);}
    void SetLaneView(int mode){
        laneMode=mode;
        viewBtn.Content=LaneLabels[mode];
        timeline.InvalidateVisual();
    }
    O LaneViewMcp(McpProtocol peer,string tool,O args){
        if(mcpWriting||McpBusy())return RefuseMcp("編集中です。操作後に再試行してください。");
        McpSync();
        if(tool=="set_lane_view"){
            if(!peer.Confirmed)return RefuseMcp("配達確認が必要です。");
            int mode=Array.IndexOf(LaneKeys,args.V("mode") as string);
            if(mode<0||args.Count!=2)return RefuseMcp("mode は both、wave、notes のいずれかです。");
            if(!(args.V("version") is int||args.V("version") is long)||args.N("version")!=mcpVersion)
                return RefuseMcp("最新の版を読み直してください。");
            SetLaneView(mode);
        }else if(args.Count!=0)return RefuseMcp("引数は不要です。");
        LogRow(peer.Client,"トラック表示  "+LaneLabels[laneMode],null,null);
        return new O("data",new O("mode",LaneKeys[laneMode],"version",mcpVersion));
    }

    // Tiles are dry amplitude peaks, never a sketch inferred from note velocity.
    // Retain only the visible score's revision. At most one render request is
    // in flight. A fresh paint picks the next visible tile, also after a scroll.
    const int TileSeconds=8, PeakRate=300, TileSize=TileSeconds*PeakRate, MaxTiles=4096;
    class LaneData {
        public readonly Dictionary<int,byte[]> tiles=new Dictionary<int,byte[]>();
        public string unavailable;
        public double start,end;
        public StreamGeometry shape;
        public double left,scale,height,middle,width;
    }
    class LaneRequest {
        public O track;
        public LaneData lane;
        public int page,rank;
    }
    readonly Dictionary<string,LaneData> laneData=new Dictionary<string,LaneData>();
    readonly Queue<KeyValuePair<LaneData,int>> tileAge=new Queue<KeyValuePair<LaneData,int>>();
    LaneRequest wantedTile;
    bool lanePending;
    int laneRevision=-1,laneGeneration=-1;
    void BeginLaneFrame(){
        wantedTile=null;
        if(laneRevision==revTick&&laneGeneration==generation)return;
        laneRevision=revTick;laneGeneration=generation;
        laneData.Clear();tileAge.Clear();
    }
    bool CanRequestTile(){
        return !closing&&!loading&&!preparingAudio&&!recording&&drag==""&&laneMode!=2;
    }
    async void RequestLaneTile(){
        if(lanePending||wantedTile==null||!CanRequestTile())return;
        int stamp=revTick,project=generation;
        lanePending=true;
        try{
            // Coalesce scrolling and edits, and give playback priority.
            await Task.Delay(playing?100:20);
            var job=wantedTile;
            if(job==null||stamp!=revTick||project!=generation||!CanRequestTile())return;
            try{
                var reply=await engine.Ask("lane-peaks",new O("id",doc.S("id"),"tempo",doc.A("tempo"),"track",job.track,"page",job.page));
                if(closing||stamp!=revTick||project!=generation||reply.B("busy"))return;
                if(reply.ContainsKey("unavailable")){job.lane.unavailable=reply.S("unavailable");return;}
                byte[] data=Convert.FromBase64String(reply.S("data"));
                if(data.Length!=TileSize)throw new FormatException();
                if(tileAge.Count>=MaxTiles){
                    var old=tileAge.Dequeue();
                    old.Key.tiles.Remove(old.Value);
                    old.Key.shape=null;
                }
                job.lane.tiles[job.page]=data;
                job.lane.shape=null;
                tileAge.Enqueue(new KeyValuePair<LaneData,int>(job.lane,job.page));
            }catch(Exception){job.lane.unavailable="failed";}
        }finally{
            lanePending=false;
            if(!closing)timeline.InvalidateVisual();
        }
    }
    void DrawInstrumentWave(DrawingContext d,O track,double y,double w,string color){
        LaneData row;
        if(!laneData.TryGetValue(track.S("id"),out row)){
            var events=track.A("notes").Lines;
            row=new LaneData{
                start=tempo.Sec(events.Min(n=>n.N(0)))-1,
                end=tempo.Sec(events.Max(n=>n.N(0)+n.N(1)))+17
            };
            laneData[track.S("id")]=row;
        }
        bool both=laneMode==0;
        double middle=y+Lane*(both?.74:.5),height=Lane*(both?.25:.5)-2;
        if(row.unavailable!=null){
            string why=row.unavailable=="external"?"外部音源の波形は音声化後に表示":
                row.unavailable=="missing"?"音源が未登録です":"波形を生成できません";
            Label(d,why,Rail+8,middle-7,10,Muted);
            return;
        }
        double from=Math.Max(0,Math.Max(tempo.Sec(left),row.start));
        double to=Math.Min(tempo.Sec(BeatAt(w)),row.end);
        if(to<=from)return;
        int first=(int)(from/TileSeconds),last=(int)Math.Ceiling(to/TileSeconds)-1;
        // Avoid cycling through a full cache on very long, fully zoomed-out sessions.
        int visible=Math.Min(doc.A("tracks").Count,2+(int)(timeline.ActualHeight/Lane));
        if((long)(last-first+1)*visible>MaxTiles){
            Label(d,"拡大すると波形を表示します",Rail+8,middle-7,10,Muted);
            return;
        }
        bool pending=false;
        for(int i=first;i<=last;i++){
            if(row.tiles.ContainsKey(i))continue;
            pending=true;
            if(wantedTile==null||i-first<wantedTile.rank)
                wantedTile=new LaneRequest{lane=row,track=track,page=i,rank=i-first};
            break;
        }
        if(pending&&row.tiles.Count==0){
            Label(d,"波形を準備中…",Rail+8,middle-7,10,Muted);
            return;
        }
        var brush=C(Alpha(color,both?"A6":"DB"));
        if(row.shape!=null&&row.left==left&&row.scale==scale&&row.height==height&&row.middle==middle&&row.width==w){
            d.DrawGeometry(brush,null,row.shape);
            return;
        }
        // Reduce bins per screen column, converting each edge independently
        // through the tempo map so a change of BPM never shifts the waveform.
        var shape=new StreamGeometry();
        int low=Math.Max((int)Rail,(int)X(tempo.Beat(from))),high=(int)Math.Min(w,Math.Ceiling(X(tempo.Beat(to))));
        if(high<=low)return;
        var amp=new double[high-low];
        int bin=(int)(tempo.Sec(BeatAt(low))*PeakRate);
        using(var path=shape.Open()){
            path.BeginFigure(new Point(low,middle),true,true);
            for(int x=low;x<high;x++){
                int next=(int)(tempo.Sec(BeatAt(x+1))*PeakRate);
                int limit=Math.Max(bin+1,next),peak=0;
                for(int k=bin;k<limit;){
                    int page=k/TileSize,end=Math.Min(limit,(page+1)*TileSize);
                    byte[] data;
                    if(row.tiles.TryGetValue(page,out data)){
                        for(int j=k-page*TileSize;j<end-page*TileSize;j++)peak=Math.Max(peak,(int)data[j]);
                    }
                    k=end;
                }
                bin=next;
                amp[x-low]=height*Math.Min(1,Math.Pow(peak/255.0,.75)*1.18);
                path.LineTo(new Point(x,middle-amp[x-low]),true,false);
            }
            for(int x=high-1;x>=low;x--)path.LineTo(new Point(x,middle+amp[x-low]),true,false);
        }
        shape.Freeze();
        row.left=left;row.scale=scale;row.height=height;row.middle=middle;row.width=w;row.shape=shape;
        d.DrawGeometry(brush,null,shape);
    }
}
}
