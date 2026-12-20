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
    sealed partial class MidiWindow {
        public void SyntheticKeys(bool pad){
            listen.SelectedIndex=1;source.SelectedIndex=1;
            pads.SelectedIndex=pad?1:0;DrawKeyboard();
        }
        public void SyntheticTake(){
            sound="pno";take=new MidiTake(ui.tempo,0);
            take.Feed(0,144,60,75);take.Feed(.3,128,60,0);take.Finish(.38);
            Update();
        }
    }
    async Task CheckStudioControls(){
        if(!Program.Checking)throw new InvalidOperationException();
        string home=Path.GetDirectoryName((await engine.Ask("file-fixture")).S("path"));
        var fresh=await engine.Ask("file-new",new O("title","Studio test","bpm",120));
        fresh.D("doc").A("tracks").Add(new O("id",Id(),"name","Keyboard","voice","pno","mode","midi","color",Mint,
            "pan",0,"vol",-3,"mute",false,"solo",false,"eq",new L(0,0,0),"notes",new L(new L(0,1,60,82,0)),
            "clips",new L(),"zones",new L(),"channel",0));
        ApplyFile(fresh,true);McpSync();
        var peer=new McpProtocol(()=>true,(client,tool,args)=>Dispatcher.InvokeAsync(()=>DispatchMcp(client,tool,args)).Task.Unwrap());
        peer.Handle(new O("jsonrpc","2.0","id",1,"method","initialize","params",new O("protocolVersion","2025-11-25",
            "clientInfo",new O("name","Synthetic"))));
        Func<string,O,Task<O>> invoke=(tool,args)=>Task.Run(()=>peer.Handle(new O("jsonrpc","2.0","method","tools/call","id",2,
            "params",new O("name",tool,"arguments",args))).D("result"));
        var rule=McpTools.Anchor;
        await invoke("confirm_anchor",new O("version",rule["version"],"recite",rule["recite"]));
        Func<string,O,Task<O>> perform=async (name,args)=>{
            McpSync();args["version"]=mcpVersion;
            var reply=await invoke(name,args);
            TestAssert(reply.ContainsKey("structuredContent"),"studio "+name+" "+args.S("action",args.S("kind",args.S("format"))));
            return reply.D("structuredContent");
        };
        TestAssert((await invoke("set_title",new O("title","invalid","version",mcpVersion-1))).B("isError"),"studio stale version rejected");
        BeginRequest("Fixture");
        try{
            await perform("cancel_process",new O());
            TestAssert(cancelled,"studio cancellation reached worker control");
        }finally{EndRequest();}
        materialSlots["draft"]=Path.Combine(home,"QA.fuga");
        await perform("save_song",new O("action","save_as"));
        TestAssert(!changed&&File.Exists(songPath),"studio assigned destination");
        await perform("set_title",new O("title","Changed"));
        TestAssert((await invoke("save_song",new O("version",mcpVersion,"action","save"))).B("isError"),"studio overwrite not implicit");
        materialSlots["overwrite"]=songPath;
        await perform("save_song",new O("action","save"));
        TestAssert(!changed&&File.Exists(songPath+"1"),"studio verified backup");
        materialSlots["output"]=Path.Combine(home,"TestOut.wav");
        TestAssert((await invoke("save_guide",new O("version",mcpVersion,"format","png"))).B("isError"),"studio guide opt-in");
        materialSlots["guide"]=true;
        await perform("save_guide",new O("format","html","title","<test>"));
        await perform("save_guide",new O("format","append","memo","Page 2"));
        await perform("save_guide",new O("format","png"));
        string html=File.ReadAllText(Path.Combine(home,"TestOut.html"));
        TestAssert(html.Contains("&lt;test&gt;")&&html.Contains("Page 2")&&new FileInfo(Path.Combine(home,"TestOut.png")).Length>1000,"studio guide saved");
        await perform("export_song",new O("format","wav"));
        string sample=Path.Combine(home,"TestOut.wav");
        materialSlots["samples"]=new L(sample);materialSlots["license"]="Synthetic test";
        var instrument=await perform("create_sound",new O("kind","sampler","root",60,"name","Test Keys","auto",false,"drum",true,"layers",1));
        TestAssert(instrument.S("instrument")!=""&&materialSlots.A("samples").Count==0,"studio one-time sampler permission");
        string pack=Path.Combine(home,"pack");
        Directory.CreateDirectory(pack);
        File.Copy(sample,Path.Combine(pack,"note.wav"));
        string digest;
        using(var sha=System.Security.Cryptography.SHA256.Create())
            digest=BitConverter.ToString(sha.ComputeHash(File.ReadAllBytes(sample))).Replace("-","").ToLowerInvariant();
        var row=new O("file","note.wav","pitch",60,"root",60,"velocity",96,"articulation","base","sha256",digest);
        var spec=new O("format","fugavia-pack/1","id","test_keys","name","Keys","kind","short",
            "source","Test oscillator","version","1","license","Synthetic","samples",new L(row));
        File.WriteAllText(Path.Combine(pack,"pack.json"),Json.Print(spec));
        var request=new O("kind","pack","name","Keys","version",mcpVersion);
        TestAssert((await invoke("create_sound",request)).B("isError"),"studio pack requires permission");
        materialSlots["pack"]=pack;
        var pathRequest=request.Copy();pathRequest["path"]=pack;
        TestAssert((await invoke("create_sound",pathRequest)).B("isError"),"studio no caller path");
        var added=await perform("create_sound",request);
        TestAssert(added.S("instrument")=="live_pack_test_keys"&&materialSlots.S("pack")=="","studio one-time pack permission");
        TestAssert((await invoke("create_sound",request)).B("isError"),"studio pack cannot reuse grant");
        materialSlots["pack"]=pack;
        TestAssert((await invoke("create_sound",new O("kind","pack","name","Wrong","version",mcpVersion))).B("isError")
            &&materialSlots.S("pack")=="","studio failed pack import consumes grant");
        materialSlots["pack"]=pack;
        spec["id"]="bad_keys";
        File.WriteAllText(Path.Combine(pack,"note.wav"),"Not a recording");
        using(var sha=System.Security.Cryptography.SHA256.Create())
            row["sha256"]=BitConverter.ToString(sha.ComputeHash(File.ReadAllBytes(Path.Combine(pack,"note.wav")))).Replace("-","").ToLowerInvariant();
        File.WriteAllText(Path.Combine(pack,"pack.json"),Json.Print(spec));
        request["version"]=mcpVersion;
        var invalidAudio=await invoke("create_sound",request);
        TestAssert(invalidAudio.B("isError")&&invalidAudio.A("content").D(0).S("text")=="対応する WAV または FLAC の単音を指定してください"
            &&materialSlots.S("pack")=="","studio bad audio reports safe reason and consumes grant");
        materialSlots["pack"]=pack;
        TestAssert(ListenMcp(false)&&materialSlots.S("pack")=="","studio stop clears pack grant");
        materialSlots["tone"]=true;
        await perform("create_sound",new O("kind","harmonics","track",tid,"start",0,"end",1,"name","Test harmonics"));
        activeMidi=new MidiWindow(this);
        try{
            activeMidi.SyntheticKeys(false);
            await perform("preview_sound",new O("kind","key","pitch",60,"duration",.04));
            activeMidi.SyntheticKeys(true);
            await perform("preview_sound",new O("kind","pad","pitch",36,"duration",.04));
            activeMidi.SyntheticTake();int count=doc.A("tracks").Count;
            await perform("keep_midi_take",new O());
            TestAssert(doc.A("tracks").Count==count+1&&Track.A("notes").Count==1,"studio MIDI take recorded once");
        }finally{activeMidi=null;}
    }
}
}
