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

    Border taskStrip;
    Button cancelTask;
    TextBlock taskState;
    ProgressBar taskProgress;
    string requestGroup,requestId,phase;
    bool cancelled,exitAfterRequest;
    void SetupRequestBar(){
        var host=new Grid();host.Children.Add(mainGrid);Content=host;
        taskState=T("",13,Txt,true);
        taskState.VerticalAlignment=VerticalAlignment.Center;taskState.MaxWidth=620;
        taskState.TextTrimming=TextTrimming.CharacterEllipsis;
        cancelTask=Btn("中止",CancelRequest,"この依頼だけを中止　Esc",2);
        taskProgress=new ProgressBar{Height=3,Minimum=0,Maximum=1,Foreground=C(Mint),Background=C(Line),BorderThickness=new Thickness(0),Margin=new Thickness(5,4,4,0)};
        taskStrip=Box(V(H(Gap(6),taskState,Gap(18),cancelTask),taskProgress),Panel,7,3,Line);
        taskStrip.Margin=new Thickness(14,0,0,29);taskStrip.HorizontalAlignment=HorizontalAlignment.Left;
        taskStrip.VerticalAlignment=VerticalAlignment.Bottom;taskStrip.Visibility=Visibility.Collapsed;
        host.Children.Add(taskStrip);
    }
    void UpdateRequest(string name){
        if(!requesting)return;
        phase=cancelled?"停止処理中":name;
        var portion=System.Text.RegularExpressions.Regex.Match(phase,@"^(?:旋律 |端末で編曲　)?(\d+)/(\d+)　");
        double part,total;
        if(portion.Success&&double.TryParse(portion.Groups[1].Value,out part)&&double.TryParse(portion.Groups[2].Value,out total)&&total>1){
            taskProgress.IsIndeterminate=false;taskProgress.Value=Bound((part-1)/total,0,1);
        }else taskProgress.IsIndeterminate=true;
        string time=(int)requestWatch.Elapsed.TotalSeconds+" 秒";
        taskState.Text=phase+"　"+time;taskState.ToolTip=taskState.Text;
    }
    void BeginRequest(string label){
        requestGroup=Id();requestId=null;cancelled=false;requesting=true;
        requestWatch.Restart();requestTimer.Start();UpdateRequest(label);
        cancelTask.IsEnabled=true;taskStrip.Visibility=Visibility.Visible;
    }
    void EndRequest(){
        requestGroup=requestId=null;requesting=false;requestTimer.Stop();requestWatch.Stop();
        taskStrip.Visibility=Visibility.Collapsed;
        if(exitAfterRequest){exitAfterRequest=false;Dispatcher.BeginInvoke(new Action(Close));}
    }
    void CancelRequest(){
        if(!requesting||cancelled)return;
        cancelled=true;cancelTask.IsEnabled=false;UpdateRequest("停止処理中");
        if(requestId!=null)CallQuiet("cancel",new O("requestId",requestId));
    }
    void GuardRequest(){
        if(cancelled||closing)throw new OperationCanceledException();
    }
    async Task<O> RequestStep(string op,O args,string label){
        GuardRequest();UpdateRequest(label);
        requestId=requestGroup+"-"+Id();
        args["requestId"]=requestId;
        try{
            var reply=await engine.Ask(op,args);
            GuardRequest();return reply;
        }catch{GuardRequest();throw;}
        finally{requestId=null;args.Remove("requestId");}
    }
    bool requesting;
    TextBlock focusName,focusBars,focusNotes;
    Button intentButton,analyseTab,historyTab;
    bool viewingHistory;
    readonly DispatcherTimer requestTimer=new DispatcherTimer{Interval=TimeSpan.FromSeconds(1)};
    Stopwatch requestWatch=new Stopwatch();
    void Selection(){
        if(doc==null)return;
        McpSync();RefreshConnection(false);
        if(rangeOption!=null){rangeOption.IsEnabled=Selected;if(!Selected)rangeOption.IsChecked=false;}
        rangeLabel.Text=Track==null?"":Track.S("name")+"　"+(Selected?BarText(a,b,tempo.Bar):"選択範囲なし");
        rangeLabel.MaxWidth=280;analysis=new O();analysisToken++;ShowAnalysis();
        analyzeTimer.Stop();analyzeTimer.Start();
    }
    O Query(){
        return new O("doc",Snapshot(),"a",a,"b",b,"track",tid,"all",scopeAll,"grid",Step);
    }
    async Task Analyze(){
        if(doc==null||closing||Track==null)return;
        int token=analysisToken;var data=await engine.Ask("analyze",Query());
        if(token==analysisToken&&!closing){analysis=data;ShowAnalysis();}
    }
    static string HitWhere(O h){
        int i=h.I("start")+1,j=h.I("end")+1;
        return (i==j?i.ToString():i+"–"+j)+" 小節";
    }
    string HitInfo(O h){
        return h.S("who")+"　"+HitWhere(h)+"　"+Time(tempo.Sec(h.N("at")))+" – "+Time(tempo.Sec(h.N("until")));
    }
    static string DescribeHit(O h){
        var steps=h.A("steps").Select(v=>Convert.ToInt32(v)).ToArray();
        return h.S("desc")+(h.S("type")=="B"&&steps.Length>0?"　移動幅 "+string.Join(" / ",steps.Take(8).Select(v=>v.ToString("+0;-0;0")))+" 半音":"");
    }
    void ShowAnalysis(){
        var area=analysisArea.Children;area.Clear();
        var brief=doc.D("brief");int rev=brief.I("revision");
        intentButton.Content="制作目的"+(rev>0?"  v"+rev:"");
        intentButton.ToolTip=brief.S("purpose")==""?"この曲の目的、残すもの、避けたい表現を指定":brief.S("purpose");
        RefreshScope();
        StyleBtn(analyseTab,viewingHistory?0:2);StyleBtn(historyTab,viewingHistory?2:0);
        scopeBtn.Visibility=viewingHistory?Visibility.Collapsed:Visibility.Visible;
        scopeBtn.Content=scopeAll?"解析　全体  ⇄":"解析　選択パート  ⇄";
        if(viewingHistory){
            if(!doc.A("log").Any())area.Add(P("この曲に保存した制作メモを表示します。"));
            foreach(var entry in doc.A("log").Rows.Reverse().Take(60)){
                area.Add(T(entry.S("where"),11,Muted,true));area.Add(P(entry.S("q"),Txt,13));area.Add(P(entry.S("who"),Gold,11));area.Add(P(entry.S("a")));area.Add(Rule());
            }
            return;
        }
        if(!analysis.ContainsKey("hits")){area.Add(P(Track==null?"MIDI トラックを選択してください。":"解析中…"));return;}
        var hits=analysis.A("hits").Rows.ToList();
        var first=hits.FirstOrDefault();
        var all=Btn("曲全体  "+analysis.I("total")+" 件  ›",()=>PatternList(false),"検出したすべての技法を検索　Ctrl＋K");all.FontSize=12;all.Padding=new Thickness(5,2,5,2);
        area.Add(Row(T("選択区間   "+analysis.I("hitCount")+" 件",12,Muted,true),all));
        if(first==null){
            area.Add(Space(10));area.Add(T(analysis.S("title"),15,Txt,true));area.Add(P(analysis.S("desc")));
        }else{
            var listen=IB("\uE768","検出区間を選択してループ再生",()=>ListenPattern(first),"試聴",3);listen.MinHeight=26;listen.Padding=new Thickness(5,2,5,2);
            area.Add(Space(5));
            area.Add(Row(null,listen,T(first.S("title")+(first.B("candidate")?"  候補":""),16,Txt,true)));
            var where=T(HitWhere(first)+"　"+first.S("who"),11,Muted);where.ToolTip=HitInfo(first);
            area.Add(Space(3));area.Add(where);
            var graph=TraceFigure(first);if(graph!=null){area.Add(Space(10));area.Add(graph);}
            area.Add(P(DescribeHit(first),Paper,12));
            var more=hits.Skip(1).GroupBy(h=>h.S("title")).Select(k=>k.First()).Where(h=>h.S("title")!=first.S("title")).Take(3);
            foreach(var x in more){
                var item=x;
                var link=Btn("",()=>ListenPattern(item),HitInfo(item)+"\n"+DescribeHit(item));
                link.HorizontalContentAlignment=HorizontalAlignment.Stretch;link.Padding=new Thickness(1,4,1,4);
                link.Content=Row(null,H(T(HitWhere(item),11,Muted),Gap(8),Icon("\uE768",11,Muted)),T(item.S("title")+(item.B("candidate")?"  候補":""),12,Txt));
                area.Add(Box(null,Line));((Border)area[area.Count-1]).Height=1;area.Add(link);
            }
            var full=Btn("選択区間の技法を見る  ›",()=>PatternList(true),"区間に重なるすべての候補を検索",3);
            full.Margin=new Thickness(0,6,0,0);area.Add(full);
        }
        var keys=analysis.A("keys");
        if(keys.Count>0){
            area.Add(Rule());
            area.Add(Row(T("選択パートの音域",11,Muted),T(Pitch(keys.I(0))+" – "+Pitch(keys.I(keys.Count-1)),12,Txt,true,true)));
            var names=keys.Select(z=>Convert.ToInt32(z)%12).Distinct().OrderBy(n=>n).Select(i=>Tones[i]);
            area.Add(P(string.Join("   ",names),Muted,12));
        }
    }
    FrameworkElement TraceFigure(O h){
        var values=new List<double>();
        if(h.A("steps").Count>0){values.Add(0);foreach(var s in h.A("steps").Take(14))values.Add(values.Last()+Convert.ToDouble(s));}
        else values.AddRange(h.A("points").Select(v=>Convert.ToDouble(v)));
        if(values.Count<2)return null;
        var drawing=new DrawingVisual();
        using(var g=drawing.RenderOpen()){
            Fill(g,"#17191C",0,0,260,61,2);
            for(int k=0;k<4;k++)Segment(g,Line,8,12+12*k,252,12+12*k);
            double min=values.Min(),max=values.Max(),step=226.0/(values.Count-1),px=0,py=0;
            for(int k=0;k<values.Count;k++){
                double x=17+step*k,y=max==min?30:46-32*(values[k]-min)/(max-min);
                if(k>0){
                    Segment(g,Gold,px,py,x,y,1.45);
                    if(values.Count<=6)Label(g,(values[k]-values[k-1]).ToString("+0;-0;0"),(px+x)/2-8,Math.Max(1,(py+y)/2-17),11,Paper,true,0,true);
                }
                g.DrawEllipse(C(Gold),null,new Point(x,y),2.8,2.8);px=x;py=y;
            }
        }
        return new Border{Background=new VisualBrush(drawing){Stretch=Stretch.Fill},Height=59,ToolTip=h.A("steps").Count>0?"各小節の相対的な移調幅（半音）":"発音順の音高。横軸は音の順番。"};
    }
    void ListenPattern(O hit){
        chosen.Clear();SetRange(hit.N("at"),hit.N("until"));left=Math.Max(0,a-tempo.Bar);
        if(b-a>WidthBeats*.85)scale=Bound((timeline.ActualWidth-Rail)/(b-a+2*tempo.Bar),.5,128);
        Align();loop=true;StyleBtn(loopBtn,2);RefreshView();StartAudio();
    }
    void PatternList(bool here=false){
        if(Track==null){Notify("解析するトラックを選択してください");return;}
        var query=Query();
        var body=V();
        var win=Dialog("技法を探す",body,670);
        var search=Field();search.ToolTip="技法名・分類・楽器名の一部で検索";
        var span=Combo(new[]{"選択区間","曲全体"},here?0:1,108);
        var filter=Combo(new[]{"全分類","動機","旋律","装飾","リズム","和声","声部","傾向"},0,90);
        var list=V();var results=Scroll(list);results.Height=Math.Max(170,Math.Min(415,ActualHeight-360));
        var status=T("",12,Muted);int page=0,epoch=0;
        Button prior=Btn("前へ"),next=Btn("次へ");var go=Btn("検索",null,null,1);search.MaxLength=128;
        Func<Task> update=async()=>{
            int num=++epoch;query["here"]=span.SelectedIndex==0;query["offset"]=page*40;
            query["filter"]=search.Text.Trim();query["group"]=filter.SelectedIndex==0?"":filter.SelectedItem.ToString();
            status.Text="検索中…";prior.IsEnabled=next.IsEnabled=false;
            try{
                var data=await engine.Ask("catalogue",query);
                if(epoch!=num||!win.IsVisible)return;
                list.Children.Clear();results.ScrollToTop();
                int total=data.I("total"),size=data.A("items").Count;
                status.Text=total==0?"一致する技法はありません":(page*40+1)+" – "+(page*40+size)+"  /  "+total+" 件";
                prior.IsEnabled=page>0;next.IsEnabled=page*40+size<total;
                foreach(var x in data.A("items").Rows){
                    var h=x;var head=H(T(h.S("group"),11,Muted),Gap(),T(h.S("title"),14,Txt,true),Gap(),T(h.B("candidate")?"候補":"",11,Gold));
                    var open=Btn("範囲選択",()=>{win.Close();chosen.Clear();SetRange(h.N("at"),h.N("until"));left=Math.Max(0,a-tempo.Bar);Align();RefreshView();},"現在の編集トラックは維持します",3);
                    var hear=IB("\uE768","該当区間を聴く",()=>{win.Close();ListenPattern(h);},"試聴");
                    var trace=T(HitInfo(h),11,Muted);trace.ToolTip=trace.Text;
                    var part=V(Row(null,H(open,hear),head),trace,P(DescribeHit(h),Paper,12),Rule());
                    list.Children.Add(part);
                }
            }catch(Exception ex){status.Text=ex.Message;}
        };
        prior.Click+=async delegate{page--;await update();};next.Click+=async delegate{page++;await update();};
        go.Click+=async delegate{page=0;await update();};go.IsDefault=true;
        span.SelectionChanged+=async delegate{page=0;await update();};filter.SelectionChanged+=async delegate{page=0;await update();};
        body.Children.Add(Row(H(span,filter,Gap(4)),go,search));
        body.Children.Add(P((scopeAll?"全体を解析":"選択パートを解析")+"　技法名や楽器名で検索できます。候補はMIDIの音程・音価から推定しています。"));
        body.Children.Add(results);body.Children.Add(Row(H(status),H(prior,next,Gap(10),Btn("閉じる",()=>win.Close()))));
        if(Program.Checking){win.WindowStartupLocation=WindowStartupLocation.Manual;win.Left=win.Top=-20000;}
        win.Loaded+=async delegate{
            search.Focus();await update();
            if(Program.Checking){
                await Task.Delay(120);
                try{Capture("desktop-techniques",(FrameworkElement)win.Content);}
                finally{win.Close();}
            }
        };
        win.Closed+=delegate{epoch++;};win.ShowDialog();
    }
}
}
