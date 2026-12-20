using System;
using System.Collections.Generic;
using System.Linq;
using System.Windows;
using System.Windows.Controls;
using Button=System.Windows.Controls.Button;

namespace Fugavia {
partial class Studio {
    // The edit boundary is independent of the technique inspector and the loop selection.
    static readonly string[] targetKeys={"active","pick","all","master"};
    static readonly string[] spanKeys={"range","whole","bars","notes"};
    ComboBox partBox,spanBox;
    Button partsSetup,barsSetup;
    readonly HashSet<string> editableIds=new HashSet<string>(),referenceIds=new HashSet<string>();
    int targetIndex,spanIndex,firstBar=1,lastBar=1,scopeRevision;
    bool scopeLoading;
    string TargetKind{get{return targetKeys[targetIndex];}}
    string SpanKind{get{return TargetKind=="master"?"whole":spanKeys[spanIndex];}}
    Grid ScopeSelectors(){
        partBox=Combo(new[]{"選択パート","パート指定","全トラック","マスター"},0);
        spanBox=Combo(new[]{"選択区間","全長","小節指定","選択音符のみ"},0);
        partBox.ToolTip="編集先を選びます。パート指定では参照だけの声部も選べます。";
        spanBox.ToolTip="全長はタイムラインの選択を無視します。小節指定では開始と終了の小節を入力できます。";
        partsSetup=IB("\uE70F","パートの指定を変更",()=>{if(ChooseParts())ScopeChanged();});
        barsSetup=IB("\uE70F","開始と終了の小節を変更",()=>{if(ChooseBars())ScopeChanged();});
        foreach(var key in new[]{partsSetup,barsSetup}){key.Padding=new Thickness(3);key.Width=24;key.Visibility=Visibility.Collapsed;}
        var grid=G(new double[]{0,4,0},new double[]{-1,7,-1});
        Put(grid,T("編集対象",11,Muted,true),0);Put(grid,T("区間",11,Muted,true),0,2);
        Put(grid,Row(null,partsSetup,partBox),2);Put(grid,Row(null,barsSetup,spanBox),2,2);
        partBox.SelectionChanged+=delegate{
            if(scopeLoading||doc==null||partBox.SelectedIndex<0)return;
            int next=partBox.SelectedIndex;
            if(next==1){
                partBox.IsDropDownOpen=false;
                if(!ChooseParts()){SyncScopeBoxes();return;}
            }
            targetIndex=next;
            if(next!=0&&spanIndex==3)spanIndex=0;
            ScopeChanged();
        };
        spanBox.SelectionChanged+=delegate{
            if(scopeLoading||doc==null||spanBox.SelectedIndex<0)return;
            int next=spanBox.SelectedIndex;
            if(next==3&&targetIndex!=0){Notify("音符単位で編集する場合は「選択パート」を指定してください。");SyncScopeBoxes();return;}
            if(next==2){
                spanBox.IsDropDownOpen=false;
                if(!ChooseBars()){SyncScopeBoxes();return;}
            }
            spanIndex=next;ScopeChanged();
        };
        return grid;
    }
    void SyncScopeBoxes(){
        scopeLoading=true;
        partBox.SelectedIndex=targetIndex;
        spanBox.SelectedIndex=targetIndex==3?1:spanIndex;
        spanBox.IsEnabled=targetIndex!=3;
        partsSetup.Visibility=targetIndex==1?Visibility.Visible:Visibility.Collapsed;
        barsSetup.Visibility=SpanKind=="bars"?Visibility.Visible:Visibility.Collapsed;
        scopeLoading=false;
    }
    void ResetRequestScope(){
        editableIds.Clear();referenceIds.Clear();targetIndex=spanIndex=0;
        firstBar=lastBar=1;scopeLoading=true;scopeRevision++;SyncScopeBoxes();
    }
    void ScopeChanged(){
        scopeRevision++;SyncScopeBoxes();
        McpSync();
        RefreshScope();
    }

