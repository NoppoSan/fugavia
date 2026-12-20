using System;
using System.Linq;
using System.IO;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Threading;
using System.Threading.Tasks;
using System.Collections.Generic;
using Microsoft.Win32;
namespace Fugavia {
partial class Studio {
    event Action InventoryChanged;
    readonly DispatcherTimer inventoryClock=new DispatcherTimer{Interval=TimeSpan.FromSeconds(1.4)};
    string inventoryStamp="";
    bool refreshing;
    static string Stamp(){
        var file=new FileInfo(Bridge.FileAt(@"devices\catalog.json"));
        var bank=new DirectoryInfo(Bridge.FileAt(@"instruments\studio"));
        return (file.Exists?file.LastWriteTimeUtc.Ticks+"-"+file.Length:"-")+"/"+(bank.Exists?bank.LastWriteTimeUtc.Ticks:0);
    }
    void StartInventory(){
        inventoryStamp=Stamp();
        if(Program.Checking)return;
        inventoryClock.Tick+=delegate{CheckInventory();};
        Activated+=delegate{CheckInventory();};
        Closed+=delegate{inventoryClock.Stop();};
        inventoryClock.Start();
    }
    async void CheckInventory(){
        if(doc==null||closing||refreshing)return;
        try{await RefreshInventory(false);}catch(Exception e){Notify("音源一覧の更新を保留　"+e.Message);}
    }
    async Task RefreshInventory(bool force){
        if(refreshing)return;
        var stamp=Stamp();if(!force&&stamp==inventoryStamp)return;
        refreshing=true;
        try{
            var r=await engine.Ask("inventory");
            if(!closing){SetInventory(r);inventoryStamp=stamp;}
        }finally{refreshing=false;}
    }
    string Family(string key){
        O d=config.D("devices").D(key);
        return d.B("factory")?"収録":d.B("generated")?"作成":key.StartsWith("dev_")?"登録":"内蔵";
    }
    int DemoPitch(string key){
        if(key=="kit"||config.A("drumVoices").Contains(key))return 38;
        if(key.Contains("bass")||key.Contains("low")||key=="sub"||key=="reese")return 41;
        return 64;
    }
    O SoundRegion(){
        if(Track==null)throw new Exception("トラックを選んでください。");
        double start=Selected?a:cur;
        return new O("doc",Snapshot(),"track",Track.S("id"),"at",start,
             "end",Selected?b:tempo.Beat(tempo.Sec(start)+2.5),"drum",Track.B("drum"));
    }
    void AssignSound(string key,L eq=null){
        if(!config.D("voices").ContainsKey(key))throw new Exception("一覧を更新して、音源を選んでください。");
        var t=Track;
        if(t==null||(!t.A("notes").Any()&&t.A("clips").Any())){
            if(doc.A("tracks").Count>=128)throw new Exception("トラック上限です。");
            t=new O("id",Id(),"name",config.D("voices").S(key),"mode","midi","voice","pno",
                "color",Palette[doc.A("tracks").Count%Palette.Length],"vol",-3,"pan",0,"mute",false,"solo",false,
                "notes",new L(),"clips",new L(),"zones",new L(),"eq",new L(0,0,0),"channel",0);
            var title=t.S("name");t["name"]=title.Substring(0,Math.Min(title.Length,86));
        }
        Change(()=>{
            if(!doc.A("tracks").Contains(t)){
                doc.A("tracks").Add(t);tid=t.S("id");chosen.Clear();clipid="";
            }
            SetVoice(t,key,true);t["expressive"]=true;
            if(eq!=null)t["eq"]=eq;
        });
        ShowTrack();Tab("rack");Notify(config.D("voices").S(key)+" を設定しました。Ctrl+Z で戻せます。");
    }
    async void SoundBrowser(){
        if(!CanSwitch()||requesting)return;
        await RefreshInventory(true);
        Silence();
        var host=V();var dlg=Dialog("音源を探す",host,844);
        var query=Field("",248);
        var groups=Combo(new[]{"すべて","内蔵","収録","登録","作成"},0,111);
        var list=V();var scroll=Scroll(list);scroll.Height=308;
        var detail=V();var rows=G(new double[]{0},new double[]{395,16,-1});
        string pick=Track==null?"pno":Track.S("voice");
        var target=Track==null||(!Track.A("notes").Any()&&Track.A("clips").Any())?"新しいトラック":"「"+Track.S("name")+"」";
        string noteText=DemoPitch(pick).ToString();
        var count=T("",12,Muted);
        var status=P("",Gold);
        Action render=null;
        Action choose=()=>{
            detail.Children.Clear();var meta=config.D("devices").D(pick);
            if(!config.D("voices").ContainsKey(pick)){
                detail.Children.Add(P("割り当てた音源が見つかりません。機材管理から登録するか、代わりの音源を選んでください。",Gold));
                detail.Children.Add(P(pick));return;
            }
            var name=config.D("voices").S(pick);
            var key=pick;
            var note=Field(noteText,60);
            note.TextChanged+=delegate{noteText=note.Text;};
            var demo=Btn("▶　試聴",null,null,2);
            demo.Click+=async(s,e)=>{
                demo.IsEnabled=false;
                try{
                    status.Text="";await engine.Ask("preview-tone",new O("key",key,"pitch",(int)Number(note.Text,0,127)));
                }catch(Exception er){status.Text=er.Message;}finally{demo.IsEnabled=true;}
            };
            string info=meta.I("samples")>0?meta.I("samples")+" 録音　"+meta.I("layers")+" 段階　最大 "+meta.I("rounds")+" テイク":"";
            var line=V(T(Family(key)+"　"+meta.S("format").ToUpperInvariant(),12,Mint,true),
                Space(6),P(name,Txt,16),P(info!=""?info:meta.S("vendor","Fugavia")),
                P(meta.S("license","音符を入力して演奏できます。")),Space(7),
                H(T("試聴キー"),Gap(),note,Gap(),demo),Space(14),
                Btn(target+" に使う",()=>{dlg.Close();AssignSound(key);},null,1));
            var sw=meta.D("switches");
            if(sw.Count>0){
                var labels=string.Join("　",sw.Keys.Select(k=>Pitch(int.Parse(k))+" "+sw.S(k)));
                var infoLabel=P("奏法キー　"+labels,Mint);
                infoLabel.ToolTip=labels;
                infoLabel.MaxHeight=52;
                line.Children.Add(infoLabel);
            }
            line.ToolTip=meta.S("path",name);detail.Children.Add(line);
        };
        render=()=>{
            list.Children.Clear();
            string filter=query.Text.Trim();
            string family=groups.SelectedIndex>0?groups.SelectedItem.ToString():"";
            foreach(var k in config.D("voices").Keys){
                string key=k,name=config.D("voices").S(k);
                if(family!=""&&Family(k)!=family)continue;
                var label=Family(k)+"　"+name;
                if((label+" "+k+" "+config.D("devices").D(k).S("format")).IndexOf(filter,StringComparison.OrdinalIgnoreCase)<0)continue;
                var item=Btn(label,()=>{pick=key;noteText=DemoPitch(key).ToString();render();},name,key==pick?2:0);
                item.HorizontalContentAlignment=HorizontalAlignment.Left;item.Margin=new Thickness(0,1,3,1);
                list.Children.Add(item);
            }
            count.Text=list.Children.Count+" 音源";
            if(list.Children.Count==0)list.Children.Add(P("一致する音源がありません。"));
            choose();
        };
        host.Children.Add(Row(H(query,Gap(),groups),H(count,Gap(),Btn("再読み込み",async()=>await RefreshInventory(true),null,3))));
        host.Children.Add(Space(9));
        Put(rows,Box(scroll,Base,5),0);Put(rows,Box(detail,"#202A2B",15,5,"#405A54"),0,2);
        host.Children.Add(rows);host.Children.Add(status);
        host.Children.Add(Rule());
        var analyze=Btn("音色を解析・比較",()=>{dlg.Close();CompareSounds();},"選択区間、または再生位置から2.5秒",2);
        analyze.IsEnabled=Track!=null;
        host.Children.Add(Row(H(analyze,Btn("サンプラーを作る",()=>{dlg.Close();MakeSampler();},null,3),
            Btn("機材管理",()=>{dlg.Close();ManageGear();},null,3)),Btn("閉じる",()=>dlg.Close())));
        host.Children.Add(P("区間を選んで解析すると、音の特徴から近い楽器を探せます。"));
        query.TextChanged+=delegate{render();};groups.SelectionChanged+=delegate{render();};
        render();InventoryChanged+=render;
        try{dlg.ShowDialog();}finally{InventoryChanged-=render;}
    }
    async void MakeSampler(){
        var file=new OpenFileDialog{Title="短い単音の録音を選択",Filter="単音（1ファイル12秒まで）|*.wav;*.flac;*.aif;*.aiff",Multiselect=true};
        if(file.ShowDialog(this)!=true)return;
        var name=Field(Path.GetFileNameWithoutExtension(file.FileNames[0]));
        var key=Field("60",78);
        var layers=Field("1",72);
        var kit=new CheckBox{Content="打楽器用に基準音だけで鳴らす"};
        var auto=new CheckBox{Content="ファイル名の C4、F#4、60 などを基準音に使う",IsChecked=true};
        var license=Field("");
        var fields=V(FieldGroup("音源名",name),H(FieldGroup("基準音　C4 は60",key),Gap(20),FieldGroup("強弱の段階数",layers)),
            Space(9),auto,Space(),kit,Space(),P(file.FileNames.Length+" 件。基準音ごとに名前順で弱い音から並べ、各段階の録音を交互に使います。"),
            P("例　C4_1a、C4_1b、C4_2a、C4_2b なら、強弱2段階で各2テイク。"),
            P("奏法を分ける場合は C0_短奏__C4_1a、D0_長奏__C4_1a のように全ファイルに付けます。ピアノロールか鍵盤で C0、D0 を弾くと切り替わります。"),FieldGroup("出典・利用条件",license),
            P("原曲・分離素材を除く、ご自身が使用できる録音だけを登録してください。コピーをこのPCに保存します。",Gold));
        if(!Form("サンプラー",fields,"作成・登録",()=>{Number(key.Text,0,127);Number(layers.Text,1,16);},520))return;
        var packet=new O("confirm",true,"name",name.Text,"root",(int)Number(key.Text,0,127),"layers",(int)Number(layers.Text,1,16),
            "paths",file.FileNames,"drum",kit.IsChecked==true,"auto",auto.IsChecked==true,"license",license.Text);
        packet["doc"]=Snapshot();
        await AddSample("sampler",packet);
    }
    async Task AddSample(string op,O packet){
        var result=await engine.Ask(op,packet);
        SetInventory(result);
        var key=result.S("key");
        if(Confirm("「"+config.D("voices").S(key)+"」を登録しました。今すぐ使いますか？"))AssignSound(key);
    }
    async void CompareSounds(){
        Silence();
        O args=SoundRegion();
        Notify("音の立ち上がり、倍音、余韻を解析中…");
        var reply=await engine.Ask("timbre",args);
        if(Track==null||Track.S("id")!=args.S("track")){Notify("対象が変わったため比較を終了しました。");return;}
        var profile=reply.D("profile");var fields=V();var dialog=Dialog("音色を解析・比較",fields,715);
        var title=T(Track.S("name")+"　"+Time(tempo.Sec(args.N("at")))+" から最大6秒",14,Mint,true);
        var status=P("近さは音の特徴から求める相対値です。音源の特定や録音品質の評価には使えません。");
        var sample=Btn("▶　元の音",async()=>{await engine.Ask("preview-source",args);},null,2);
        fields.Children.Add(Row(title,sample));
        fields.Children.Add(P("基音の推定　"+Pitch(profile.I("key"))+"　　重心 "+profile.I("brightness")+" Hz　　立ち上がり "+profile.I("attack")+" ms　　減衰 "+profile.I("decay")+" ms",Txt));
        var harm=H();harm.Height=48;harm.VerticalAlignment=VerticalAlignment.Bottom;
        for(int i=0;i<profile.A("harmonics").Count;i++){
            var bar=new Border{Background=C(Mint),Width=29,Height=2+43*profile.A("harmonics").N(i),Margin=new Thickness(3,0,3,0),VerticalAlignment=VerticalAlignment.Bottom};
            bar.ToolTip=(i+1)+" 倍音";harm.Children.Add(bar);
        }
        fields.Children.Add(harm);
        fields.Children.Add(P("倍音 1 〜 16　　余韻の目安 "+profile.I("tail")+" ms　　雑音の目安 "+profile.S("noise")+" %　　ピークと実効値の差 "+profile.S("crest")+" dB"));
        fields.Children.Add(Rule());
        var useEq=new CheckBox{Content="低域・中域・高域の差をEQで補正して試聴・適用する",IsChecked=true};
        fields.Children.Add(useEq);fields.Children.Add(Space());
        var entries=V();
        foreach(var candidate in reply.A("candidates").Rows){
            var c=candidate;var key=c.S("key");var eq=c.A("eq");
            var row=Row(T(c.S("score")+"　"+c.S("name"),13,Txt,true),
               H(Btn("試聴",async()=>{await engine.Ask("preview-tone",new O("key",key,"pitch",c.I("pitch"),"eq",useEq.IsChecked==true?eq:new L(0,0,0)));},
                    "EQ　"+string.Join(" / ",eq)+" dB",2),
                 Btn("使う",()=>{dialog.Close();AssignSound(key,useEq.IsChecked==true?eq:null);},null,3)));
            row.Margin=new Thickness(0,2,6,2);entries.Children.Add(row);
        }
        var scroll=Scroll(entries);scroll.Height=192;fields.Children.Add(scroll);fields.Children.Add(status);
        if(Track.S("sourceRole")!="vocal"&&Track.S("sourceRole")!="stem"){
        fields.Children.Add(Row(Btn("この倍音から音源を作る",async()=>{
            var n=Field(Track.S("name")+" 再合成");
            if(!Form("音源を作る",V(FieldGroup("名前",n),P("ステレオ、強弱3段階、各3テイク。元の録音を使わずに合成します。")),"登録"))return;
            args["name"]=n.Text;args["confirm"]=true;dialog.Close();await AddSample("make-tone",args);
        },null,2),Btn("閉じる",()=>dialog.Close())));
        }else fields.Children.Add(Btn("閉じる",()=>dialog.Close()));
        Notify("音色を解析しました");dialog.ShowDialog();
    }
}
}
