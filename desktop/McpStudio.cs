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
    sealed class StudioRefusal:Exception{public StudioRefusal(string reason):base(reason){}}
    static void Need(bool ok,string reason="引数または対象範囲を確認してください。"){
        if(!ok)throw new StudioRefusal(reason);
    }
    static bool StudioValue(O type,object val){
        switch(type.S("type")){
            case "string":return val is string&&((string)val).Length<=type.I("maxLength",128)&&
                (!type.ContainsKey("enum")||type.A("enum").Contains(val));
            case "boolean":return val is bool;
            case "integer":return val is int||val is long;
            case "number":return (val is int||val is long||val is decimal||val is double)&&Math.Abs(Convert.ToDouble(val))<=1e7;
            case "array":return val is L&&((L)val).Count>=type.I("minItems")&&((L)val).Count<=type.I("maxItems")&&
                ((L)val).All(v=>StudioValue(type.D("items"),v));
        }
        return false;
    }
    static void CheckStudioArguments(string tool,O input){
        var schema=StudioTools.Specs[tool];
        var fields=schema.D("properties");
        Need(schema.A("required").Cast<string>().All(input.ContainsKey)&&
            input.All(kv=>fields.ContainsKey(kv.Key)&&StudioValue(fields.D(kv.Key),kv.Value)));
    }
    void StudioGuard(McpProtocol peer,long expected){
        McpSync();
        Need(peer.Active&&peer.Confirmed&&!closing&&mcpVersion==expected,"接続・曲・選択が変わりました。版を読み直してください。");
    }
    O StudioTrack(string id){
        var row=doc.A("tracks").Rows.FirstOrDefault(t=>t.S("id")==id);
        Need(row!=null,"パートIDを確認してください。");return row;
    }
    static void StudioInterval(O input){
        Need(input.ContainsKey("start")&&input.N("start")>=0&&input.N("end")>input.N("start")&&input.N("end")<=1e6);
    }
    O studioJob=new O();
    Task studioTask;
    int studioJobGeneration=-1;
    async Task RunStudioExport(McpProtocol peer,long ver,O x,O status){
        try{
            status["result"]=await StudioFiles(peer,ver,"export_song",x);
            status["state"]="completed";
        }catch(OperationCanceledException){status["state"]="cancelled";}
        catch(StudioRefusal e){status["state"]="failed";status["reason"]=e.Message;}
        catch{status["state"]="failed";status["reason"]="書き出し条件と出力先を確認してください。";}
        finally{mcpWriting=false;if(fileMode&&!closing&&!saveTimer.IsEnabled)saveTimer.Start();}
    }
    static L StudioFx(O row){
        var slots=new L();
        foreach(var f in row.A("fx").Rows)
            slots.Add(new O("slot",slots.Count,"device",f.S("device"),"range",f.A("range"),"bypass",f.B("bypass")));
        return slots;
    }
    O StudioStatus(){
        var parts=new L();
        foreach(var t in doc.A("tracks").Rows)parts.Add(new O("id",t.S("id"),"order",parts.Count+1,"color",t.S("color"),
            "instrument",t.S("voice"),"mode",t.S("mode"),"expressive",t.B("expressive"),"pan",t.N("pan"),"eq",t.A("eq"),"fx",StudioFx(t),
            "role",targetIndex==3?"excluded":targetIndex==2?"edit":targetIndex==0?(tid==t.S("id")?"edit":"excluded"):
                editableIds.Contains(t.S("id"))?"edit":referenceIds.Contains(t.S("id"))?"reference":"excluded"));
        return new O("track",tid,"title",doc.S("title"),"brief",doc.D("brief"),"playing",playing,"preparing",preparingAudio,
            "cursor",cur,"start",a,"end",b,"loop",loop,"metronome",click,"selectedOnly",rangeFx,"scope",TargetKind,"span",SpanKind,
            "first",firstBar,"last",lastBar,"analysis",scopeAll?"all":"track","tracks",parts,"changed",changed,
            "masterFx",StudioFx(doc),"masterEq",doc.A("eq"),
            "undo",undo.Count,"redo",redo.Count,"midiTake",activeMidi!=null&&activeMidi.ReadyForAgent,
            "processing",requesting,"job",studioJobGeneration==generation?studioJob.Copy():new O(),
            "permissions",StudioPermissions(),"locked",mcpGroups.Rows.Any(g=>g.B("locked")));
    }
    async Task<O> StudioQuery(string tool,O x){
        if(tool=="studio_state")return StudioStatus();
        if(tool=="get_edit_history"){
            var entries=new L();
            foreach(O item in mcpLog){
                var detail=item.D("detail");
                if(!detail.ContainsKey("track")&&!detail.ContainsKey("start")&&item.A("inverse").Count==0)continue;
                entries.Add(new O("entry",item.S("entry"),"description",item.S("text"),"track",detail.S("track"),
                   "start",detail.V("start"),"end",detail.V("end"),"reversible",item.A("inverse").Count!=0));
            }
            return new O("entries",entries,"undo",undo.Count,"redo",redo.Count);
        }
        Need(x.N("offset")>=0&&x.N("offset")<=1000000);
        if(tool=="get_clips"){
            var all=StudioTrack(x.S("track")).A("clips");var clips=new L();
            foreach(var c in all.Rows.Skip(x.I("offset")).Take(128)){
                var item=new O();
                foreach(var k in new[]{"id","at","start","len","gain","in","out","reverse","original"})if(c.ContainsKey(k))item[k]=c[k];
                clips.Add(item);
            }
            return new O("clips",clips,"total",all.Count);
        }
        if(tool=="search_techniques"){
            var query=Query();
            bool here=x.S("scope")=="selection";
            Need(!here||Selected,"区間を選択してください。");
            if(x.ContainsKey("track")){query["track"]=StudioTrack(x.S("track")).S("id");query["all"]=false;}
            else query["all"]=!here||scopeAll;
            query["here"]=here;query["offset"]=x.I("offset");query["filter"]=x.S("query");query["group"]=x.S("group");
            return await engine.Ask("catalogue",query);
        }
        var request=new O("doc",Snapshot());
        await engine.Ask("studio-audio",request);
        if(tool=="measure_rebuild"){
            Need(request.D("doc").A("references").Rows.Any(r=>r.ContainsKey("stemIndex")&&r.I("stemIndex")!=3),
                "測定には、分離した比較用パートが必要です。");
            request.D("doc").Sub("rebuild");
            BeginRequest("パート別に演奏を測定中");
            try{return await RequestStep("rebuild-compare",request,"録音との差を測定中");}finally{EndRequest();}
        }
        Need(tool=="match_timbre");StudioInterval(x);
        var row=StudioTrack(x.S("track"));
        request["track"]=row.S("id");request["at"]=x.N("start");request["end"]=x.N("end");
        request["drum"]=x.ContainsKey("drum")?x.B("drum"):row.B("drum");
        return await engine.Ask("timbre",request);
    }
    async Task<O> RunStudioTool(McpProtocol peer,string tool,O x){
        bool owned=false;
        try{
            CheckStudioArguments(tool,x);
            string role=StudioTools.Roles[tool];
            Need(!closing&&doc!=null&&!loading&&drag=="","読み込みまたはドラッグ中です。");
            McpSync();long ver=mcpVersion;
            if(role!="r")Need(peer.Confirmed&&x.N("version")==ver,"現在の版を取得してから操作してください。");
            if(tool=="cancel_process"){
                Need(requesting,"中止できる処理はありません。");CancelRequest();
                return new O("data",new O("version",ver,"cancelling",true));
            }
            if(tool!="studio_state"){
                bool audition=tool=="audition_original"&&mcpComparing&&!recording&&!saving&&!editing&&!fileBusy;
                Need(!mcpWriting&&(audition||!McpBusy())&&undoBusy==0,"ほかの操作が進行中です。");
            }
            if(role=="e"||role=="d")return await WriteMcp(peer,tool,x);
            if(role=="r"){
                var result=await StudioQuery(tool,x);
                McpSync();Need(peer.Active&&ver==mcpVersion,"対象が変わりました。再取得してください。");
                result["version"]=ver;return new O("data",result);
            }
            mcpWriting=owned=true;
            if(tool=="export_song"&&x.B("background")){
                Need(studioTask==null||studioTask.IsCompleted,"すでに書き出し中です。");
                studioJob=new O("id",Id(),"state","running");
                studioJobGeneration=generation;
                owned=false;
                studioTask=RunStudioExport(peer,ver,x,studioJob);
                return new O("data",new O("version",ver,"job",studioJob.Copy()));
            }
            O data;
            switch(tool){
                case "set_scope":case "select_track":case "set_analysis_scope":data=StudioScope(tool,x);break;
                case "transport":case "listen_pattern":case "audition_original":
                    data=await StudioTransport(peer,ver,tool,x);break;
                case "edit_history":data=await StudioHistory(peer,ver,x);break;
                case "preview_sound":case "refresh_sounds":case "create_sound":case "keep_midi_take":
                    data=await StudioSound(peer,ver,tool,x);break;
                case "save_guide":case "save_song":case "export_song":
                    data=await StudioFiles(peer,ver,tool,x);break;
                default:throw new StudioRefusal("未定義の操作です。");
            }
            McpSync();data["version"]=mcpVersion;
            LogRow(peer.Client,tool+" "+x.S("action"),null,null);
            return new O("data",data);
        }catch(StudioRefusal ex){return RefuseMcp(ex.Message);}
        catch(OperationCanceledException){return RefuseMcp("中止しました。");}
        catch{return RefuseMcp("処理できません。範囲、音源、許可済みの素材と保存先を確認してください。");}
        finally{if(owned){mcpWriting=false;if(fileMode&&!closing&&!saveTimer.IsEnabled)saveTimer.Start();}}
    }
}
}
