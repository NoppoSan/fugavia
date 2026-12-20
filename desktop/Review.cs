using System;
using System.IO;
using Path=System.IO.Path;
using System.Linq;
using System.Threading.Tasks;
using System.Windows;
using Microsoft.Win32;

namespace Fugavia {
partial class Studio {
    static O startupMaterials;
    static bool followDraft;
    O materialSlots=new O();
    internal static bool ConfigureReview(string[] args){
        if(args.Length<3||args.Length%2!=1||(args[1]!="default"&&!McpPipe.SelectChannel(args[1])))return false;
        try{
            if(!File.Exists(args[2])||Program.SongArgument(new[]{args[2]})=="")return false;
            var options=new O();
            for(int i=3;i<args.Length;i+=2){
                string key=args[i];
                if(key=="--edit-draft"){key="--draft";followDraft=true;}
                if(key!="--strike"&&key!="--stem"&&key!="--draft")return false;
                key=key.Substring(2);
                if(options.ContainsKey(key))return false;
                string path=Path.GetFullPath(args[i+1]);
                if(key=="draft"){
                    if(!String.Equals(Path.GetExtension(path),".fuga",StringComparison.OrdinalIgnoreCase)||
                        File.Exists(path)||!Directory.Exists(Path.GetDirectoryName(path)))return false;
                }else if(!File.Exists(path))return false;
                options[key]=path;
            }
            startupMaterials=options;
            return true;
        }catch{return false;}
    }
    // A private stdio connection. No editor window, discovery pipe, user recovery or recent files.
    internal async Task<int> FileSession(){
        try{
            config=await engine.Ask("init");
            await engine.Ask("file-isolated");
            var state=await engine.Ask("file-open",new O("path",Program.OpenPath));
            if(state.A("missing").Count>0||state.A("devices").Count>0||state.A("warnings").Count>0)return 3;
            ApplyFile(state,false);mainGrid.IsEnabled=true;
            materialSlots=startupMaterials??new O();
            McpSync();
            var peer=new McpProtocol(()=>!closing,(client,tool,args)=>Dispatcher.InvokeAsync(
                ()=>DispatchMcp(client,tool,args)).Task.Unwrap());
            return await Task.Run(()=>McpPipe.Session(peer,()=>mcpVersion));
        }catch{return 1;}
        finally{
            closing=true;saveTimer.Stop();playTimer.Stop();analyzeTimer.Stop();restartTimer.Stop();
            StopMcp();engine.Dispose();
        }
    }
    void ResetReviewPort(){
        studioPrevious=null;studioGuidePath=studioGuideDoc=null;studioSection=0;
        materialSlots.Clear();
        if(McpPipe.Suffix!=""&&mcpHost!=null)ListenMcp(false);
    }
    void StartReviewPort(){
        if(startupMaterials==null)return;
        if(!String.Equals(songPath,Program.OpenPath,StringComparison.OrdinalIgnoreCase)||!ListenMcp(true)){
            Notify("指定の曲で待ち受けを開始できませんでした。");return;
        }
        materialSlots=startupMaterials;
        startupMaterials=null;
        Notify("この画面の接続名"+McpPipe.Suffix+"　許可した素材は「素材と書き出し」で確認できます。");
        RefreshConnection();
    }
    void ReviewPanel(){
        if(mcpWriting||loading||fileBusy)return;
        var panel=V(P("この曲だけに使用します。素材の場所や出力名をエージェントが指定することはできません。"));
        var win=Dialog("素材と書き出し",panel,610);
        var edit=materialSlots.Copy();
        string song=doc.S("id");
        foreach(string role in new[]{"strike","stem","draft"}){
            string slot=role;
            var label=T("",12,Gold);
            Action refresh=()=>label.Text=edit.S(slot)==""?"未指定":Path.GetFileName(edit.S(slot));
            refresh();
            var choose=Btn(slot=="strike"?"単打の素材…":slot=="stem"?"差し引く単独音…":"試聴用の写し…",()=>{
                if(slot=="draft"){
                    var dst=new SaveFileDialog{Filter=SongFilter,DefaultExt=".fuga",Title="新しいファイル名",InitialDirectory=SongFolder()};
                    if(dst.ShowDialog(win)!=true)return;
                    if(File.Exists(dst.FileName)){MessageBox.Show(win,"未使用の名前を指定してください。");return;}
                    edit[slot]=dst.FileName;
                }else{
                    var src=new OpenFileDialog{Filter="録音|*.wav;*.flac;*.mp3;*.ogg;*.aiff;*.aif"};
                    if(src.ShowDialog(win)!=true)return;
                    edit[slot]=src.FileName;
                }
                refresh();
            },null,2);
            panel.Children.Add(Row(choose,Btn("解除",()=>{edit.Remove(slot);refresh();},null,3),label));
            panel.Children.Add(Space(7));
        }
        panel.Children.Add(P("利用できる自分の素材だけを指定してください。単独音は合奏と同じ演奏の録音が必要です。試聴先を指定すると新規の曲ファイルと全曲・比較用の音声を作れます。現在の保存内容は変わりません。"));
        StudioGrants(panel,win,edit);
        panel.Children.Add(H(Btn("この曲で許可",()=>{
            if(song==doc.S("id")&&!mcpWriting)materialSlots=edit;
            win.Close();
        },null,1),Btn("閉じる",()=>win.Close())));
        win.ShowDialog();
    }
    async Task<O> PrepareReview(McpProtocol peer,O args){
        if(args.Count!=2||!(args.V("version") is int||args.V("version") is long)||
            args.N("version")!=mcpVersion||!(args.V("sections") is L)||args.A("sections").Count<1||
            args.A("sections").Count>8||!peer.Active||!peer.Confirmed)
            return RefuseMcp("現在の版と比較する区間を指定してください。");
        string target=materialSlots.S("draft");
        if(target==""||File.Exists(target))return RefuseMcp("「素材と書き出し」で新しい試聴先を指定してください。");
        int epoch=generation;
        var tick=revTick;
        var request=new O("doc",Snapshot(),"sections",args["sections"],"destination",target);
        try{
            Notify("試聴用の写しを作成中…");
            var result=await engine.Ask("review-copy",request);
            materialSlots.Remove("draft");
            bool aac=true;
            var snapshot=request.D("doc");
            foreach(var file in new[]{Path.ChangeExtension(target,".wav"),
                Path.Combine(Path.GetDirectoryName(target),Path.GetFileNameWithoutExtension(target)+"（聴き比べ）.wav")}){
                string m4a=Path.ChangeExtension(file,".m4a");
                try{
                    await ConvertAudio(file,m4a,true);
                    if(!File.Exists(m4a)||new FileInfo(m4a).Length<64)aac=false;
                    try{
                        var f=await Complete(Windows.Storage.StorageFile.GetFileFromPathAsync(m4a));
                        var properties=await Complete(f.Properties.GetMusicPropertiesAsync());
                        properties.Title=Path.GetFileNameWithoutExtension(m4a);
                        if(snapshot.V("collection") is string)properties.Album=snapshot.S("collection");
                        if(snapshot.I("order")>0)properties.TrackNumber=(uint)snapshot.I("order");
                        var write=properties.SavePropertiesAsync();
                        while(((Windows.Foundation.IAsyncInfo)write).Status==Windows.Foundation.AsyncStatus.Started)
                            await Task.Delay(15);
                        write.GetResults();
                    }catch{result["tags"]=false;}
                }catch{aac=false;}
            }
            result["m4a"]=aac;
            result["current"]=generation==epoch&&revTick==tick;
            result["version"]=args["version"];
            if(followDraft&&result.B("current")&&McpPipe.Suffix==""&&!closing&&!recording&&!saving&&!fileBusy){
                followDraft=false;
                fileBusy=true;mainGrid.IsEnabled=false;
                try{
                    Silence();
                    var next=await engine.Ask("file-open",new O("path",target));
                    ApplyFile(next,false);McpSync();
                    result["opened"]=true;
                    result["version"]=mcpVersion;
                }finally{fileBusy=false;mainGrid.IsEnabled=true;}
            }
            LogRow(peer.Client,"試聴用の写しを作成",null,null);
            Notify(aac?"試聴用の写しを作成しました。":"曲とWAVを作成しました。M4Aへの変換に失敗しました。");
            return new O("data",result);
        }catch(Exception e){
            Notify("写しを作成できません。"+e.Message);
            return RefuseMcp("出力先、ピーク、原案、指定区間、機材を確認してください。");
        }
    }
}
}
