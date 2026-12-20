using System;
using System.Linq;
using System.Threading.Tasks;

namespace Fugavia {
partial class Studio {
    // Self-test only. Exercise the ordinary WPF undo and redo lists, not a simulated inverse.
    async Task CheckMcpEdits(){
        var qa=await engine.Ask("file-fixture");
        string file=qa.S("path");
        var fresh=await engine.Ask("file-new",new O("title","MCP undo fixture","bpm",152));
        var fixture=fresh.D("doc");
        var part=new O("name","Fixture","id",Id(),"voice","lead","color",Mint,"vol",-3,"pan",0,
            "mode","midi","mute",false,"solo",false,"notes",new L(new L(0,1,60,92,0),new L(1,1,67,91,0)),
            "clips",new L(),"eq",new L(0,0,0),"zones",new L(),"channel",0);
        fixture.A("tracks").Add(part);ApplyFile(fresh,true);
        TestAssert(await SaveSong("save",false,null,file),"MCP saved fixture");
        var bytes=System.IO.File.ReadAllBytes(file);
        ApplyFile(await engine.Ask("file-open",new O("path",file)),false);
        var summaryFile=await ReadMcp("Fixture","get_project",new O());
        TestAssert(summaryFile.D("data").S("file")=="Fixture.fuga","MCP exposes only the filename");
        var peer=new McpProtocol(()=>true,(client,tool,args)=>Dispatcher.InvokeAsync(()=>DispatchMcp(client,tool,args)).Task.Unwrap());
        Func<string,O,O> request=(tool,args)=>new O("jsonrpc","2.0","method","tools/call","id",5,
                                                    "params",new O("name",tool,"arguments",args));
        var hello=peer.Handle(new O("jsonrpc","2.0","id",1,"method","initialize",
            "params",new O("protocolVersion","2025-11-25","clientInfo",new O("name","Fixture"))));
        var policy=McpTools.Anchor;
        TestAssert(hello.D("result").S("instructions").Contains(policy.S("version")),"MCP instructions carry the current anchor");
        var catalog=peer.Handle(request("list_skills",new O())).D("result").D("structuredContent").A("skills");
        TestAssert(catalog.Count>=7,"MCP composition skills available");
        var skill=catalog.D(0);
        var text=peer.Handle(request("get_skill",new O("name",skill.S("name")))).D("result").D("structuredContent").S("text");
        var resource=peer.Handle(new O("jsonrpc","2.0","id",6,"method","resources/read",
            "params",new O("uri",skill.S("uri")))).D("result").A("contents").D(0);
        TestAssert(text.Length>0&&text==resource.S("text")&&!peer.Confirmed&&undo.Count==0,"MCP skill resources preserve permission and score");
        var test=request("set_track",new O("track",tid,"volume",-8));
        TestAssert(peer.Handle(test).D("result").B("isError")&&undo.Count==0,"MCP cannot edit before confirmation");
        peer.Handle(request("confirm_anchor",new O("version",policy["version"],"recite",policy["recite"])));
        var knob=McpTools.List(new L(),true).Rows.First(t=>t.S("name")=="set_device_param");
        TestAssert(!knob.D("inputSchema").D("properties").D("param").ContainsKey("x-fugavia-controls"),
                   "MCP tool catalog stays fixed");
        var old=Json.Print(doc);
        var invalid=await WriteMcp(peer,"set_track",new O("track",tid,"pan",2));
        TestAssert(invalid.ContainsKey("refused")&&undo.Count==0&&Json.Print(doc)==old&&Json.Print(await ReadOriginal())==old,
                   "MCP rejected operation leaves document and original untouched");
        TestAssert(System.IO.File.ReadAllBytes(file).SequenceEqual(bytes),"MCP refused edit does not change the saved file");
        changed=true;saveTimer.Start();
        var reply=await Task.Run(()=>peer.Handle(test));
        TestAssert(saveTimer.IsEnabled,"MCP preserves recovery timer");
        TestAssert(reply.D("result").ContainsKey("structuredContent")&&Track.N("vol")==-8&&undo.Count==1,"MCP protocol to desktop to engine");
        RefreshConnection();
        TestAssert(operations.Children.Count>0&&mcpLog.Any(z=>z.A("inverse").Count>0),"MCP log offers individual reversal");
        var first=await ReadOriginal();
        TestAssert(first!=null&&Json.Print(first)==old,"MCP first preimage retained");
        var aligned=await ReadMcp("Fixture","compare",new O("track",tid,"start",0,"end",2));
        TestAssert(Math.Abs(aligned.D("data").N("levelDb")+5)<.05,"MCP before vs current gain measurement");
        var staleUndo=await WriteMcp(peer,"undo_last",new O("version",-1));
        TestAssert(staleUndo.ContainsKey("refused")&&undo.Count==1,"MCP stale undo denied");
        var rollback=await WriteMcp(peer,"undo_last",new O("version",mcpVersion));
        TestAssert(rollback.D("data").B("undone")&&(await WriteMcp(peer,"undo_last",new O())).ContainsKey("refused"),"MCP single undo");
        saveTimer.Stop();
        TestAssert(Json.Print(doc)==old,"MCP native undo restores the exact input");
        var targetMcp=await WriteMcp(peer,"point_at",new O("track",tid,"start",0,"end",1,"pitch",60,"text","ここ"));
        TestAssert(targetMcp.ContainsKey("data")&&mcpPoint.S("text")=="ここ"&&undo.Count==0,"MCP point_at is visual only");
        doc.A("tracks").D(0)["mute"]=true;
        var heard=await WriteMcp(peer,"play",new O("from",0,"to",1));
        TestAssert(heard.ContainsKey("data")&&playing&&mcpRangePlay,"MCP bounded playback on a muted test track");
        await WriteMcp(peer,"stop",new O());
        // Use the regular WPF button on the muted fixture, including a
        // second click during preparation and a late previous notification.
        Action press=()=>playBtn.RaiseEvent(new System.Windows.RoutedEventArgs(
            System.Windows.Controls.Button.ClickEvent));
        Seek(0);press();
        int pending=serial;
        TestAssert(playing&&preparingAudio&&!mcpRangePlay,"button requests audio after MCP stop");
        press();
        TestAssert(!playing&&!preparingAudio&&serial!=pending,"button cancels startup");
        press();
        EngineEvent(new O("event","done","serial",pending));
        TestAssert(playing&&preparingAudio,"late stop cannot cancel restarted play");
        for(int wait=0;wait<250&&playing&&preparingAudio;wait++)await Task.Delay(16);
        TestAssert(playing&&!preparingAudio&&playTimer.IsEnabled,"button receives first audio buffer");
        press();
        TestAssert(!playing&&!preparingAudio&&!playTimer.IsEnabled,"button pauses after first buffer");
        Seek(0);
        doc.A("tracks").D(0)["mute"]=false;
        TestAssert(!playing&&undo.Count==0,"MCP stop without document edit");
        var rng=new Random(1735);
        for(int n=0;n<1000;n++){
            string method;O args;
            switch(rng.Next(8)){
                case 0:method="set_track";args=new O("track",tid,"volume",-rng.Next(5,41));break;
                case 1:method="edit_notes";args=new O("track",tid,"operations",new L(new O("op","update",
                    "index",0,"pitch",rng.Next(70,94),"velocity",rng.Next(30,110))));break;
                case 2:method="set_tempo";args=new O("bpm",rng.Next(64,130));break;
                case 3:method="set_markers";args=new O("markers",new L(new O("beat",rng.Next(16),"name","A")));break;
                case 4:method="add_effect";args=new O("track",tid,"device","hall");break;
                case 5:method="add_track";args=new O("name","Other "+n,"instrument","pad");break;
                case 6:method="edit_notes";args=new O("track",tid,"operations",new L(new O("op","delete","index",rng.Next(2))));break;
                default:method="remove_track";args=new O("track",tid);break;
            }
            var result=await WriteMcp(peer,method,args);
            if(!result.ContainsKey("data")||undo.Count!=1)throw new Exception("MCP fixture edit "+n+" "+method+" "+result.S("refused"));
            History(-1);saveTimer.Stop();
            if(undo.Count!=0||Json.Print(doc)!=old)throw new Exception("MCP fixture undo "+n+" "+method);
        }
        TestAssert(true,"MCP 1000 random operations each reversed by one desktop undo");
        await WriteMcp(peer,"set_track",new O("track",tid,"pan",.55));
        string id=doc.S("id");
        TestAssert((await WriteMcp(peer,"new_project",new O("title","Busy"))).ContainsKey("refused"),"MCP refuses switching a dirty document");
        TestAssert(System.IO.File.ReadAllBytes(file).SequenceEqual(bytes),"MCP editing never overwrites a saved file");
        TestAssert(await ReturnToOriginal()&&Json.Print(doc["tracks"])==Json.Print(first["tracks"]),"MCP restore original");
        History(-1);
        TestAssert(Math.Abs(Track.N("pan")-.55)<.001,"MCP restoring original is itself undoable");
        TestAssert(await SaveSong()&&System.IO.File.ReadAllBytes(file+"1").SequenceEqual(bytes),"MCP saved original rolls to backup");
        TestAssert(Math.Abs((await ReadOriginal()).A("tracks").D(0).N("pan")-.55)<.001,"MCP saved original renewed");
        var created=await WriteMcp(peer,"new_project",new O("title","MCP new fixture","bpm",128));
        TestAssert(created.ContainsKey("data")&&doc.S("id")!=id&&doc.A("tracks").Count==0,"MCP new project");
        History(-1);while(mcpHistory)await Task.Delay(10);
        TestAssert(doc.S("id")==id&&Math.Abs(Track.N("pan")-.55)<.001,"MCP one undo returns to previous project");
        await CheckStudioControls();
    }
}
}
