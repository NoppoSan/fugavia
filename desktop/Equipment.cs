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

    bool rangeFx;
    CheckBox rangeOption;
    void RackPanel(){
        O t=Track;bool main=masterRack||t==null;var row=main?doc:t;
        var db=config.D("devices");var fx=row.A("fx");
        var keys=db.Keys.Where(k=>db.D(k).S("kind")=="fx"&&db.D(k).S("scope")!=(main?"track":"master")).ToList();
        var choice=Combo(keys.Select(k=>db.D(k).S("name")),0);
        var region=rangeOption=new CheckBox{Content="選択範囲のみ",IsEnabled=Selected,IsChecked=rangeFx&&Selected};
        region.Click+=delegate{rangeFx=region.IsChecked==true;};
        var trackButton=Btn("トラック",()=>{masterRack=false;Tab("rack");},null,main?0:2);trackButton.IsEnabled=t!=null;
        var control=V(H(trackButton,Btn("マスター",()=>{masterRack=true;Tab("rack");},null,main?2:0)),
          Space(9),choice,Space(5),region,Space(6),Btn("＋ FXを追加",()=>{
              if(choice.SelectedIndex<0||fx.Count>=24){Notify("各ラックに24台まで追加できます。");return;}
              string k=keys[choice.SelectedIndex];
              bool bus=k=="mastering"||k=="section_send"||k=="room_bus"||k=="section_bus";
              if(bus&&k!="section_bus"&&fx.Rows.Any(o=>o.S("device")==k)){Notify("このラックに追加済みです。");return;}
              var values=new O();
              if(k=="section_bus"){
                  var free=Enumerable.Range(1,12).FirstOrDefault(gid=>!fx.Rows.Any(o=>o.S("device")==k&&o.D("params").I("group",1)==gid));
                  if(free==0){Notify("セクションの上限は12です。");return;}
                  values["group"]=free;
              }
              Change(()=>row.Ensure("fx").Add(new O("device",k,"params",values,"bypass",false,"range",!bus&&region.IsChecked==true&&Selected?new L(a,b):null)));
              if(lastHorizontal!=null)lastHorizontal.ScrollToRightEnd();
          },null,1),Space(5),Btn("機材管理",ManageGear,null,3));
        control.Children.Add(Btn("音量変化  "+row.A("faderCurve").Count+" 点",()=>FaderPoints(row),"拍ごとの相対音量を編集",3));
        control.Width=157;
        var gridLayout=G(new double[]{-1},new double[]{181,-1});
        Put(gridLayout,Scroll(Box(control,Base,9)),0);
        var line=H();
        if(!main){
            var inst=V(T("MIDI 音源",12,Mint,true),Space(9));inst.Width=200;
            if(t.A("notes").Count>0||t.A("clips").Count==0){
                var select=VoiceMenu(t.S("voice"));select.SelectionChanged+=delegate{if(select.SelectedIndex>=0){string k=VoiceKey(select);Change(()=>SetVoice(t,k,true));}};
                inst.Children.Add(select);
                inst.Children.Add(Btn("音源を探す・比較",SoundBrowser,null,2));
                if(t.S("mode")!="midi"){inst.Children.Add(Space());inst.Children.Add(Btn("MIDI 再生に切り替え",()=>Change(()=>t["mode"]="midi"),null,3));}
                string v=t.S("voice");
                if(" pno vln vc bass horn flute harp hps organ pizz vshort timp kit bells ".Contains(" "+v+" "))
                    inst.Children.Add(Btn(t.B("expressive")?"立体演奏　オン":"立体演奏　オフ",()=>Change(()=>t["expressive"]=!t.B("expressive")),"対応音源でステレオ録音と強弱・連打の違いを使います。トラック単位で元に戻せます。",t.B("expressive")?2:3));
                if(db.ContainsKey(v))GearParams(inst,db.D(v),t,"voiceParams");
                else inst.Children.Add(P("ピアノロールで音符を編集できます。"));
            }else inst.Children.Add(P("録音トラックにFXを追加できます。"));
            inst.Children.Add(Btn("トラック設定",TrackSettings,null,3));line.Children.Add(Unit(inst,true));
        }
        int i=0;
        foreach(O e in fx.Rows){
            int idx=i++;var s=e;var meta=db.D(s.S("device"));
            var title=T(meta.S("name","未登録の機材")+(s.S("device")=="section_bus"?" "+s.D("params").I("group",1):""),13,Txt,true);title.MaxWidth=145;title.ToolTip=title.Text;
            var power=Btn(s.B("bypass")?"OFF":"ON",()=>Change(()=>s["bypass"]=!s.B("bypass")),"バイパス切り替え",s.B("bypass")?3:2);
            var top=Row(H(power,Gap(5)),H(Btn("‹",()=>MoveFx(fx,idx,-1),"前へ"),Btn("›",()=>MoveFx(fx,idx,1),"後へ"),Btn("×",()=>Change(()=>fx.RemoveAt(idx)),"ラックから外す")),title);
            var range=s.A("range");var title2=range.Count==2?BarText(range.N(0),range.N(1),tempo.Bar):"全体";
            var scope=Btn(title2,()=>{
                if(range.Count==0&&!Selected){Notify("先に範囲を選択してください");return;}
                Change(()=>s["range"]=range.Count==2?null:new L(a,b));
            },"全体・選択範囲の切り替え",3);scope.FontSize=11;
            scope.IsEnabled=meta.S("scope","both")=="both";
            var group=V(top,Space(6),Row(T(meta.S("format").ToUpperInvariant(),11,Muted,true,true),H(scope,Btn("初期値",()=>Change(()=>s["params"]=new O())))),Rule());
            group.Width=253;
            GearParams(group,meta,s,"params");line.Children.Add(Unit(group,false));
        }
        if(fx.Count==0){
            var empty=V(T("インサートFX",13,Muted,true),P("左のメニューから追加"));empty.Margin=new Thickness(22,26,10,0);line.Children.Add(empty);
        }
        double offset=lastHorizontal!=null&&lastMode=="rack"?lastHorizontal.HorizontalOffset:0;
        double sy=lastHorizontal!=null&&lastMode=="rack"?lastHorizontal.VerticalOffset:0;
        lastMode="rack";lastHorizontal=Scroll(line,true);Put(gridLayout,lastHorizontal,0,1);lowerBody.Child=gridLayout;
        lastHorizontal.ScrollToHorizontalOffset(offset);lastHorizontal.ScrollToVerticalOffset(sy);
    }
    void FaderPoints(O item){
        var points=(L)Json.Clone(item.A("faderCurve"));
        var rows=new ListBox{Height=205,DisplayMemberPath=""};
        var beat=Field(cur.ToString("0.######",CultureInfo.InvariantCulture),135);
        var gain=Field("0",105);
        var body=V(P("フェーダーに加える音量を拍で指定します。点と点の間はなめらかにつながります。"),Space(),rows,Space(),
            H(FieldGroup("位置（拍）",beat),Gap(14),FieldGroup("音量（dB）",gain)));
        var dlg=Dialog(item==doc?"マスターの音量変化":item.S("name")+" の音量変化",body,430);
        Action refresh=()=>{
            rows.Items.Clear();
            foreach(var pt in points.Lines)rows.Items.Add(pt.N(0).ToString("0.######")+" 拍     "+pt.N(1).ToString("0.##")+" dB");
        };
        refresh();
        rows.SelectionChanged+=delegate{
            int i=rows.SelectedIndex;if(i<0||i>=points.Count)return;
            var pt=(L)points[i];
            beat.Text=pt.N(0).ToString("R",CultureInfo.InvariantCulture);gain.Text=pt.N(1).ToString("R",CultureInfo.InvariantCulture);
        };
        body.Children.Add(H(Btn("点を追加・更新",()=>{
            double x=Number(beat.Text,0,1000000),y=Number(gain.Text,-96,24);
            var list=points.Lines.Where(pt=>pt.N(0)!=x).Concat(new[]{new L(x,y)}).OrderBy(pt=>pt.N(0)).ToList();
            points.Clear();points.AddRange(list);refresh();
        },null,2),Btn("選択点を削除",()=>{
            if(rows.SelectedIndex>=0){points.RemoveAt(rows.SelectedIndex);refresh();}
        },null,3)));
        body.Children.Add(Rule());
        body.Children.Add(H(Btn("閉じる",()=>dlg.Close()),Btn("適用",()=>{dlg.Close();Change(()=>item["faderCurve"]=points);},null,1)));
        dlg.ShowDialog();
    }
    void MoveFx(L list,int i,int step){
        int j=i+step;if(j<0||j>=list.Count)return;
        Change(()=>{var slot=list[i];list.RemoveAt(i);list.Insert(j,slot);});
    }
    Border Unit(UIElement content,bool instrument){
        var card=Box(content,instrument?"#19282B":Panel,11,7,instrument?"#38554E":Line);card.Margin=new Thickness(7,8,2,8);card.VerticalAlignment=VerticalAlignment.Top;return card;
    }
    void GearParams(StackPanel dest,O meta,O slot,string key){
        foreach(O item in meta.A("params").Rows){
            O p=item;string id=p.S("id");double v=slot.D(key).N(id,p.N("initial"));
            if(meta.S("format")=="mixer"&&id=="group"){
                string[] titles={"1 弦","2 金管","3 木管","4 声","5 打楽器","6 リズム","7 鍵盤","8 鐘","9","10","11","12"};
                var groups=Combo(titles,(int)v-1);
                groups.SelectionChanged+=delegate{
                    int next=groups.SelectedIndex+1;
                    if(next<1||next==(int)v)return;
                    if(slot.S("device")=="section_bus"&&doc.A("fx").Rows.Any(x=>x!=slot&&x.S("device")=="section_bus"&&x.D("params").I("group",1)==next)){
                        groups.SelectedIndex=(int)v-1;Notify("そのセクションは追加済みです。");return;
                    }
                    Change(()=>slot.Sub(key)[id]=next);
                };
                dest.Children.Add(FieldGroup("セクション",groups));
            }else if(meta.S("format")=="sf2"&&meta.A("presets").Count>0){
                var list=Combo(meta.A("presets").Select((s,i)=>i+"   "+s),(int)v);
                list.SelectionChanged+=delegate{if(list.SelectedIndex>=0)Change(()=>slot.Sub(key)[id]=list.SelectedIndex);};
                dest.Children.Add(FieldGroup("プリセット",list));
            }else dest.Children.Add(Param(p.S("name"),p.N("min"),p.N("max"),v,p.N("step"),p.S("unit"),val=>Change(()=>slot.Sub(key)[id]=val)));
        }
        if(meta.A("params").Count==0)dest.Children.Add(P(meta.ContainsKey("kind")?"調整項目はありません。":"再登録するか、バイパスしてください。"));
    }
    void SetInventory(O r){
        foreach(string k in new[]{"voices","devices","monitorVoices","drumVoices"})config[k]=r[k];
        if(doc!=null){if(mode=="rack")Tab(mode);Invalidate();}
        if(InventoryChanged!=null)InventoryChanged();
    }
    async void ManageGear(){
        await RefreshInventory(true);Notify("機材を検索中…");var candidates=await engine.Ask("scan");
        var db=config.D("devices");
        var body=V();var win=Dialog("機材管理",body,640);
        var path=Field("");var registered=new HashSet<string>(StringComparer.OrdinalIgnoreCase);
        Action<string,string> go=async(file,role)=>{win.Close();await Inspect(file,role);};
        body.Children.Add(Row(Btn("機材フォルダ",()=>CallQuiet("devices-dir",new O()),null,2),H(Btn("再検索",()=>{win.Close();ManageGear();}),Btn("ファイルを選択",()=>{
            var picker=new OpenFileDialog{Title="プラグイン・音源・IR",Filter="機材|*.clap;*.vst3;*.sf2;*.sfz;*.wav;*.flac;*.aif;*.aiff"};
            if(picker.ShowDialog(win)==true)go(picker.FileName,"sample");
        },null,1))));
        body.Children.Add(P("Windows x64 のVST3・CLAP、SF2、SFZ、単音サンプル、畳み込み用IRを登録できます。バンドルはフォルダのフルパスでも指定できます。"));
        body.Children.Add(Row(null,Btn("確認",()=>go(path.Text,"sample"),null,3),path));body.Children.Add(Rule());
        body.Children.Add(T("登録済み",14,Mint,true));body.Children.Add(Space());
        foreach(string key in db.Keys.Where(k=>k.StartsWith("dev_"))){
            var k=key;var d=db.D(k);registered.Add(d.S("path"));
            var info=V(T(d.S("name")+"     "+d.S("format").ToUpperInvariant(),13,Txt,true),P(d.S("path")+"\n"+d.S("license")));
            body.Children.Add(Row(null,Btn("解除",async()=>{
                if(!Confirm("「"+d.S("name")+"」を登録解除しますか？　ファイルは残ります。"))return;
                win.Close();Silence();SetInventory(await engine.Ask("unregister",new O("device",k,"confirm",true)));ManageGear();
            },null,4),info));
        }
        if(registered.Count==0)body.Children.Add(P("外部機材は未登録です。内蔵FXはすぐに使用できます。"));
        body.Children.Add(Rule());body.Children.Add(T("追加候補",14,Txt,true));body.Children.Add(Space());
        foreach(var d in candidates.A("found").Rows.Where(s=>!registered.Contains(s.S("path")))){
            var item=d;body.Children.Add(Card(item.S("name")+"    ›",item.S("path"),()=>go(item.S("path"),item.S("role"))));
        }
        body.Children.Add(Rule());body.Children.Add(P("検索先\n"+string.Join("\n",candidates.A("folders").Cast<string>())));
        Notify("機材を検索しました");win.ShowDialog();
    }
    async Task Inspect(string path,string role){
        O d=await engine.Ask("inspect",new O("path",path,"role",role));
        string fmt=d.S("format");bool executable=fmt=="vst3"||fmt=="clap",sample=fmt=="sample"||fmt=="ir";
        var license=Field("");var choice=Combo(new[]{"音源　MIDIで演奏","IR　畳み込みリバーブ"},role=="ir"?1:0);
        var hash=Field(d.S("sha"));hash.IsReadOnly=true;hash.FontFamily=Mono;hash.FontSize=11;
        var content=V(T(d.S("name")+"    "+fmt.ToUpperInvariant(),14,Mint,true),P(d.S("binary")),FieldGroup("SHA-256",hash),
            sample?FieldGroup("用途",choice):null,FieldGroup("配布元・利用条件のメモ",license),
            P(executable?"このプラグインのコードがPC上で実行されます。配布元と利用条件を確認し、信頼できるファイルだけを登録してください。":"元のファイルを参照します。移動後や変更後には再登録が必要です。",Gold));
        if(!Form("機材の確認",content,executable?"信頼して読み込む":"登録",null,570))return;
        Notify("機材を確認中…");
        var r=await engine.Ask("register",new O("path",d.S("path"),"sha",d.S("sha"),"role",choice.SelectedIndex==1?"ir":"sample","license",license.Text,"confirm",true));
        SetInventory(r);Tab("rack");Notify(r.D("devices").D(r.S("key")).S("name")+" を登録しました");
    }

}
}
