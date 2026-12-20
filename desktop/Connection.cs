using System;
using System.IO;
using System.Linq;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Media;
using System.Reflection;

namespace Fugavia {
partial class Studio {
    StackPanel badges,operations;
    TextBlock online;
    Button connectToggle;
    long groupVersion=-1;
    bool lastListening;
    O lastLog;
    int undoBusy;

    UIElement MakeAssistant(){
        requestTimer.Tick+=delegate{UpdateRequest(phase);};
        var extras=new McpSkills().Additional;
        var path="'"+Assembly.GetEntryAssembly().Location.Replace("'","''")+"'";
        var start=V();
        connectToggle=Btn("待ち受けを入れる",()=>{
            if(!ListenMcp(mcpHost==null))MessageBox.Show(this,"別のウインドウで待ち受けを切ってからもう一度お試しください。","接続");
            RefreshConnection();
        },"オンの間は同じ利用者のMCPクライアントが曲全体を読み、配達確認後に直接編集できます。",1);
        online=P("",Muted,12);
        start.Children.Add(Row(T("接続",17,Paper,true),Btn("詳細",McpPanel,"選択の管理と登録コマンド",3)));
        start.Children.Add(Space(10));
        start.Children.Add(Row(T("1　接続を入れる",13,Txt,true),connectToggle));
        start.Children.Add(online);
        start.Children.Add(Btn("素材と書き出し",ReviewPanel,"MCP に許可する単独音、打音素材、新規の試聴先",3));
        if(McpPipe.Suffix!="")start.Children.Add(P("この画面の接続名"+McpPipe.Suffix,Gold));
        start.Children.Add(P("接続中は曲全体を読めます。編集を限定するには選択に鍵を掛けます。",Muted,12));
        start.Children.Add(Space(7));
        start.Children.Add(T("2　エージェントに登録",13,Txt,true));
        start.Children.Add(P("初回だけ、コマンドを PowerShell で実行します。",Muted,12));
        Func<string,string,Button> copy=(name,line)=>Btn(name,()=>{
            try{Clipboard.SetText(line);Notify(name+"　登録コマンドをコピーしました。");}
            catch{McpPanel();}
        },line,3);
        start.Children.Add(H(copy("Codex  コピー","codex mcp add fugavia -- "+path+" --mcp"+McpPipe.Suffix),Gap(5),
            copy("Claude Code  コピー","claude mcp add --scope user --transport stdio fugavia -- "+path+" --mcp"+McpPipe.Suffix)));
        start.Children.Add(P("追加のスキル "+extras.Count+" 件　"+String.Join("、",extras),extras.Count==0?Muted:Gold,11));
        start.Children.Add(Space(6));
        start.Children.Add(T("3　エージェントに話しかける",13,Txt,true));
        start.Children.Add(P("「Fugavia で、夜の街を走り抜けるような曲を作って。途中で静かになって、最後にもう一度盛り上げて」",Mint,13));
        start.Children.Add(Rule());
        start.Children.Add(Row(T("選択",15,Txt,true),H(Btn("＋ 固定",()=>PinMcpGroup(),null,2),
            Btn("管理",McpPanel,"固定の解除・追従・複数選択"))));
        start.Children.Add(Space(7));
        start.Children.Add(ScopeSelectors());
        focusName=T("",12,Txt,true);focusBars=T("",13,Gold,true);focusNotes=T("",11,Muted);
        start.Children.Add(Space(4));start.Children.Add(Row(null,focusBars,focusName));start.Children.Add(focusNotes);
        badges=V();start.Children.Add(badges);
        start.Children.Add(Rule());
        start.Children.Add(H(Btn("原案と聴き比べ",OriginalPanel,"B",2),Btn("原案に戻す",RestoreOriginal)));
        start.Children.Add(P("原案は保存した時の曲です。無題では最初のエージェント編集前の曲です。",Muted,12));
        start.Children.Add(Rule());
        start.Children.Add(T("作業記録",14,Txt,true));
        operations=V();start.Children.Add(operations);start.Children.Add(Rule());
        intentButton=Btn("制作目的",Brief);
        analyseTab=Btn("技法",()=>{viewingHistory=false;ShowAnalysis();});
        historyTab=Btn("メモ",()=>{viewingHistory=true;ShowAnalysis();});
        scopeBtn=Btn("合奏",()=>{scopeAll=!scopeAll;Selection();},"技法の解析範囲を切り替えます。");
        start.Children.Add(Row(H(analyseTab,historyTab),scopeBtn));
        analysisArea=V();start.Children.Add(analysisArea);
        start.Children.Add(intentButton);
        start.Margin=new Thickness(14,12,12,20);
        return Scroll(start);
    }
    void RefreshConnection(bool log=true){
        if(online==null||doc==null||loading)return;
        bool on=mcpHost!=null&&mcpHost.Listening;
        var clients=on?mcpHost.Clients():new string[0];
        online.Text=!on?"オフ　この画面は未接続":clients.Length>0?String.Join("\n",clients):"この画面で待ち受け中";
        online.Foreground=C(on?Mint:Muted);
        if(lastListening!=on){
            connectToggle.Content=on?"すべて切断":"待ち受けを入れる";StyleBtn(connectToggle,on?2:1);lastListening=on;
        }
        if(groupVersion!=mcpVersion){
            groupVersion=mcpVersion;
            badges.Children.Clear();
            foreach(var row in mcpGroups.Rows){
                var g=row;
                var toggle=Btn(g.B("locked")?"鍵を外す":"鍵を掛ける",()=>{
                    if(mcpPinned.Contains(g))g["locked"]=!g.B("locked");
                    else if(mcpPinned.Count<16){var pin=g.Copy();pin["locked"]=true;mcpPinned.Add(pin);}
                    else Notify("固定できるのは16組までです。");
                    McpSync();RefreshConnection();
                },null,3);
                badges.Children.Add(Row(new Border{Width=3,Background=C(g.S("color")),Margin=new Thickness(0,3,8,3)},
                    toggle,P(McpRange(g)+(g.B("stale")?"　再選択が必要":""),g.S("color"),12)));
            }
        }
        if(!log||lastLog!=null&&lastLog==mcpLog.FirstOrDefault())return;
        lastLog=mcpLog.FirstOrDefault();operations.Children.Clear();
        if(lastLog==null){operations.Children.Add(P("読み取りや変更の記録がここに表示されます。"));return;}
        foreach(var row in mcpLog){
            var item=row;
            var jump=Btn("",()=>JumpToEdit(item.D("detail")),"範囲を表示");
            jump.Content=P(item.S("text"),item.A("inverse").Count>0?Mint:Muted,12);
            jump.HorizontalContentAlignment=HorizontalAlignment.Stretch;
            jump.Padding=new Thickness(1);
            var revert=item.A("inverse").Count==0?null:Btn("戻す",()=>ReverseEdit(item),"この変更だけを取り消す",3);
            operations.Children.Add(Row(null,revert,jump));
        }
    }
    void LogRow(string client,string line,O detail,L inverse){
        if(mcpLog.Count>=30)mcpLog.RemoveAt(mcpLog.Count-1);
        mcpLog.Insert(0,new O("entry",Id(),"text",DateTime.Now.ToString("HH:mm:ss")+"  "+client+"  "+line,
            "detail",detail??new O(),"inverse",inverse??new L()));
    }
    void JumpToEdit(O detail){
        var target=doc.A("tracks").Rows.FirstOrDefault(t=>t.S("id")==detail.S("track"));
        if(target!=null)SelectTrack(target);
        if(detail.ContainsKey("start")){
            mcpPoint=detail.Copy();left=Math.Max(0,detail.N("start")-tempo.Bar);
            cur=anchor=detail.N("start");RefreshView();ShowTrack();
        }
    }
    async void ReverseEdit(O item){
        if(undoBusy!=0||mcpWriting||McpBusy()||!mcpLog.Contains(item))return;
        int before=revTick;undoBusy++;
        try{
            var result=await engine.Ask("history-restore",new O("doc",doc.Copy(),"inverse",item.A("inverse")));
            if(before!=revTick||mcpWriting||McpBusy()){Notify("後の編集があるため保留しました。");return;}
            Silence();Remember();doc=result;chosen.Clear();Finish();item["inverse"]=new L();
            LogRow("手動","個別に取消　"+item.S("text"),null,null);
        }catch(Exception e){Notify(e.Message);}
        finally{undoBusy--;}
    }
    void DrawGroups(DrawingContext d,bool piano,double h){
        foreach(var g in mcpGroups.Rows){
            if(g.B("stale")||g.N("end")<=g.N("start"))continue;
            double x=Math.Max(Rail,X(g.N("start"))),w=X(g.N("end"))-x;
            if(w<=0)continue;
            foreach(string key in g.A("tracks")){
                if(piano&&tid!=key)continue;
                int index=doc.A("tracks").FindIndex(t=>((O)t).S("id")==key);
                if(index<0)continue;
                double top=piano?0:Ruler+index*Lane-panY,height=piano?h:Lane;
                if(piano&&g.ContainsKey("pitch")){
                    top=(keyTop-g.A("pitch").I(1))*KeyHeight;
                    height=(g.A("pitch").I(1)-g.A("pitch").I(0)+1)*KeyHeight;
                }
                if(top>=h||top+height<=0)continue;
                var color=g.S("color");
                Segment(d,color,x,top+1,x+w,top+1,g.B("locked")?3:1);
                if(g.B("locked"))Fill(d,"#22"+color.Substring(1),x,top,w,height);
            }
        }
    }
}
}
