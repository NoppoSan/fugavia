using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Linq;
using System.Threading.Tasks;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Media;

namespace Fugavia {
partial class Studio {
    bool mcpWriting,mcpComparing,mcpHistory;
    O mcpPoint;
    Tempo mcpAudibleTempo;
    static readonly Dictionary<string,string> McpNames=new Dictionary<string,string>{
        {"set_title","曲名を変更"},
        {"set_brief","制作目的を保存"},
        {"edit_clip","クリップを編集"},
        {"edit_rack","FXの順序・範囲を変更"},
        {"track_options","トラック設定を変更"},
        {"track_action","パートを処理"},
        {"quantize_notes","音符をグリッドに整列"},
        {"assign_instrument","音源を設定"},
        {"shape_resonance","打音を設計"},{"subtract_stem","合奏から単独音を除く"},{"prepare_review","試聴用の写し"},
        {"edit_notes","音符を編集"},{"add_track","パートを追加"},{"remove_track","パートを削除"},
        {"set_track","パートを変更"},{"set_device_param","機材を調整"},{"add_effect","FX を追加"},
        {"remove_effect","FX を削除"},{"set_tempo","テンポ・拍子を変更"},{"set_markers","区間名を変更"},
        {"apply_performance","奏法"},{"undo_last","直前の変更を取消"},
        {"new_project","新規作成"},{"play","再生"},{"stop","停止"},{"point_at","注目箇所を表示"}
    };
    static O RefuseMcp(string reason){return new O("refused",reason);}
    bool McpBusy(){
        return closing||fileBusy||loading||editing||saving||recording||requesting||doc==null||
               drag!=""||mcpHistory||mcpComparing;
    }
    // A single UI-thread commit point. A delayed engine response has no right to modify
    // a different selection, song, or disconnected session.
    McpProtocol undoOwner;
    O undoStep;
    L pinsBefore;
    long undoVersion;
    async Task<O> WriteMcp(McpProtocol peer,string tool,O args){
        if(!peer.Active||!peer.Confirmed||!McpNames.ContainsKey(tool))return RefuseMcp("配達確認が必要です。");
        if(mcpWriting||McpBusy())return RefuseMcp("操作中です。編集や比較を終えてから再試行してください。");
        mcpWriting=true;
        bool documentEdit=tool!="play"&&tool!="stop"&&tool!="point_at";
        int revision=doc.I("rev");
        if(tool=="new_project"&&changed){mcpWriting=false;return RefuseMcp("未保存の変更があります。Fugavia で保存してから新規作成してください。");}
        var elapsed=Stopwatch.StartNew();
        try{
            McpSync();string epoch=mcpEpoch;
            Func<bool> valid=()=>{
                McpSync();
                return peer.Active&&peer.Confirmed&&epoch==mcpEpoch&&!McpBusy()&&
                       (tool=="new_project"||doc.I("rev")==revision)&&elapsed.ElapsedMilliseconds<(tool=="track_action"?1700000:tool=="subtract_stem"?45000:9000);
            };
            if(tool=="prepare_review")return await PrepareReview(peer,args);
            if(tool=="undo_last"){
                if(args.Keys.Any(k=>k!="version")||(args.ContainsKey("version")&&
                    (!(args["version"] is int||args["version"] is long)||args.N("version")!=mcpVersion))||
                    peer!=undoOwner||undoVersion!=mcpVersion||undo.Count==0||undo.Last()!=undoStep||
                    undoStep.S("id")!=doc.S("id")||!valid())
                    return RefuseMcp("この接続の直前の変更だけを、同じ版と選択で取り消せます。");
                Silence();undoOwner=null;History(-1);McpSync();
                mcpPinned.Clear();mcpPinned.AddRange(pinsBefore);McpSync();
                LogRow(peer.Client,"直前の変更を取消",null,null);
                if(mcpLog.Count>30)mcpLog.RemoveAt(30);
                return new O("data",new O("version",mcpVersion,"undone",true));
            }
            var input=new O("tool",tool,"arguments",args,"doc",doc.Copy(),
                            "groups",Json.Clone(mcpGroups),"version",mcpVersion);
            if(tool=="subtract_stem"||tool=="shape_resonance")input["slots"]=materialSlots.Copy();
            var result=await engine.Ask(StudioTools.Roles.ContainsKey(tool)?"studio-edit":"mcp-prepare",input);
            if(!result.ContainsKey("data"))return result;
            if(!valid())return RefuseMcp("曲、選択、接続状態が変わりました。");
            var detail=result.D("data");
            string message=McpNames[tool];
            if(detail.ContainsKey("track")){
                var line=doc.A("tracks").Rows.FirstOrDefault(t=>t.S("id")==detail.S("track"));
                message+="　"+(line==null?detail.S("track"):line.S("name"));
            }
            if(tool=="stop"){
                Silence();
            }else if(tool=="play"){
                Silence();cur=anchor=detail.N("from");StartTransport();
                // Play a single finite interval. Never pass a client-supplied device catalog.
                var play=new O("doc",doc.Copy(),"serial",serial,"at",cur,"a",cur,"b",detail.N("to"),
                               "mcpEnd",detail.N("to"),"click",false,"loop",false);
                mcpRangePlay=true;
                int requestSerial=serial;
                try{await engine.Ask("play",play);}catch{if(serial==requestSerial)Silence();throw;}
                RefreshView();
                message+="　"+Num(cur)+" – "+Num(detail.N("to"))+" 拍";
            }else if(tool=="point_at"){
                if(detail.B("cue")&&!playing){
                    cur=anchor=a=detail.N("start");b=detail.N("end");
                }
                SelectTrack(doc.A("tracks").Rows.First(t=>t.S("id")==detail.S("track")));
                mcpPoint=detail.Copy();left=Math.Max(0,detail.N("start")-tempo.Bar);
                if(detail.ContainsKey("pitch"))keyTop=Bound(detail.I("pitch")+8,16,127);
                ShowTrack();RefreshView();message+="　"+detail.S("text");
            }else if(tool=="new_project"){
                if(peer.Created>=3)return RefuseMcp("新規作成は接続ごとに3曲までです。");
                var next=result.D("doc");
                var history=new List<O>(undo);history.Add(doc.Copy());
                var fresh=await engine.Ask("file-activate",new O("doc",next));
                peer.Created++;ApplyFile(fresh,false);undo.AddRange(history);undoBtn.IsEnabled=true;
            }else{
                if(!(result.V("doc") is O)||result.D("doc").S("id")!=doc.S("id"))return RefuseMcp("編集の検査に失敗しました。");
                var kept=await engine.Ask("mcp-original",new O("action","keep","doc",input["doc"]));
                if(!valid()||!kept.B("kept"))return RefuseMcp("原案の保持中に曲または接続が変わりました。");
                // Do not auto-restart playback: the normal Play button may start external plugins.
                Silence();pinsBefore=(L)Json.Clone(mcpPinned);Remember(true);
                doc=result.D("doc");chosen.Clear();clipid="";
                if(tool=="add_track"||tool=="track_action"||tool=="assign_instrument"||tool=="edit_clip"||
                   (tool=="track_options"&&detail.S("track")!="master"))tid=detail.S("track");
                if(detail.ContainsKey("clip"))clipid=detail.S("clip");
                if(tool=="edit_notes"||tool=="apply_performance"){
                    message+="　"+detail.I("count")+" 操作　"+Num(detail.N("start"))+" – "+Num(detail.N("end"))+" 拍";
                }
                Finish();
                UpdateMcpPins(input,result);
                if(detail.ContainsKey("track")&&!detail.ContainsKey("start")){detail["start"]=0;detail["end"]=tempo.End;}
                mcpPoint=detail.ContainsKey("start")?detail.Copy():null;
                Invalidate();
            }
            McpSync();
            if(documentEdit){
                undoOwner=tool=="new_project"?null:peer;
                undoVersion=mcpVersion;undoStep=undo.LastOrDefault();
            }
            if(detail.B("ampAdded"))message+="　"+detail.S("message");
            LogRow(peer.Client,message,detail,result.A("inverse"));
            if(mcpLog.Count>30)mcpLog.RemoveAt(mcpLog.Count-1);
            Notify(peer.Client+"　"+message);
            detail["version"]=mcpVersion;
            return new O("data",detail);
        }catch{return RefuseMcp("操作できません。曲と機材の状態を確認してください。");}
        finally{
            mcpWriting=false;
            if(fileMode&&!closing&&!saveTimer.IsEnabled)saveTimer.Start();
        }
    }
    void UpdateMcpPins(O input,O result){
        var before=input.A("groups");
        for(int i=0;i<mcpPinned.Count;i++){
            O g=mcpPinned.D(i);if(before.D(i).B("stale"))continue;
            if(g.ContainsKey("indices")){
                var map=result.D("indices");
                if(map.ContainsKey(i.ToString())){
                    if(map.A(i.ToString()).Count==0)continue;
                    g["indices"]=map.A(i.ToString());
                }
                g.Remove("stale");
            }
            if(g.ContainsKey("gear")&&input.S("tool")=="set_device_param"){
                var gear=g.D("gear");var args=input.D("arguments");
                if(gear.I("slot")==args.I("slot")&&gear.S("device")==args.S("device")&&gear.S("param")==args.S("param")&&
                   (gear.B("master")?args.S("track")=="master":g.A("tracks").Contains(args.S("track"))))
                    gear["value"]=args.N("value");
                g.Remove("stale");
            }
        }
    }
    // Only new_project pushes a cross-project undo entry. No path or project ID is taken from a peer.
    async void SwitchMcpHistory(int direction){
        if(mcpHistory||mcpWriting||recording||editing||requesting)return;
        mcpHistory=true;
        try{
            Silence();
            if(changed&&!await ConfirmLeave())return;
            var back=new List<O>(undo);var forward=new List<O>(redo);
            var src=direction<0?back:forward;
            (direction<0?forward:back).Add(doc.Copy());
            var target=src.Last();src.RemoveAt(src.Count-1);
            ApplyFile(await engine.Ask("file-activate",new O("doc",target)),false);
            undo.AddRange(back);redo.AddRange(forward);
            undoBtn.IsEnabled=undo.Count>0;redoBtn.IsEnabled=redo.Count>0;
        }finally{mcpHistory=false;}
    }
    void DrawMcpPoint(DrawingContext d,bool piano,double h){
        if(mcpPoint==null||Track==null)return;
        var id=mcpPoint.S("track");
        if(piano&&id!=tid)return;
        int index=doc.A("tracks").FindIndex(t=>((O)t).S("id")==id);
        if(index<0)return;
        double x=X(mcpPoint.N("start")),width=Math.Max(3,X(mcpPoint.N("end"))-x);
        double top=piano?0:Ruler+index*Lane-panY,height=piano?h:Lane;
        if(piano&&mcpPoint.ContainsKey("pitch")){
            top=(keyTop-mcpPoint.I("pitch"))*KeyHeight;height=KeyHeight;
        }
        Fill(d,"#337DC8BB",x,top,width,height);
        Segment(d,Palette[0],x,top+2,x+width,top+2,2);
        Label(d,mcpPoint.S("text"),x+4,Math.Max(piano?2:Ruler,top+3),12,Palette[0],true,320);
    }
}
}
