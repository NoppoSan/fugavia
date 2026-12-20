using System;
using System.IO;
using System.Linq;
using System.Windows;
using System.Windows.Controls;
using System.Threading.Tasks;
using Microsoft.Win32;
namespace Fugavia {
partial class Studio {
    string songPath="";
    bool fileMode,recovering,fileBusy;
    O fileState=new O(),filePrefs=new O();
    const string SongFilter="Fugavia 曲ファイル|*.fuga";
    string SongFolder(){
        if(songPath!="")return Path.GetDirectoryName(songPath);
        var previous=filePrefs.A("recent").Select(r=>Path.GetDirectoryName((string)r)).FirstOrDefault(Directory.Exists);
        return previous??Directory.CreateDirectory(Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.MyDocuments),"Fugavia")).FullName;
    }
    void UpdateFileTitle(){
        Title=(changed?"*":"")+(songPath==""?"無題":Path.GetFileName(songPath))+" — Fugavia"+(McpPipe.Suffix==""?"":"  ["+McpPipe.Suffix.Trim()+"]");
        saved.Text=changed?"未保存":songPath==""?"無題":"保存済み";saved.Foreground=C(changed?Gold:Muted);
    }
    void ApplyFile(O state,bool dirty){
        ResetReviewPort();
        fileMode=true;fileState=state;songPath=state.S("path");
        LoadProject(state.D("doc"));state.Remove("doc");changed=dirty;UpdateFileTitle();
        if(state.A("derived").Count>0)Notify("分離した音声はこの曲ファイルに入っていません。ファイルで再生成・同梱できます。");
        if(!Program.Checking&&(state.A("missing").Count>0||state.A("devices").Count>0||state.A("warnings").Count>0))
            MessageBox.Show(this,FileWarnings(state),"曲の素材を確認",MessageBoxButton.OK,MessageBoxImage.Information);
    }
    string FileWarnings(O state){
        string message=String.Join("\n",state.A("warnings"));
        if(state.A("derived").Count>0)message+="\n分離した音声はこの曲ファイルに入っていません。再生成後に同梱できます。";
        if(state.A("devices").Count>0)message+="\n見つからない音源・機材　"+String.Join("、",state.A("devices"));
        if(state.A("missing").Count>0)message+="\n未接続の素材　"+String.Join("、",state.A("missing"))+"\nファイルの「素材」から探し直せます。";
        return message.Trim();
    }
    async Task StartFiles(){
        filePrefs=await engine.Ask("file-list");
        ApplyFile(await engine.Ask("file-new"),false);
        var recover=filePrefs.A("recovery").Rows.FirstOrDefault(r=>r.B("newer"));
        if(Program.OpenPath!="")await SwitchFile("file-open",new O("path",Program.OpenPath));
        else if(recover!=null&&Confirm("保存より新しい復旧データがあります。\n"+recover.S("title")+" を開きますか？"))
            await SwitchFile("file-restore",new O("id",recover.S("id")),true);
        saveTimer.Start();
    }
    async Task<bool> RecoverFile(bool last){
        if(!fileMode||doc==null||(!last&&(!changed||saving||recovering||fileBusy)))return true;
        while(recovering)await Task.Delay(35);
        recovering=true;
        try{
            await engine.Ask("file-recover",new O("doc",Snapshot(),"last",last,"dirty",changed));
            return true;
        }catch(Exception e){Notify("復旧用の保存に失敗　"+e.Message);return false;}
        finally{recovering=false;}
    }
    string ChooseSong(bool copy=false){
        var choose=new SaveFileDialog{Title=copy?"写しを保存":"名前を付けて保存",Filter=SongFilter,DefaultExt=".fuga",
            OverwritePrompt=true,InitialDirectory=SongFolder(),FileName=(songPath==""?"無題":Path.GetFileNameWithoutExtension(songPath))+(copy?" コピー":"")};
        return choose.ShowDialog(this)==true?choose.FileName:null;
    }
    async Task<bool> SaveSong(string action="save",bool choose=false,O modes=null,string destination=null){
        if(saving||mcpWriting||recording||editing||fileBusy||doc==null)return false;
        Silence();
        var path=destination??(choose||songPath==""||action=="copy"?ChooseSong(action=="copy"):songPath);
        if(String.IsNullOrEmpty(path))return false;
        saving=true;var tick=revTick;var current=doc;
        try{
            saved.Text="保存中…";
            var result=await engine.Ask("file-save",new O("doc",Snapshot(),"path",path,"action",action,"modes",modes??new O()));
            if(action!="copy"&&current==doc){
                fileState=result;songPath=result.S("path");if(tick==revTick)changed=false;
                mcpSignature=null;McpSync();UpdateFileTitle();
            }
            Notify((action=="copy"?"写しを保存　":"保存しました　")+Path.GetFileName(path));
            if(result.A("warnings").Count>0)MessageBox.Show(this,FileWarnings(result),"曲の情報");
            return tick==revTick&&current==doc;
        }catch(Exception e){UpdateFileTitle();Error(e);return false;}
        finally{saving=false;}
    }
    async Task<bool> ConfirmLeave(){
        if(!changed)return true;
        int reply=0;
        var panel=V(P("この曲には保存していない変更があります。"));
        var w=Dialog("変更を保存しますか？",panel,470);
        panel.Children.Add(H(Btn("保存する",()=>{reply=1;w.Close();},null,1),
            Btn("保存しない",()=>{reply=2;w.Close();},null,3),Btn("やめる",()=>w.Close())));
        w.ShowDialog();
        return reply==2||(reply==1&&await SaveSong());
    }
    async Task SwitchFile(string command,O packet,bool dirty=false){
        if(!await LeaveProject())return;
        fileBusy=true;mainGrid.IsEnabled=false;
        try{
            ApplyFile(await engine.Ask(command,packet),dirty);
        }catch(Exception ex){Error(ex);}
        finally{fileBusy=false;mainGrid.IsEnabled=true;}
    }
    async void OpenSong(string path=null){
        if(path==null){
            var choose=new OpenFileDialog{Filter=SongFilter+"|控え|*.fuga?|*.fuga??",Title="曲を開く",InitialDirectory=SongFolder()};
            if(choose.ShowDialog(this)!=true)return;
            path=choose.FileName;
        }
        await SwitchFile("file-open",new O("path",path),!path.EndsWith(".fuga",StringComparison.OrdinalIgnoreCase));
    }
    async void Projects(){
        if(!CanSwitch())return;
        filePrefs=await engine.Ask("file-list");
        var panel=V();var w=Dialog("ファイル",panel,650,610);
        panel.Children.Add(H(Btn("新規",()=>{w.Close();NewProject();}),Btn("開く…",()=>{w.Close();OpenSong();},null,2),
            Btn("保存",async()=>{w.Close();await SaveSong();},null,1),
            Btn("名前を付けて保存…",async()=>{w.Close();await SaveSong("save",true);}),
            Btn("写しを保存…",async()=>{w.Close();await SaveSong("copy");})));
        var reload=Btn("保存した状態に戻す",()=>{w.Close();OpenSong(songPath);});
        reload.IsEnabled=songPath!="";
        panel.Children.Add(H(reload,Btn("曲名を変更",()=>{w.Close();Rename(false);}),
            Btn("以前の曲を取り込む…",()=>{w.Close();LegacySongs();}),Btn("素材…",()=>{w.Close();Files();})));
        if(songPath!=""){
            try{
                string dir=Path.GetDirectoryName(songPath);
                var siblings=Directory.EnumerateFiles(dir,"*.fuga").Where(p=>String.Equals(Path.GetExtension(p),".fuga",StringComparison.OrdinalIgnoreCase)).OrderBy(p=>p).Take(64).ToList();
                if(siblings.Count>1){
                    panel.Children.Add(Rule());panel.Children.Add(T("同じフォルダーの曲",14,Txt,true));
                    foreach(var path in siblings){
                        string p=path;
                        bool active=String.Equals(songPath,p,StringComparison.OrdinalIgnoreCase);
                        var button=Btn((active?"▶  ":"    ")+Path.GetFileNameWithoutExtension(p),()=>{w.Close();OpenSong(p);},null,active?2:3);
                        button.IsEnabled=!active;panel.Children.Add(button);
                    }
                }
            }catch(IOException){}catch(UnauthorizedAccessException){}
        }
        panel.Children.Add(Rule());panel.Children.Add(T("最近使った曲",14,Txt,true));
        foreach(string path in filePrefs.A("recent")){
            string p=path;panel.Children.Add(Card(Path.GetFileName(p),p,()=>{w.Close();OpenSong(p);}));
        }
        panel.Children.Add(Rule());panel.Children.Add(T("復旧",14,Txt,true));
        var sessions=filePrefs.A("recovery").Rows;
        var last=sessions.FirstOrDefault(r=>r.B("last"));
        Action<O> restore=async r=>{w.Close();await SwitchFile("file-restore",new O("id",r.S("id")),true);};
        var lastBtn=Btn("最後のセッション",()=>restore(last));lastBtn.IsEnabled=last!=null;
        var autos=V();
        foreach(var row in sessions){
            var r=row;var date=new DateTime(1970,1,1,0,0,0,DateTimeKind.Utc).AddSeconds(r.N("time")).ToLocalTime();
            autos.Children.Add(Card(r.S("title"),date.ToString("yyyy/MM/dd HH:mm")+(r.B("newer")?"   未保存":""),()=>restore(r)));
        }
        panel.Children.Add(lastBtn);
        panel.Children.Add(new Expander{Header=T("自動保存から選ぶ",14,Txt,true),Content=autos});
        panel.Children.Add(Rule());
        var amount=Field(filePrefs.I("backups").ToString(),60);
        panel.Children.Add(H(FieldGroup("控えの数（0〜32）",amount),Btn("設定",async()=>{
            double v=Number(amount.Text,0,32);if(v!=(int)v)throw new Exception("整数を指定してください。");
            await engine.Ask("file-settings",new O("backups",(int)v));w.Close();Notify("控えの設定を保存しました。");
        })));
        panel.Children.Add(H(Btn(".fuga を関連付ける",()=>Association(true)),Btn("関連付けを外す",()=>Association(false))));
        panel.Children.Add(P("編集中は2分ごとに復旧用の写しを取り、7日間保管します。保存先の曲は手動で保存するまで変わりません。"));
        w.ShowDialog();
    }
    async void LegacySongs(){
        var panel=V(P("元のフォルダは変更しません。保存履歴は元の場所に残ります。"));var w=Dialog("以前の曲を取り込む",panel,530);
        foreach(var row in (await engine.Ask("file-legacy")).A("items").Rows){
            var r=row;panel.Children.Add(Card(r.S("title"),r.I("count")+" トラック",async()=>{
                var path=ChooseSong();if(path==null)return;
                w.Close();await SwitchFile("file-convert",new O("id",r.S("id"),"path",path));
            }));
        }
        w.ShowDialog();
    }
    async void Files(){
        if(!CanSwitch())return;
        fileState=await engine.Ask("file-info",new O("doc",Snapshot()));
        var panel=V(P(songPath==""?"無題":songPath),P(FileWarnings(fileState),Gold));
        var w=Dialog("素材と曲ファイル",panel,620,580);
        panel.Children.Add(H(Btn("すべて同梱して保存",async()=>{w.Close();await SaveSong("pack");}),
            Btn("すべて外に出して保存",async()=>{w.Close();await SaveSong("unpack");}),
            Btn("ファイル操作…",()=>{w.Close();Projects();})));
        if(fileState.A("derived").Count>0)panel.Children.Add(Btn("原曲から分離音を再生成",async()=>{
            w.Close();editing=true;
            try{Notify("分離中…");fileState=await engine.Ask("file-regenerate",new O("doc",Snapshot()));mcpSignature=null;McpSync();}
            finally{editing=false;}
            Files();
        },null,2));
        panel.Children.Add(P("分離結果は既定では同梱しません。外部素材は隣のフォルダへ書き出すか、素材ごとに参照先を選べます。"));
        var modes=new O();
        foreach(var row in fileState.A("assets").Rows){
            var r=row;var key=r.S("name");
            var kinds=new[]{"packed","external","derived"};
            bool stem=doc.A("references").Rows.Any(v=>v.S("src")==key&&v.ContainsKey("stemIndex"));
            var mode=Combo(stem?new[]{"同梱","外部","分離結果を省略"}:new[]{"同梱","外部"},Array.IndexOf(kinds,r.S("mode")),138);
            mode.SelectionChanged+=delegate{modes[key]=kinds[mode.SelectedIndex];};
            panel.Children.Add(Row(P(key),H(mode,Btn("探し直す",async()=>{
                var f=new OpenFileDialog{Title="素材を選ぶ",Filter="同じ形式の素材|*"+Path.GetExtension(key)};
                if(f.ShowDialog(w)!=true)return;
                bool network=new Uri(f.FileName).IsUnc||new DriveInfo(Path.GetPathRoot(f.FileName)).DriveType==DriveType.Network;
                if(network&&!Confirm("ネットワークの素材をこの曲に読み込みますか？"))return;
                await engine.Ask("file-relink",new O("doc",Snapshot(),"name",key,"path",f.FileName,"confirmed",network));
                w.Close();changed=true;revTick++;UpdateFileTitle();peaks.Clear();QueueWaves();Files();
            }))));
        }
        panel.Children.Add(Btn("素材の指定を保存",async()=>{w.Close();await SaveSong("save",false,modes);},null,1));
        w.ShowDialog();
    }
}
}
