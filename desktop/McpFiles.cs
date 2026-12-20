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
    string StudioDestination(){return materialSlots.S("output",materialSlots.S("draft"));}
    bool StudioMaySave(){return songPath!=""&&materialSlots.S("overwrite")==songPath;}
    O StudioPermissions(){
        string target=materialSlots.S("draft");
        return new O("save",StudioMaySave(),"draft",target!=""&&!File.Exists(target),"export",StudioDestination()!="",
            "guide",materialSlots.B("guide")&&StudioDestination()!=""&&!Program.FileMcp,
            "pack",materialSlots.S("pack")!="","sampler",materialSlots.A("samples").Count,"harmonics",materialSlots.B("tone"));
    }
    void StudioGrants(StackPanel panel,Window win,O edit){
        panel.Children.Add(Rule());
        panel.Children.Add(P("エージェントの追加操作　この曲で必要なものだけ選択してください。"));
        var output=T(edit.S("output")==""?"未指定":Path.GetFileNameWithoutExtension(edit.S("output")),12,Gold);
        var choose=Btn("書き出し名…",()=>{
            var picker=new Microsoft.Win32.SaveFileDialog{Title="書き出しの共通ファイル名",DefaultExt=".wav",
                Filter="書き出し名|*.wav",InitialDirectory=SongFolder(),FileName="Mix.wav"};
            if(picker.ShowDialog(win)!=true)return;
            edit["output"]=picker.FileName;output.Text=Path.GetFileNameWithoutExtension(picker.FileName);
        },null,2);
        panel.Children.Add(Row(choose,Btn("解除",()=>{edit.Remove("output");output.Text="未指定";},null,3),output));
        panel.Children.Add(P("未指定時は試聴用の写しと同じ名前で書き出します。既存の出力は上書きしません。"));
        var save=new CheckBox{Content="今の曲ファイルへの上書き保存を許可",IsChecked=StudioMaySave(),IsEnabled=songPath!=""};
        var guide=new CheckBox{Content="Fugavia の画面を手順書または画像に記録する",IsChecked=edit.B("guide")};
        var tone=new CheckBox{Content="倍音から音源を1回作成・登録する",IsChecked=edit.B("tone")};
        foreach(var check in new[]{save,guide,tone}){panel.Children.Add(check);panel.Children.Add(Space(6));}
        var packLabel=T(edit.S("pack")==""?"未指定":Path.GetFileName(edit.S("pack")),12,Gold);
        panel.Children.Add(Row(Btn("音源パックを指定…",()=>{
            var index=new Microsoft.Win32.OpenFileDialog{Title="許可するフォルダ内の pack.json を選択",Filter="音源パック|pack.json"};
            if(index.ShowDialog(win)!=true||Path.GetFileName(index.FileName)!="pack.json")return;
            edit["pack"]=Path.GetDirectoryName(index.FileName);
            packLabel.Text=Path.GetFileName(edit.S("pack"));
        },null,2),Btn("解除",()=>{edit.Remove("pack");packLabel.Text="未指定";},null,3),packLabel));
        panel.Children.Add(P("このフォルダの索引と単音だけを1回取り込めます。"));
        var label=T(edit.A("samples").Count+" 件",12,Gold);
        var chooseSamples=Btn("サンプルを指定…",()=>{
            var picker=new Microsoft.Win32.OpenFileDialog{Filter="許可する録音|*.wav;*.flac;*.aif;*.aiff",Multiselect=true};
            if(picker.ShowDialog(win)!=true)return;
            if(picker.FileNames.Length>128){MessageBox.Show(win,"128ファイル以内で指定してください。");return;}
            edit["samples"]=new L(picker.FileNames.Cast<object>().ToArray());label.Text=picker.FileNames.Length+" 件";
        },null,2);
        panel.Children.Add(Row(chooseSamples,Btn("解除",()=>{edit.Remove("samples");label.Text="0 件";},null,3),label));
        var license=Field(edit.S("license"));
        panel.Children.Add(FieldGroup("出典・利用条件",license));
        panel.Children.Add(P("使用できる録音のみ指定してください。このPCに音源を1回登録できます。"));
        win.Closed+=delegate{
            if(materialSlots!=edit)return;
            edit.Remove("overwrite");
            if(save.IsChecked==true&&songPath!="")edit["overwrite"]=songPath;
            edit["tone"]=tone.IsChecked==true;edit["guide"]=guide.IsChecked==true;
            edit["license"]=license.Text;
        };
    }
    async Task<O> StudioFiles(McpProtocol peer,long version,string tool,O x){
        Need(fileMode,"曲ファイルで利用できる操作です。");
        if(tool=="save_song"){
            string action=x.S("action");
            bool copy=action=="copy",current=action=="save"&&songPath!="";
            string path=current?songPath:materialSlots.S("draft");
            Need(current?StudioMaySave():path!=""&&!File.Exists(path),"素材と書き出しで上書き許可または新しい試聴先を指定してください。");
            StudioGuard(peer,version);
            saving=true;Silence();
            int stamp=revTick;
            try{
                var savedState=await engine.Ask("file-save",new O("doc",Snapshot(),"path",path,"action",copy?"copy":"save","modes",new O(),"exclusive",!current));
                if(!current)materialSlots.Remove("draft");
                if(!copy){
                    if(songPath!=path)materialSlots.Remove("overwrite");
                    fileState=savedState;songPath=savedState.S("path");if(stamp==revTick)changed=false;
                    mcpSignature=null;McpSync();UpdateFileTitle();
                }
                return new O("saved",true,"copy",copy,"file",Path.GetFileName(path),"changed",changed,"warnings",savedState.A("warnings").Count);
            }finally{saving=false;}
        }
        string dest=StudioDestination();
        Need(dest!="","素材と書き出しで書き出し先を指定してください。");
        if(tool=="save_guide")return StudioGuide(dest,x);
        string format=x.S("format");
        bool pair=format=="pair";
        var kinds=pair?new[]{"wav","m4a","mid"}:new[]{format};
        var paths=kinds.Select(k=>Path.ChangeExtension(dest,"."+k)).ToArray();
        Need(paths.All(p=>!File.Exists(p)),"同名の出力があります。未使用の書き出し名を指定してください。");
        var score=Snapshot();
        bool region=x.ContainsKey("start")||x.ContainsKey("end");
        if(region)StudioInterval(x);
        var work=new Dictionary<string,string>();
        Silence();BeginRequest("演奏を書き出し中");
        try{
            foreach(var ext in kinds){
                string key=ext=="m4a"?"wav":ext;
                if(!work.ContainsKey(key)){
                    var args=new O("doc",score.Copy(),"kind",key,"studio",true);
                    if(region)args["region"]=new L(x.N("start"),x.N("end"));
                    else if(pair&&key=="wav")args["region"]=new L(0,Math.Max(tempo.Beat(score.D("rebuild").N("duration")),tempo.End));
                    var result=await RequestStep("export",args,key+" 書き出し中");
                    work[key]=result.S("path");
                }
                if(ext=="m4a"){
                    var path=Path.Combine(Path.GetDirectoryName(work["wav"]),Id()+".m4a");
                    await ConvertAudio(work["wav"],path,true);work[ext]=path;
                }
            }
            GuardRequest();StudioGuard(peer,version);
            for(int i=0;i<kinds.Length;i++)File.Copy(work[kinds[i]],paths[i],false);
            return new O("files",new L(paths.Select(s=>(object)Path.GetFileName(s)).ToArray()),"region",region);
        }finally{EndRequest();}
    }
    string studioGuidePath,studioGuideDoc;
    byte[] studioPrevious;
    int studioSection;
    O StudioGuide(string dest,O x){
        Need(materialSlots.B("guide")&&!Program.FileMcp&&IsVisible,"画面記録には表示中のFugaviaでの許可が必要です。");
        bool raw=x.S("format")=="png",append=x.S("format")=="append";
        string path=Path.ChangeExtension(dest,raw?".png":".html");
        byte[] png=Snap(mainGrid);
        if(append){
            Need(path==studioGuidePath&&studioGuideDoc==doc.S("id")&&studioPrevious!=null&&studioPrevious.Length<36000000);
            using(var file=new FileStream(path,FileMode.Open,FileAccess.ReadWrite,FileShare.None)){
                Need(file.Length==studioPrevious.Length);
                var check=new byte[studioPrevious.Length];
                int got=0;while(got<check.Length){int n=file.Read(check,got,check.Length-got);Need(n>0);got+=n;}
                Need(check.SequenceEqual(studioPrevious),"記録がほかで変更されています。");
                byte[] block=System.Text.Encoding.UTF8.GetBytes(GuideSection(studioSection+1,x.S("title"),x.S("memo"),png));
                file.Write(block,0,block.Length);studioPrevious=check.Concat(block).ToArray();studioSection++;
            }
        }else{
            byte[] data=raw?png:System.Text.Encoding.UTF8.GetBytes(ManualHead+GuideSection(1,x.S("title"),x.S("memo"),png));
            using(var file=new FileStream(path,FileMode.CreateNew,FileAccess.Write,FileShare.None))file.Write(data,0,data.Length);
            if(!raw){studioGuidePath=path;studioGuideDoc=doc.S("id");studioPrevious=data;studioSection=1;}
        }
        return new O("file",Path.GetFileName(path),"step",raw?0:studioSection);
    }
}
}
