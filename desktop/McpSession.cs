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
    async Task<O> StudioHistory(McpProtocol peer,long version,O x){
        string action=x.S("action");
        var item=mcpLog.FirstOrDefault(i=>i.S("entry")==x.S("entry")&&x.S("entry")!="");
        if(action=="jump"){
            Need(item!=null,"履歴を再取得してください。");
            JumpToEdit(item.D("detail"));return new O("cursor",cur,"track",tid);
        }
        Need(!mcpGroups.Rows.Any(g=>g.B("locked")),"鍵が掛かっている間は履歴の復元を行えません。");
        if(action=="undo"||action=="redo"){
            int direction=action=="undo"?-1:1;
            var src=direction<0?undo:redo;
            Need(src.Count>0,"移動できる履歴がありません。");
            if(src.Last().S("id")!=doc.S("id")){
                Need(!changed,"曲をまたぐ移動の前に現在の変更を保存してください。");
                var back=new List<O>(undo);var forward=new List<O>(redo);
                var from=direction<0?back:forward;
                var next=from.Last();from.RemoveAt(from.Count-1);
                (direction<0?forward:back).Add(doc.Copy());
                Silence();var state=await engine.Ask("file-activate",new O("doc",next));
                ApplyFile(state,false);undo.AddRange(back);redo.AddRange(forward);RefreshAll();
            }else{
                var preserved=await engine.Ask("mcp-original",new O("action","keep","doc",doc.Copy()));
                StudioGuard(peer,version);Need(preserved.B("kept"));
                Silence();History(direction);
            }
        }else{
            O next;
            if(action=="revert"){
                Need(item!=null&&item.A("inverse").Count>0,"この履歴は個別に取り消せません。");
                next=await engine.Ask("history-restore",new O("doc",doc.Copy(),"inverse",item.A("inverse")));
            }else if(action=="saved"){
                Need(songPath!="","この曲を先に保存してください。");
                next=(await engine.Ask("studio-saved",new O("doc",new O("id",doc.S("id"))))).D("original");
            }else next=await ReadOriginal();
            StudioGuard(peer,version);
            Need(next!=null&&next.S("id")==doc.S("id"),"原案がありません。");
            next["rev"]=doc["rev"];if(doc.ContainsKey("updated"))next["updated"]=doc["updated"];
            Silence();Remember(true);doc=next;chosen.Clear();clipid="";Finish();
            if(action=="revert")item["inverse"]=new L();
            else if(songPath!=""){changed=false;UpdateFileTitle();}
            Align();ShowTrack();
        }
        undoOwner=null;return StudioStatus();
    }
    async Task<O> StudioSound(McpProtocol peer,long version,string tool,O x){
        if(tool=="preview_sound"){
            if(x.S("kind")=="source"){StudioInterval(x);StudioTrack(x.S("track"));}
            else Need(x.ContainsKey("pitch")&&x.N("pitch")>=0&&x.N("pitch")<=127&&x.N("velocity",85)>=1&&x.N("velocity",85)<=127&&
                x.N("duration",.38)>=.025&&x.N("duration",.38)<=3);
            if((x.S("kind")=="pad"||x.S("kind")=="key")&&activeMidi!=null){
                Need(await activeMidi.RemoteKey(x),"MIDIパネルで画面鍵盤またはパッドを有効にしてください。");
                return new O("pitch",x.I("pitch"),"panel",true);
            }
            if(!x.ContainsKey("instrument")&&!x.ContainsKey("track")&&x.S("kind")!="pad"&&Track!=null)x["track"]=tid;
            var reply=await engine.Ask("studio-preview",new O("arguments",x,"doc",Snapshot()));
            reply["previewed"]=true;return reply;
        }
        if(tool=="keep_midi_take"){
            var midi=activeMidi;
            Need(midi!=null&&midi.ReadyForAgent,"MIDIパネルで録音を停止し、未追加のテイクを用意してください。");
            Need(!mcpGroups.Rows.Any(g=>g.B("locked")),"鍵の外には追加できません。");
            var identity=midi.AgentIdentity;var parts=midi.AgentTake();
            var next=doc.Copy();next.A("tracks").AddRange(parts);
            await engine.Ask("validate",new O("doc",next));
            var preserved=await engine.Ask("mcp-original",new O("action","keep","doc",doc.Copy()));
            StudioGuard(peer,version);
            Need(preserved.B("kept")&&activeMidi==midi&&midi.ReadyForAgent&&identity==midi.AgentIdentity);
            AddTake(parts);midi.FinishAgentTake();
            return new O("count",parts.Count,"track",tid);
        }
        if(tool=="refresh_sounds"){
            var fresh=await engine.Ask("inventory");StudioGuard(peer,version);SetInventory(fresh);
            string query=x.S("query");
            var keys=fresh.D("voices").Keys.Where(k=>(k+" "+fresh.D("voices").S(k)).IndexOf(query,StringComparison.OrdinalIgnoreCase)>=0).ToList();
            Need(x.N("offset")>=0&&x.N("offset")<=1000000);
            var names=new L();
            foreach(string k in keys.Skip(x.I("offset")).Take(80))names.Add(new O("instrument",k,"name",fresh.D("voices").S(k)));
            var answer=new O("total",keys.Count,"items",names);
            if(x.ContainsKey("instrument")){
                string id=x.S("instrument");Need(keys.Contains(id));answer["instrument"]=id;
                answer["name"]=fresh.D("voices").S(id);answer["pitch"]=DemoPitch(id);
            }
            return answer;
        }
        string kind=x.S("kind");
        var packet=new O("doc",Snapshot(),"name",x.S("name"),"confirm",true);
        Need(x.S("name").Trim()!=""&&x.S("name").Length<=80);
        if(kind=="pack"){
            Need(x.Count==3&&materialSlots.S("pack")!="","先に「素材と書き出し」でパックのフォルダを指定してください。");
            StudioGuard(peer,version);
            packet["folder"]=materialSlots.S("pack");
            // Consume before yielding, including on a rejected import. Never return the local path.
            materialSlots.Remove("pack");
            var result=await engine.Ask("pack-import",packet);
            Need(!result.ContainsKey("rejected"),result.S("rejected"));
            SetInventory(result);
            return new O("instrument",result.S("key"));
        }
        if(kind=="sampler"){
            Need(materialSlots.A("samples").Count>0,"先に素材と書き出しで使用できるサンプルを指定してください。");
            packet["paths"]=materialSlots.A("samples");packet["license"]=materialSlots.S("license");
            packet["root"]=x.I("root",60);packet["layers"]=x.I("layers",1);packet["auto"]=!x.ContainsKey("auto")||x.B("auto");
            packet["drum"]=x.B("drum");
        }else{
            Need(materialSlots.B("tone"),"倍音からの音源登録を許可してください。");
            StudioInterval(x);StudioTrack(x.S("track"));
            packet["track"]=x.S("track");packet["at"]=x.N("start");packet["end"]=x.N("end");packet["drum"]=x.B("drum");
            await engine.Ask("studio-audio",new O("doc",packet["doc"]));
        }
        StudioGuard(peer,version);
        var made=await engine.Ask(kind=="sampler"?"sampler":"make-tone",packet);
        materialSlots.Remove(kind=="sampler"?"samples":"tone");SetInventory(made);
        return new O("instrument",made.S("key"));
    }
}
}