    StackPanel PartPicker(Dictionary<string,ComboBox> choices){
        var rows=V();var filter=Field("");var status=T("",12,Gold,true);
        var ids=doc.A("tracks").Rows.ToList();
        var items=new List<FrameworkElement>();
        Action count=()=>status.Text="編集 "+choices.Values.Count(x=>x.SelectedIndex==1)+"　 参照 "+choices.Values.Count(x=>x.SelectedIndex==2)+"　 対象外 "+choices.Values.Count(x=>x.SelectedIndex==0);
        for(int i=0;i<ids.Count;i++){
            O t=ids[i];string key=t.S("id");
            var role=Combo(new[]{"対象外","編集","参照のみ"},editableIds.Contains(key)?1:referenceIds.Contains(key)?2:
                (editableIds.Count==0&&key==tid?1:0),119);
            choices[key]=role;role.SelectionChanged+=delegate{count();};
            var title=T(t.S("name"),13,Txt,true);title.ToolTip=t.S("name");
            var desc=T(t.A("notes").Count+" 音　"+t.A("clips").Count+" クリップ",11,Muted);
            var line=Row(H(T((i+1).ToString("00"),12,t.S("color"),true,true),Gap(12)),role,V(title,desc));
            var item=Box(line,i%2==0?Panel:Base,7,0);items.Add(item);rows.Children.Add(item);
        }
        filter.TextChanged+=delegate{
            for(int i=0;i<ids.Count;i++)
                items[i].Visibility=ids[i].S("name").IndexOf(filter.Text.Trim(),StringComparison.CurrentCultureIgnoreCase)>=0?Visibility.Visible:Visibility.Collapsed;
        };
        Action<int> set=mode=>{
            for(int i=0;i<ids.Count;i++)if(items[i].Visibility==Visibility.Visible)choices[ids[i].S("id")].SelectedIndex=mode;
        };
        var scroll=Scroll(rows);scroll.MaxHeight=Math.Max(140,Math.Min(362,ActualHeight-435));
        count();
        return V(P("変更する声部を「編集」、手本にする声部を「参照のみ」にします。対象外の譜面は送りません。"),
            Space(7),FieldGroup("トラック名で絞り込む",filter),
            Row(T("表示中の行を一括指定",11,Muted),H(Btn("編集",()=>set(1)),Btn("参照のみ",()=>set(2)),Btn("対象外",()=>set(0)))),
            Space(7),scroll,Space(10),status);
    }
    bool ChooseParts(){
        var choices=new Dictionary<string,ComboBox>();
        return Form("パートの役割",PartPicker(choices),"この編成を使う",()=>{
            if(!choices.Values.Any(x=>x.SelectedIndex==1))throw new Exception("編集するパートを選択してください。");
            editableIds.Clear();referenceIds.Clear();
            foreach(var p in choices){
                if(p.Value.SelectedIndex==1)editableIds.Add(p.Key);
                if(p.Value.SelectedIndex==2)referenceIds.Add(p.Key);
            }
        },540);
    }
    bool ChooseBars(){
        int start=spanIndex==2?firstBar:(int)Math.Floor((Selected?a:cur)/tempo.Bar)+1;
        int end=spanIndex==2?lastBar:Selected?Math.Max(start,(int)Math.Ceiling(b/tempo.Bar-1e-8)):start;
        var from=Field(start.ToString(),114);var to=Field(end.ToString(),114);
        return Form("小節を指定",V(H(FieldGroup("開始小節",from),Gap(18),FieldGroup("終了小節",to)),
            P("終了小節も含みます。タイムラインの選択はそのまま残ります。")),"この区間を使う",()=>{
                double l=Number(from.Text,1,65536),r=Number(to.Text,1,65536);
                if(l>r||l%1!=0||r%1!=0||r*tempo.Bar>1000000)throw new Exception("開始と終了の小節番号を整数で指定してください。");
                firstBar=(int)l;lastBar=(int)r;
            });
    }
    List<O> EditRows(){
        if(targetIndex==3)return new List<O>();
        return doc.A("tracks").Rows.Where(t=>targetIndex==2||(targetIndex==1?editableIds.Contains(t.S("id")):t.S("id")==tid)).ToList();
    }
    string TargetDescription(){
        if(targetIndex==3)return "マスター出力";
        if(targetIndex==2)return "全トラック　"+doc.A("tracks").Count+" 本";
        if(targetIndex==1)return "編集 "+editableIds.Count+" 本　参照 "+referenceIds.Count+" 本";
        return Track==null?"パートを選択":Track.S("name");
    }
    void RefreshScope(){
        if(doc==null||tempo==null)return;

        if(!doc.A("tracks").Any()){
            focusBars.Text="新しい曲";focusName.Text="無題";
            focusNotes.Text="パートを追加するか、接続先に話しかけてください。";
            focusName.ToolTip=focusNotes.ToolTip=focusNotes.Text;return;
        }
        string kind=SpanKind;
        var rows=EditRows();
        focusName.Text=TargetDescription();
        focusName.ToolTip=targetIndex==1?
            "編集　"+String.Join("、",rows.Select(t=>t.S("name")))+"\n参照　"+String.Join("、",doc.A("tracks").Rows.Where(t=>referenceIds.Contains(t.S("id"))).Select(t=>t.S("name"))):focusName.Text;
        focusBars.Text=kind=="whole"?"全長":kind=="bars"?BarText((firstBar-1)*tempo.Bar,lastBar*tempo.Bar,tempo.Bar):
            kind=="notes"?chosen.Count+" 音を選択":Selected?BarText(a,b,tempo.Bar):"区間未選択";
        if(kind=="whole"){
            double end=targetIndex>=2?tempo.End:0;
            if(targetIndex<2)foreach(var part in rows){
                foreach(L n in part.A("notes").Lines)end=Math.Max(end,n.N(0)+n.N(1));
                foreach(O c in part.A("clips").Rows)end=Math.Max(end,tempo.Beat(tempo.Sec(c.N("at"))+c.N("len")));
            }
            if(end==0)end=EmptyPartLength();
            if(end>0)focusBars.Text="全長　"+BarText(0,end,tempo.Bar);
            focusNotes.Text=targetIndex==3?"ミックス後の音量・FX":rows.Sum(t=>t.A("notes").Count)+" 音　"+rows.Sum(t=>t.A("clips").Count)+" クリップ　全長を対象";
        }else if(kind=="notes"){
            focusNotes.Text=chosen.Count>0?"選んだ音符だけを変更":"ピアノロールで音符を選択";
        }else if(kind=="range"&&!Selected){
            focusNotes.Text="ドラッグで区間を選択、または「全長」に切替";
        }else{
            double l=kind=="bars"?(firstBar-1)*tempo.Bar:a,r=kind=="bars"?lastBar*tempo.Bar:b;
            string count=kind=="range"&&targetIndex==0?(analysis.ContainsKey("sentCount")?"　"+analysis.I("sentCount")+" 音":""):
                "　"+rows.Sum(t=>t.A("notes").Lines.Count(n=>n.N(0)>=l&&n.N(0)<r))+" 音";
            focusNotes.Text=Time(tempo.Sec(l))+" – "+Time(tempo.Sec(r))+count+
                (kind=="range"&&targetIndex==0&&chosen.Count>0?"（選択 "+chosen.Count+"）":"");
        }

        focusNotes.ToolTip=focusNotes.Text+"\n選択区間では区間内で始まる全声部の音を扱います。選択音符のみなら、間の音は含みません。";
    }
    double EmptyPartLength(){
        return Math.Max(1,Math.Ceiling(tempo.End/tempo.Bar-1e-8))*tempo.Bar;
    }
}
}
