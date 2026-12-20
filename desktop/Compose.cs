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

    void NewProject(){
        if(!CanSwitch()||requesting)return;
        var body=V();var win=Dialog("新規作成",body,494);
        body.Children.Add(Card("空の曲を作ってエージェントと始める","右の「接続」を入れ、お使いのエージェントに話しかけます。",async()=>{
            win.Close();await SwitchFile("file-new",new O());showAside=true;LayoutSize();
        },true));
        body.Children.Add(Card("ファイルから作る","標準 MIDI のテンポ、拍子、トラックと音色を取り込みます。",()=>{win.Close();MidiProject();}));
        body.Children.Add(Card("空の曲から始める","曲名、テンポ、拍子を決めて、手作業で始めます。",()=>{win.Close();TempoDialog(true);}));
        if(!config.B("paletteReady"))body.Children.Add(Btn("楽器の録音を追加する（無料・任意）",()=>{win.Close();InstallPalette();},null,3));
        body.Children.Add(Btn("キャンセル",()=>win.Close()));
        win.ShowDialog();
    }
    async void MidiProject(){
        var choose=new OpenFileDialog{Title="MIDI から新しい曲を作る",Filter="標準 MIDI|*.mid;*.midi"};
        if(choose.ShowDialog(this)!=true||!await LeaveProject())return;
        mainGrid.IsEnabled=false;editing=true;
        try{
            var next=await engine.Ask("new-midi",new O("path",choose.FileName));ApplyFile(await engine.Ask("file-adopt",new O("doc",next)),true);Fit();Align();
            Notify("MIDI から "+doc.A("tracks").Count+" パートを読み込みました。");
        }catch(Exception ex){MessageBox.Show(this,ex.Message,"MIDI の取り込み",MessageBoxButton.OK,MessageBoxImage.Warning);}
        finally{editing=false;mainGrid.IsEnabled=true;}
    }
    async void InstallPalette(){
        if(requesting||!CanSwitch())return;
        var body=V(T("録音された楽器を使う",14,Txt,true),
            P("弦、木管、ホルン、ピアノ、打楽器などの WAV 236件を GitHub から取得します。最大約593 MB。曲や設定を送ることはありません。"),
            P("Versilian Studios の VSCO 2 CE と VCSL（CC0）。ファイルごとに検証して保存します。中止した場合は次回続きから再開できます。",Mint,12));
        if(!Form("楽器の録音を追加",body,"ダウンロードする",null,500))return;
        Silence();editing=true;mainGrid.IsEnabled=false;BeginRequest("録音を確認中");
        try{
            var data=await RequestStep("palette-install",new O("confirm",true),"録音を準備しています");
            config["paletteReady"]=data.B("ready");
            Notify("楽器の録音 "+data.I("count")+" 件を確認しました。新規作成から使えます。");
        }catch(OperationCanceledException){Notify("音源の準備を中止しました。検証済みの録音は残っています。");}
        catch(Exception ex){MessageBox.Show(this,"録音の取得が完了しませんでした。再試行できます。\n"+ex.Message,"楽器の録音",MessageBoxButton.OK,MessageBoxImage.Warning);}
        finally{editing=false;mainGrid.IsEnabled=true;EndRequest();}
    }

    static TextBox BriefField(string value,int limit,double size=60){
        var f=Field(value);f.AcceptsReturn=true;f.TextWrapping=TextWrapping.Wrap;
        f.VerticalContentAlignment=VerticalAlignment.Top;f.MaxLength=limit;f.Height=size;f.VerticalScrollBarVisibility=ScrollBarVisibility.Auto;return f;
    }
    static string Clean(string text){return text.Replace("\r\n","\n").Replace("\r","\n").Trim();}
    void UpdateBrief(string purpose,string keep,string avoid,string memo){
        O prev=doc.D("brief");
        string[] keys={"purpose","keep","avoid","progress"};string[] parts={Clean(purpose),Clean(keep),Clean(avoid),Clean(memo)};
        bool different=false;var updated=prev.Copy();
        for(int i=0;i<keys.Length;i++){if(i<3&&prev.S(keys[i])!=parts[i])different=true;updated[keys[i]]=parts[i];}
        if(!different&&prev.S("progress")==parts[3])return;
        if(different)updated["revision"]=prev.I("revision")+1;
        Change(()=>doc["brief"]=updated);
        Notify("曲の制作目的と進捗メモを更新しました。");
    }
    void Brief(){
        var original=doc.D("brief");var purpose=BriefField(original.S("purpose"),260);
        var keep=BriefField(original.S("keep"),320);var avoid=BriefField(original.S("avoid"),320);
        var memo=BriefField(original.S("progress"),700,75);
        var fields=V(T(doc.S("title")+"   /   方針 v"+original.I("revision"),13,Mint,true),
            P("この曲で毎回守りたい内容を記入します。"),
            FieldGroup("目指す曲・雰囲気",purpose),FieldGroup("残すもの・受け入れ条件",keep),FieldGroup("避けたい表現",avoid),
            FieldGroup("進捗メモ　次に試したいこと",memo),
            P("曲のファイルに保存します。秘密情報や認証コードは書かないでください。"));
        if(Form("制作目的",fields,"この曲に保存",null,575))UpdateBrief(purpose.Text,keep.Text,avoid.Text,memo.Text);
    }

}
}
