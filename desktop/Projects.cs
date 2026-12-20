using System;
using System.IO;
using System.Text;
using System.Linq;
using System.Collections.Generic;
using System.Threading.Tasks;
using System.Globalization;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Controls.Primitives;
using System.Windows.Input;
using System.Windows.Media;
using System.Windows.Media.Imaging;
using System.Windows.Threading;
using System.Windows.Interop;
using System.Runtime.InteropServices;
using Microsoft.Win32;
using Brush=System.Windows.Media.Brush;
using Button=System.Windows.Controls.Button;
using System.Diagnostics;
namespace Fugavia {
partial class Studio {

    Window Dialog(string title,FrameworkElement content,double width=480,double height=0){
        var win=new Window{Title=title+"    ·    Fugavia",Owner=this,WindowStartupLocation=WindowStartupLocation.CenterOwner,ShowInTaskbar=false,Width=width,MaxWidth=Math.Max(580,ActualWidth-50),MaxHeight=Math.Max(400,ActualHeight-80),MinWidth=355,MinHeight=140};
        Dark(win);win.Background=C(Base);
        if(height==0)win.SizeToContent=SizeToContent.Height;else win.Height=height;
        var p=V(T(title,19,Txt,true),Space(13),content);
        win.Content=Scroll(Box(p,Base,19));win.PreviewKeyDown+=(o,e)=>{if(e.Key==Key.Escape){e.Handled=true;win.Close();}};
        win.PreviewKeyDown+=(o,e)=>GuideKey(win,e);
        return win;
    }
    bool Form(string title,StackPanel fields,string ok,Action validate=null,double width=470){
        var w=Dialog(title,fields,width);
        var err=P("",Red);err.Visibility=Visibility.Collapsed;fields.Children.Add(err);
        var accept=Btn(ok,()=>{
            try{if(validate!=null)validate();w.DialogResult=true;}
            catch(Exception ex){err.Text=ex.Message;err.Visibility=Visibility.Visible;}
        },null,1);
        accept.IsDefault=true;var cancel=Btn("キャンセル",()=>w.Close());cancel.IsCancel=true;
        fields.Children.Add(Space(16));fields.Children.Add(Row(null,H(cancel,Gap(),accept)));
        return w.ShowDialog()==true;
    }
    bool Confirm(string text){return MessageBox.Show(this,text,"Fugavia",MessageBoxButton.YesNo,MessageBoxImage.Question,MessageBoxResult.No)==MessageBoxResult.Yes;}
    static Button Card(string title,string desc,Action act,bool active=false){
        Button btn=Btn("",act,null,active?2:3);btn.HorizontalContentAlignment=HorizontalAlignment.Stretch;
        var body=V(T(title,13,active?Mint:Txt,true),Space(3),T(desc,11.5,Muted));body.Margin=new Thickness(3,5,3,5);btn.Content=body;
        btn.Margin=new Thickness(0,0,0,6);return btn;
    }
    static StackPanel FieldGroup(string name,UIElement input){
        var t=V(T(name,12,Muted,true),Space(4),input);t.Margin=new Thickness(0,4,0,9);return t;
    }
    bool CanSwitch(){
        if(recording){Notify("録音を停止してください");return false;}
        if(editing){Notify("処理が完了するまでお待ちください");return false;}
        return true;
    }
    async Task<bool> LeaveProject(){
        if(!CanSwitch())return false;
        if(saving||fileBusy||mcpWriting)return false;
        Silence();
        return !fileMode||await ConfirmLeave();
    }
    void Rename(bool fork){
        var name=Field(doc.S("title")+(fork?" コピー":""));
        if(Form(fork?"別名保存":"プロジェクト名",V(FieldGroup("曲名",name)),"保存",()=>{if(name.Text.Trim()=="")throw new Exception("曲名を入力してください");})){
            Change(()=>doc["title"]=name.Text.Trim().Substring(0,Math.Min(90,name.Text.Trim().Length)));
        }
    }
    void TempoSettings(){TempoDialog(false);}
    async void TempoDialog(bool create){
        if(!CanSwitch())return;
        var title=Field("");var rate=Field(create?"120":Num(Math.Round(tempo.Bpm(0),4)),114);
        var n=Field(create?"4":doc.A("meter").S(0),65);
        var dens=new[]{"1","2","4","8","16","32"};var denom=Combo(dens,create?2:Array.IndexOf(dens,doc.A("meter").S(1)),77);
        var area=V(create?FieldGroup("曲名",title):null,FieldGroup("テンポと拍子",H(rate,Gap(),T("BPM",12,Muted),Gap(26),n,Gap(),T("/"),Gap(),denom)));
        if(!create)area.Children.Add(P("先頭のテンポと拍子を変更します。曲中のテンポ変化は維持します。録音済みの音声は伸縮しません。"));
        double bpm=120;int beats=4;
        if(!Form(create?"新しいプロジェクト":"テンポと拍子",area,create?"作成":"適用",()=>{
            bpm=Number(rate.Text,5,900);beats=(int)Number(n.Text,1,32);
        }))return;
        var meter=new L(beats,int.Parse(dens[denom.SelectedIndex]));
        if(create){
            await SwitchFile("file-new",new O("title",title.Text.Trim()==""?"無題":title.Text,"bpm",bpm,"meter",meter));
        }else Change(()=>{doc["meter"]=meter;((L)doc.A("tempo")[0])[1]=bpm;});
    }
    async void Export(){
        if(!CanSwitch())return;
        var kind=Combo(new[]{"WAV　24 bit","FLAC　24 bit","MIDI　Type 1","M4A　AAC"},0);
        var part=new CheckBox{Content="選択範囲だけを出力　"+BarText(a,b,tempo.Bar),IsEnabled=Selected};
        kind.SelectionChanged+=delegate{part.IsEnabled=Selected&&kind.SelectedIndex!=2;if(!part.IsEnabled)part.IsChecked=false;};
        if(!Form("書き出し",V(FieldGroup("ファイル形式",kind),part,P("編集ミックスを書き出します。MIDIファイルには録音とFXは含まれません。曲と同じフォルダを既定に、書き出し先を選べます。")),"書き出す"))return;
        var args=new O("doc",Snapshot(),"kind",new[]{"wav","flac","mid","wav"}[kind.SelectedIndex]);
        if(part.IsChecked==true)args["region"]=new L(a,b);
        var ext=new[]{"wav","flac","mid","m4a"}[kind.SelectedIndex];
        var destDialog=new SaveFileDialog{Filter=ext.ToUpperInvariant()+"|*."+ext,FileName="Mix."+ext,InitialDirectory=SongFolder(),OverwritePrompt=true};
        if(destDialog.ShowDialog(this)!=true)return;
        Silence();editing=true;Notify("書き出し中…");
        try{
            var result=await engine.Ask("export",args);
            if(kind.SelectedIndex==3){
                var dest=Path.ChangeExtension(result.S("path"),".m4a");
                await ConvertAudio(result.S("path"),dest,true);
                result["name"]=Path.GetFileName(dest);result["path"]=dest;
            }
            File.Copy(result.S("path"),destDialog.FileName,true);
            result["path"]=destDialog.FileName;result["name"]=Path.GetFileName(destDialog.FileName);
            Notify(result.S("path"));
            var win=Dialog("書き出しました",V(T(result.S("name"),14,Mint,true),P(result.S("path")),Space(),Btn("保存先を開く",()=>Process.Start(new ProcessStartInfo(Path.GetDirectoryName(destDialog.FileName)){UseShellExecute=true}),null,3)),560);win.ShowDialog();
        }finally{editing=false;}
    }
    void ChooseImport(){
        var file=new OpenFileDialog{Title="音声・MIDIを読み込む",Filter="音声とMIDI|*.wav;*.flac;*.mp3;*.ogg;*.aif;*.aiff;*.mid;*.midi;*.m4a|すべてのファイル|*.*",Multiselect=true};
        if(file.ShowDialog(this)==true)ImportFileList(file.FileNames);
    }
    async void ImportFileList(string[] f){await Import(f);}
    async Task Import(string[] files){
        if(files.Length==1&&String.Equals(Path.GetExtension(files[0]),".fuga",StringComparison.OrdinalIgnoreCase)){OpenSong(files[0]);return;}
        if(!CanSwitch())return;Silence();editing=true;mainGrid.IsEnabled=false;
        string id=doc.S("id");var list=new List<O>();var errors=new List<string>();
        try{
            foreach(var file in files){
                string ext=Path.GetExtension(file).ToLowerInvariant();Notify(Path.GetFileName(file)+" を読み込み中…");
                try{
                    if(new[]{".clap",".vst3",".sfz",".sf2"}.Contains(ext)){await Inspect(file,"sample");continue;}
                    list.Add(await Ingest(id,file));
                }catch(Exception ex){errors.Add(Path.GetFileName(file)+"　"+ex.Message);}
            }
            if(list.Count>0){
                bool empty=doc.A("tracks").Count==0;var items=list.SelectMany(r=>r.A("tracks").Rows).ToList();
                if(items.Count+doc.A("tracks").Count>128)throw new Exception("トラック上限は128です。");
                if(items.Count>0){
                    Change(()=>{
                        if(empty){
                            var midi=list.FirstOrDefault(r=>r.ContainsKey("tempo"));
                            if(midi!=null)foreach(string k in new[]{"tempo","meter","markers","conductor","ppq"})if(midi.ContainsKey(k))doc[k]=midi[k];
                        }
                        foreach(var t in items){t["color"]=Palette[doc.A("tracks").Count%Palette.Length];doc.A("tracks").Add(t);}
                        tid=items[0].S("id");clipid=items[0].A("clips").Rows.Select(c=>c.S("id")).FirstOrDefault()??"";chosen.Clear();
                    });
                    ShowTrack();Align();Tab(Track.A("notes").Any()?"notes":"clip");if(empty)Fit();Notify(items.Count+" トラックを追加しました");
                }
            }
            if(errors.Count>0)throw new Exception(string.Join("\n",errors.Take(6)));
        }finally{mainGrid.IsEnabled=true;editing=false;}
    }
    double recordAt;
    async Task<O> ChooseAudioInput(Window owner,bool synth){
        var list=(await engine.Ask("record-inputs")).A("devices");
        if(!owner.IsVisible)return null;
        var input=Combo(list.Rows.Select((x,i)=>i==0?x.S("name"):i+"　"+x.S("name")),0,392);
        var format=Combo(new[]{"モノラル","ステレオ"},synth?1:0,180);
        var fields=V(P(synth?"外部シンセの音声出力をつないだ入力を選びます。送信停止までの演奏も録音されます。":"選んだ機器から音を録り、新しいオーディオトラックに追加します。"),
            FieldGroup("音声入力",input),FieldGroup("44.1 kHz　16 bit",format));
        var window=Dialog("音声の録音",fields,470);window.Owner=owner;
        fields.Children.Add(Row(null,H(Btn("キャンセル",()=>window.Close()),
            Btn(synth?"録音してMIDIを送る":"録音開始",()=>window.DialogResult=true,null,1))));
        if(window.ShowDialog()!=true)return null;
        var selected=list.D(input.SelectedIndex).Copy();selected["channels"]=format.SelectedIndex+1;
        return selected;
    }
    async Task AddRecording(double pos){
        var r=await engine.Ask("record-stop",new O("id",doc.S("id")));var t=r.A("tracks").D(0);var c=t.A("clips").D(0);
        c["at"]=pos;Change(()=>{doc.A("tracks").Add(t);tid=t.S("id");clipid=c.S("id");});ShowTrack();Tab("clip");Notify("録音を追加しました");
    }
    async void Record(){
        if(editing||requesting)return;
        editing=true;
        try{
        if(!recording){
            if(doc.A("tracks").Count>=128){Notify("上限は128トラックです。");return;}
            Silence();
            var options=await ChooseAudioInput(this,false);
            if(options==null)return;
            recordAt=cur;
            await engine.Ask("record",options);recording=true;recBtn.Content=T("録音停止",12,Red,true);Notify("●　録音中　もう一度録音ボタンを押すと停止します");
        }else{
            recording=false;recBtn.Content=Icon("\uE7C8",16,Red);
            await AddRecording(recordAt);
        }
        }catch(Exception e){Error(e);}
        finally{editing=false;}
    }
    void Help(){
        var d=V(T("選択して聴き比べる",14,Mint,true),
            P("目盛りか波形をドラッグすると小節と音型を確認できます。右クリックで再生位置を移動します。右の「接続」を入れ、お使いのエージェントに話しかけます。変更はすぐに反映されます。"),
            T("MIDI 楽器",14,Mint,true),
            P("上部の MIDI で入力機器を選び、鍵盤やパッドを演奏します。録音開始 → 停止 → 新規パートに追加。外部シンセには出力とチャンネルを選び「選択パートを送る」を押します。シンセの音声を録る場合は「送って音声も録る」で入力先を選びます。"),
            T("操作を記録",14,Mint,true),
            P("カメラのボタンか Ctrl＋Shift＋F12 で、Fugavia の画面を画像として保存できます。手順書を選ぶと操作説明も入力できます。同じ曲を開いている間は続きの手順を追加できます。"),
            T("技法を探す",14,Mint,true),
            P("「技法」または Ctrl＋K で選択区間と曲全体を検索し、該当区間を試聴できます。声部間の動きは「解析　全体」で調べます。MIDI 音符を使い、和声や装飾など解釈の余地があるものには「候補」と表示します。録音には先に音高推定が必要です。"),
            T("エージェントと聴き比べ",14,Mint,true),
            P("Ctrl＋L で接続欄を表示。選択を固定して鍵を掛けると編集範囲を制限できます。B で保存済みの原案と比較。作業記録で個別の変更を取り消せます。"),
            T("タイムラインと編集",14,Mint,true),
            P("1 範囲選択　2 クリップ移動・端のトリム　3 分割\nSpace 再生／一時停止　Enter 停止　Home 先頭　L ループ\nM ミュート　S ソロ　F 全体表示　Ctrl＋ホイール 拡大縮小\nShift＋ホイール 横移動　Ctrl＋I 素材の追加\nトラック数の右で高さを切替　F4 で下段を開閉　「パネル」で右欄を開閉"),
            T("ピアノロール",14,Mint,true),
            P("D 鉛筆　Q グリッドに揃える　右クリック 削除\nドラッグで移動、右端で長さ変更。下段で強さとCCを調整します。ピアノ鍵盤の左側をクリックすると音色と再生方式を設定できます。"),
            T("保存と機材",14,Mint,true),P("Ctrl＋S 保存　Ctrl＋Shift＋S 別名保存　Ctrl＋Z 元に戻す　Ctrl＋Y やり直す\nCtrl＋C / X / V コピー・切り取り・貼り付け　Ctrl＋D 複製\n「機材管理」から信頼できる機材を登録し、「音源・FX」で追加します。出力はWindowsの既定の再生機器を使います。"),T("Fugavia Desktop    ·    WPF  /  WASAPI  /  x64",11,Muted,true,true));
        Dialog("Fugavia の使い方",d,590).ShowDialog();
    }

}
}
