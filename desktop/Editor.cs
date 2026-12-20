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

    void Tab(string key){
        mode=key;foreach(var item in tabs)StyleBtn(item.Value,item.Key==mode?2:0);
        var box=editorControls.Children;box.Clear();var t=Track;
        if(key=="notes"){
            lowerBody.Child=notes;
            if(t!=null){
                box.Add(IB("\uE713","トラック設定、音色、再生方法",TrackSettings));
                box.Add(IB("\uE70F","鉛筆　D",()=>{pencil=!pencil;Tab(mode);},"",pencil?2:0));
                box.Add(Btn("Q",()=>EditNotes("quantize"),"音符をグリッドに揃える",3));
                box.Add(Btn("±",Transpose,"移調",3));box.Add(IB("\uE74D","選択音符を削除",()=>EditNotes("delete")));
                string[] ccKeys={"vel","11","1","64"};
                var controller=Combo(new[]{"ベロシティ","CC11 表情","CC1 揺れ","CC64 ペダル"},Array.IndexOf(ccKeys,cc),113);
                controller.SelectionChanged+=delegate{cc=ccKeys[controller.SelectedIndex];Invalidate();};
                box.Add(controller);box.Add(Gap(5));
            }
            notes.Cursor=pencil?Cursors.Pen:Cursors.Cross;Invalidate();
        }else if(key=="mix")MixerPanel();
        else if(key=="rack")RackPanel();
        else ClipPanel();
    }
    void Transpose(){
        var f=Field("1");int v=0;
        if(Form("移調",V(FieldGroup("半音数　下げる場合は負の値",f)),"適用",()=>v=(int)Number(f.Text,-48,48)))EditNotes("transpose",v);
    }
    ComboBox VoiceMenu(string current){
        var voices=config.D("voices");
        var list=voices.Keys.ToList();
        if(!list.Contains(current)&&current!="")list.Insert(0,current);
        var combo=Combo(list.Select(k=>voices.S(k,"見つからない音源　"+k)),list.IndexOf(current));combo.Tag=list;return combo;
    }
    string VoiceKey(ComboBox combo){return combo.SelectedIndex<0?"":((List<string>)combo.Tag)[combo.SelectedIndex];}
    static bool InsertGuitarAmp(O t,string key){
        if(key!="live_gtr"||t.A("fx").Rows.Any(f=>f.S("device")=="power_amp"))return false;
        if(t.A("fx").Count>=24)throw new InvalidOperationException("アンプを追加するためにFXを1台外してください。");
        t.Ensure("fx").Insert(0,new O("device","power_amp","params",new O(),"bypass",false));
        return true;
    }
    void SetVoice(O t,string key,bool midi){
        if(!config.D("voices").ContainsKey(key))return;
        if(t.S("voice")!=key){
            InsertGuitarAmp(t,key);
            t["voiceParams"]=new O();
        }
        t["voice"]=key;t["overrideVoice"]=true;t["drum"]=key=="kit"||config.A("drumVoices").Contains(key);
        if(midi)t["mode"]="midi";
        if(t.B("drum")||t.I("channel")==9){
            int c=t.B("drum")?9:0;t["channel"]=c;foreach(var n in t.A("notes").Lines)n[4]=c;
        }
    }
    void AddTrack(){
        if(doc.A("tracks").Count>=128)throw new Exception("上限は128トラックです");
        var name=Field("");var instrument=VoiceMenu("pno");
        if(!Form("MIDIトラックを追加",V(FieldGroup("トラック名　空欄の場合は音色名",name),FieldGroup("音源",instrument)),"追加"))return;
        string k=VoiceKey(instrument);int index=doc.A("tracks").Count;
        var t=new O("id",Id(),"name",name.Text.Trim()==""?config.D("voices").S(k):name.Text.Trim(),"voice","pno","mode","midi","color",Palette[index%Palette.Length],
          "pan",0,"vol",-3,"mute",false,"solo",false,"eq",new L(0,0,0),"clips",new L(),"notes",new L(),"zones",new L(),"channel",index%15+(index%15>=9?1:0),"drum",k=="kit");
        t["name"]=t.S("name").Substring(0,Math.Min(86,t.S("name").Length));SetVoice(t,k,true);
        Change(()=>{doc.A("tracks").Add(t);tid=t.S("id");scopeAll=false;chosen.Clear();});
        pencil=true;Tab("notes");Align();ShowTrack();
    }
    void TrackSettings(){
        var t=Track;if(t==null)return;
        var name=Field(t.S("name"));name.MaxLength=96;var inst=VoiceMenu(t.S("voice"));
        bool audio=t.A("clips").Any(),midi=t.A("notes").Any()||!audio;
        var k=new List<string>();if(audio)k.Add("audio");if(audio&&midi)k.Add("linked");if(midi)k.Add("midi");
        var source=Combo(k.Select(z=>z=="audio"?"録音のみ":z=="midi"?"MIDI音源":"録音 ＋ 変更部をMIDIで再演"),Math.Max(0,k.IndexOf(t.S("mode"))));
        var row=H();string color=t.S("color");var swatches=new List<Button>();
        foreach(var value in Palette){
            string temp=value;
            Button c=Btn("",null,temp);c.Width=32;c.Height=29;c.Background=C(temp);
            c.BorderThickness=new Thickness(2);if(temp.ToUpperInvariant()==color.ToUpperInvariant())c.BorderBrush=C(Txt);
            c.Click+=delegate{color=temp;foreach(var sw in swatches)sw.BorderBrush=sw==c?C(Txt):C("Transparent");};
            row.Children.Add(c);swatches.Add(c);
        }
        var order=Field((doc.A("tracks").IndexOf(t)+1).ToString(),88);
        var pan=Field(Num(t.N("pan")*100),116);
        var body=V(FieldGroup("名前",name),FieldGroup("トラックカラー",row),
            H(FieldGroup("並び順",order),Gap(22),FieldGroup("パン　左 −100 〜 右 100",pan)),
            FieldGroup("音源",inst),FieldGroup("再生方法",source));
        var dlg=Dialog("トラック設定",body,490);
        var ops=H();
        if(midi&&t.A("notes").Count>0)ops.Children.Add(Btn("MIDIを音声化",async()=>{dlg.Close();await Freeze(t);},null,3));
        if(audio)ops.Children.Add(Btn("音高を推定",async()=>{dlg.Close();await Infer(t);},null,3));
        ops.Children.Add(Btn("複製",()=>{
            if(doc.A("tracks").Count>=128)return;
            var other=t.Copy();other["id"]=Id();other["mute"]=true;other["solo"]=false;other["name"]=t.S("name").Substring(0,Math.Min(t.S("name").Length,87))+" コピー";
            foreach(O c in other.A("clips").Rows)c["id"]=Id();
            dlg.Close();Change(()=>{doc.A("tracks").Insert(doc.A("tracks").IndexOf(t)+1,other);tid=other.S("id");chosen.Clear();});ShowTrack();
        },null,3));
        body.Children.Add(ops);
        if(t.A("automation").Count>0){
            body.Children.Add(Space());body.Children.Add(Btn("区間ゲインをリセット　"+t.A("automation").Count+" 件",()=>{
                dlg.Close();Change(()=>t["automation"]=new L());
            },null,3));
        }
        if(midi&&!audio&&t.A("notes").Count>0){
            var sources=doc.A("tracks").Rows.Where(z=>z.A("clips").Count>0&&z.A("notes").Count==0).ToList();
            if(sources.Count>0){
                body.Children.Add(Rule());
                var choose=Combo(sources.Select(z=>z.S("name")),0);
                body.Children.Add(Row(null,Btn("録音を重ねる",()=>{
                    var original=sources[choose.SelectedIndex];dlg.Close();
                    Change(()=>{
                        var list=(L)Json.Clone(original.A("clips"));foreach(var c in list.Rows)c["id"]=Id();
                        t["clips"]=list;t["mode"]="linked";t["zones"]=new L();original["mute"]=true;original["solo"]=false;t["mute"]=false;
                    });
                },null,2),choose));
                body.Children.Add(P("同期済みの録音を重ね、元の録音トラックをミュートします。"));
            }
        }
        body.Children.Add(Rule());
        body.Children.Add(Row(Btn("トラック削除",()=>{
            if(!Confirm("「"+t.S("name")+"」をトラック一覧から外しますか？　元の素材は残ります。"))return;
            dlg.Close();Change(()=>{doc.A("tracks").Remove(t);chosen.Clear();});
        },null,4),H(Btn("キャンセル",()=>dlg.Close()),Btn("適用",()=>{
            int target=(int)Number(order.Text,1,doc.A("tracks").Count)-1;
            double position=Number(pan.Text,-100,100)/100;
            dlg.Close();Change(()=>{
                if(name.Text.Trim()!="")t["name"]=name.Text.Trim();
                t["color"]=color;SetVoice(t,VoiceKey(inst),false);t["mode"]=k[source.SelectedIndex];t["pan"]=position;
                var tracks=doc.A("tracks");tracks.Remove(t);tracks.Insert(target,t);
            });ShowTrack();
        },null,1))));
        dlg.ShowDialog();
    }
    async Task Freeze(O t){
        if(editing)return;
        if(t.A("clips").Any()&&!Confirm("このトラックの再生用クリップを新しいFLACに置き換えますか？　元のファイルは残ります。"))return;
        editing=true;Notify("MIDI音源をレンダリング中…");int tick=revTick;
        try{
            O c=await engine.Ask("freeze",new O("doc",Snapshot(),"track",t.S("id")));
            if(tick!=revTick){Notify("編集中に変更があったため音声化を反映しませんでした");return;}
            Change(()=>{t["clips"]=new L(c);t["mode"]="linked";t["zones"]=new L();clipid=c.S("id");});
            Notify("MIDI演奏をFLACに変換しました");
        }finally{editing=false;}
    }
    async Task Infer(O t){
        if(!Selected)throw new Exception("単音の録音から30秒以内の範囲を選んでください。");
        if(editing)return;
        editing=true;int tick=revTick;Notify("音高を推定中…");
        try{
            var list=(L)await engine.Send("detect",new O("doc",Snapshot(),"track",t.S("id"),"a",a,"b",b));
            if(tick!=revTick||list.Count==0){Notify("推定できる音符がありません");return;}
            if(doc.A("tracks").Count>=128)throw new Exception("上限は128トラックです");
            var fresh=new O("name",t.S("name").Substring(0,Math.Min(86,t.S("name").Length))+"　音高推定","color",Blue,"id",Id(),"notes",list,"clips",new L(),"zones",new L(),"mode","midi","voice","pno","pan",0,"vol",-3,"eq",new L(0,0,0),"solo",false,"mute",true);
            Change(()=>{doc.A("tracks").Add(fresh);tid=fresh.S("id");chosen.Clear();});Tab("notes");Align();ShowTrack();Notify(list.Count+" 音を推定しました。S でソロ再生できます。");
        }finally{editing=false;}
    }
    void Split(O c,double beat){
        if(c==null||Track==null)return;
        double cut=tempo.Sec(beat)-tempo.Sec(c.N("at")),len=c.N("len");
        if(cut<.005||len-cut<.005){Notify("クリップの途中を指定してください");return;}
        Change(()=>{
            c["original"]=c.N("original",c.N("start")+len);
            var r=c.Copy();r["id"]=Id();r["at"]=beat;r["len"]=len-cut;r["in"]=0;c["len"]=cut;c["out"]=0;
            if(c.B("reverse"))c["start"]=c.N("start")+len-cut;else r["start"]=c.N("start")+cut;
            Track.A("clips").Add(r);clipid=r.S("id");
        });
    }
    void DeleteClip(){
        if(Clip==null)return;
        Change(()=>{Track.A("clips").Remove(Clip);clipid="";if(!Track.A("clips").Any())Track["mode"]="midi";});
    }
    void ClipPanel(){
        var t=Track;
        if(t==null||!t.A("clips").Any()){lowerBody.Child=Box(P("タイムラインで音声クリップを選択してください。録音がないトラックは設定からMIDIを音声化できます。"),Base,16);return;}
        var c=Clip??ClipAt(t,cur)??t.A("clips").D(0);clipid=c.S("id");
        var items=H();var fields=new Dictionary<string,TextBox>();
        string[] ids={"at","start","len","gain","in","out"},names={"配置位置（拍）","開始（秒）","長さ（秒）","音量（dB）","フェードイン","フェードアウト"};
        for(int i=0;i<ids.Length;i++){
            string k=ids[i];fields[k]=Field(Num(c.N(k)),105);items.Children.Add(FieldGroup(names[i],fields[k]));items.Children.Add(Gap());
        }
        var apply=Btn("適用",()=>{
            var m=new O();foreach(var kv in fields)m[kv.Key]=Number(kv.Value.Text,kv.Key=="gain"?-96:kv.Key=="len"?.001:0,kv.Key=="gain"?36:kv.Key=="at"?1e6:86400);
            double full=c.N("original",c.N("start")+c.N("len"));if(m.N("start")+m.N("len")>full+.002)throw new Exception("音声素材の長さを超えています");
            Change(()=>{c["original"]=full;foreach(var z in m)c[z.Key]=z.Value;});
        },null,1);
        var ops=H(apply,Btn("ここで分割",()=>Split(c,cur),null,3),Btn("複製",()=>Change(()=>{
            var copy=c.Copy();copy["at"]=tempo.Beat(tempo.Sec(c.N("at"))+c.N("len"));copy["id"]=Id();t.A("clips").Add(copy);clipid=copy.S("id");
        }),null,3),Btn(c.B("reverse")?"逆再生を解除":"逆再生",()=>Change(()=>c["reverse"]=!c.B("reverse")),null,3),Btn("削除",DeleteClip,null,4));
        lowerBody.Child=Scroll(Box(V(T(Path.GetFileName(c.S("src")),13,t.S("color"),true),Space(),items,ops,P("移動ツールで位置や端をドラッグできます。音符とクリップは独立しています。")),Base,14),true);
    }
    FrameworkElement Param(string label,double min,double max,double current,double step,string unit,Action<double> apply){
        var s=Fader(min,max,current,step);
        var f=Field(Num(current),72);f.FontSize=11;f.MinHeight=22;f.Padding=new Thickness(4,1,3,1);f.FontFamily=Mono;f.Foreground=C(Mint);
        var small=T(unit,10,Muted);small.MinWidth=22;
        s.ValueChanged+=delegate{f.Text=Num(s.Value);};
        ApplySlider(s,()=>{if(s.Value!=current)apply(s.Value);});
        bool wasEdited=false;
        f.TextChanged+=delegate{if(f.IsKeyboardFocusWithin)wasEdited=true;};
        Action enter=()=>{
            if(!wasEdited)return;wasEdited=false;
            double n=Number(f.Text,min,max);
            if(step>0)n=Bound(min+Math.Round((n-min)/step)*step,min,max);
            if(n!=current)apply(n);
        };
        f.KeyDown+=(o,e)=>{if(e.Key==Key.Enter){e.Handled=true;enter();}};f.LostKeyboardFocus+=delegate{if(f.IsLoaded&&wasEdited)enter();};
        var box=V(Row(null,H(f,Gap(3),small),T(label,11.5,Muted)),s);box.ToolTip=label;return box;
    }
    readonly List<MixFader> strips=new List<MixFader>();
    void UpdateStripLevels(){
        if(mode!="mix")return;
        foreach(var f in strips)f.UpdateLevel(f.main?peak:meters.N(f.id));
    }
    sealed class MixFader:FrameworkElement{
        public readonly bool main;public readonly string id;
        readonly string color;
        readonly Studio parent;
        readonly O target;
        readonly string key;
        double db,level;bool dragged;
        public MixFader(Studio app,O item,bool master,string col,double height){
            parent=app;target=item;main=master;id=item.S("id");key=main?"master":"vol";db=item.N(key);color=col;
            Width=60;Height=height;Focusable=true;Cursor=Cursors.SizeNS;SnapsToDevicePixels=true;
            ToolTip="音量　ドラッグまたは上下キーで調整。ダブルクリックで 0 dB";
            MouseLeftButtonDown+=delegate(object o,MouseButtonEventArgs e){
                Focus();e.Handled=true;if(e.ClickCount>1){db=0;Commit();return;}
                dragged=true;CaptureMouse();Set(e.GetPosition(this).Y);
            };
            MouseMove+=delegate(object o,MouseEventArgs e){if(IsMouseCaptured)Set(e.GetPosition(this).Y);};
            MouseLeftButtonUp+=delegate{if(IsMouseCaptured){dragged=false;ReleaseMouseCapture();Commit();}};
            LostMouseCapture+=delegate{if(dragged){dragged=false;db=target.N(key);InvalidateVisual();}};
            KeyDown+=delegate(object o,KeyEventArgs e){
                if(e.Key==Key.Up||e.Key==Key.Down){db=Bound(db+(e.Key==Key.Up?.5:-.5),-48,6);InvalidateVisual();e.Handled=true;}
            };
            KeyUp+=delegate(object o,KeyEventArgs e){if(e.Key==Key.Up||e.Key==Key.Down){Commit();e.Handled=true;}};
        }
        void Commit(){
            if(db==target.N(key))return;
            if((main&&target==parent.doc)||(!main&&parent.doc.A("tracks").Contains(target)))parent.Change(()=>target[key]=db);
        }
        void Set(double y){db=Math.Round(Bound(6-(y-9)/Math.Max(1,ActualHeight-36)*54,-48,6)*2)/2;InvalidateVisual();}
        public void UpdateLevel(double p){if(Math.Abs(level-p)>.0001){level=p;InvalidateVisual();}}
        protected override void OnRender(DrawingContext d){
            double len=ActualHeight-36;if(len<10)return;
            Fill(d,"#01000000",0,0,60,ActualHeight);
            Fill(d,"#101214",26,7,4,len+5,2);
            for(int v=6;v>=-48;v-=6){
                double pos=9+(6-v)*len/54;
                Segment(d,v==0?Txt:"#5D6267",v==0?14:19,pos,35,pos);
                if(v==0||v==-24||v==-48)Label(d,v.ToString(),0,pos-6,9,Muted,false,18,true);
            }
            Fill(d,"#101214",44,8,6,len+2);
            double amount=Bound(1+Math.Log10(.001+level)/3,0,1);
            Fill(d,level>.94?Red:"#86C8AC",44,9+len*(1-amount),6,len*amount);
            double y=9+(6-Bound(db,-48,6))*len/54;
            Fill(d,"#101215",17,y-7,22,14,2);Fill(d,IsKeyboardFocused?Gold:Paper,18,y-6,20,12,1);
            Segment(d,"#25282B",18,y,38,y,1.5);
            Label(d,db.ToString("0.0"),12,ActualHeight-17,11,color,true,43,true);
        }
    }
    void MixerDetails(O t){
        var pan=Field(Num(t.N("pan")*100));
        string[] names={"低域 130 Hz","中域 1 kHz","高域 6.7 kHz"};
        var eqs=Enumerable.Range(0,3).Select(i=>Field(Num(t.A("eq").N(i)))).ToArray();
        var fields=V(FieldGroup("パン　−100 〜 100",pan));double pos=0;var levels=new L();
        for(int i=0;i<3;i++)fields.Children.Add(FieldGroup(names[i]+"　±15 dB",eqs[i]));
        if(Form(t.S("name")+"   /   パン・EQ",fields,"適用",()=>{
            pos=Number(pan.Text,-100,100)/100;levels.Clear();foreach(var f in eqs)levels.Add(Number(f.Text,-15,15));
        }))Change(()=>{t["pan"]=pos;t["eq"]=levels;});
    }
    void MixerPanel(){
        var line=H();strips.Clear();var bank=G(new double[]{-1},new double[]{-1,64});
        int index=0;
        foreach(var item in doc.A("tracks").Rows.Concat(new[]{doc})){
            var t=item;bool main=t==doc;string color=main?Gold:t.S("color");
            var strip=V();strip.Width=61;
            strip.Children.Add(Box(null,color));((Border)strip.Children[0]).Height=3;
            var name=Btn("",()=>{if(main){masterRack=true;Tab("rack");}else{SelectTrack(t);ShowTrack();}},main?"マスター FX":t.S("name"));
            name.MinHeight=22;name.Padding=new Thickness(2,1,2,1);
            name.Content=T(main?"MASTER":(++index).ToString("00")+" "+t.S("name"),11,color,true);strip.Children.Add(name);
            if(!main){
                var pair=H();
                foreach(string k in new[]{"mute","solo"}){
                    string id=k;var b=Btn(id=="mute"?"M":"S",()=>Change(()=>t[id]=!t.B(id)),id=="mute"?"ミュート":"ソロ",t.B(id)?2:3);
                    b.Width=26;b.Padding=new Thickness(2);b.MinHeight=20;b.FontSize=11;pair.Children.Add(b);
                }
                strip.Children.Add(pair);
            }else strip.Children.Add(Space(20));
            var fader=new MixFader(this,t,main,color,Bound(lowerBody.ActualHeight-93,96,300));strips.Add(fader);strip.Children.Add(fader);
            var actions=H();
            var fx=Btn("FX",()=>{if(!main)SelectTrack(t);masterRack=main;Tab("rack");},"エフェクト",t.A("fx").Count>0?2:0);
            fx.MinHeight=21;fx.FontSize=11;fx.Width=main?56:26;fx.Padding=new Thickness(1);actions.Children.Add(fx);
            if(!main){
                var eq=Btn("EQ",()=>MixerDetails(t),"パンとEQ");eq.FontSize=11;eq.Padding=new Thickness(1);eq.MinHeight=21;eq.Width=26;actions.Children.Add(eq);
            }
            strip.Children.Add(actions);
            var frame=Box(strip,main?"#2F3237":t==Track?"#34373C":Base,0,0,Line);frame.BorderThickness=new Thickness(0,0,1,0);
            if(main)Put(bank,Scroll(frame),0,1);else line.Children.Add(frame);
        }
        double x=lastHorizontal!=null&&lastMode=="mix"?lastHorizontal.HorizontalOffset:Track==null?0:Math.Max(0,doc.A("tracks").IndexOf(Track)-1)*62;
        lastHorizontal=Scroll(line,true);lastMode="mix";Put(bank,lastHorizontal,0);lowerBody.Child=bank;lastHorizontal.ScrollToHorizontalOffset(x);
        UpdateStripLevels();
    }
    ScrollViewer lastHorizontal;string lastMode="";
    void SetHorizontal(UIElement element,double initial=0){
        double offset=lastHorizontal!=null&&lastMode==mode?lastHorizontal.HorizontalOffset:initial;
        double y=lastHorizontal!=null&&lastMode==mode?lastHorizontal.VerticalOffset:0;
        var sc=Scroll(element,true);lastMode=mode;lastHorizontal=sc;lowerBody.Child=sc;
        sc.ScrollToHorizontalOffset(offset);sc.ScrollToVerticalOffset(y);
    }

}
}
