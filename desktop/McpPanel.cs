using System;
using System.Collections.Generic;
using System.Linq;
using System.Reflection;
using System.Threading.Tasks;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Threading;

namespace Fugavia {
partial class Studio {
    McpPipe mcpHost;
    Button mcpButton;
    Window mcpWindow;
    string mcpSent;
    readonly List<O> mcpLog=new List<O>();
    readonly DispatcherTimer mcpTimer=new DispatcherTimer{Interval=TimeSpan.FromMilliseconds(350)};
    bool ListenMcp(bool on){
        if(!on){
            if(mcpRangePlay&&!mcpComparing)Silence();
            if(mcpHost!=null){mcpHost.Dispose();mcpHost=null;}
            materialSlots.Clear();
            return true;
        }
        if(Program.Checking)return false;
        try{
            if(mcpHost==null)mcpHost=new McpPipe((peer,tool,args)=>Dispatcher.InvokeAsync(()=>DispatchMcp(peer,tool,args)).Task.Unwrap());
            mcpHost.Listening=true;return true;
        }catch{
            Notify("待ち受けは1画面だけです。ほかの画面でオフにしてから再試行してください。");
            return false;
        }
    }
    void StartMcp(){
        McpSync();
        mcpTimer.Tick+=delegate{
            var n=mcpHost==null?0:mcpHost.Clients().Length;
            if(showAside)RefreshConnection();
            string text=mcpHost==null||!mcpHost.Listening?"接続":n==0?"待受中":"接続 "+n;
            if((string)mcpButton.Content!=text){
                mcpButton.Content=text;StyleBtn(mcpButton,mcpHost!=null&&mcpHost.Listening?2:3);
            }
        };
        mcpTimer.Start();
    }
    void StopMcp(){
        mcpTimer.Stop();
        if(mcpHost!=null)mcpHost.Dispose();
    }
    Task<O> DispatchMcp(McpProtocol peer,string tool,O args){
        if(!peer.Active)return Task.FromResult(new O("refused","待ち受けが切れました。"));
        if(tool=="add_effect"&&rangeFx&&Selected){
            var scoped=args.Copy();scoped["action"]="add_region";scoped["start"]=a;scoped["end"]=b;
            if(!scoped.ContainsKey("version"))scoped["version"]=mcpVersion;
            return RunStudioTool(peer,"edit_rack",scoped);
        }
        if(StudioTools.Roles.ContainsKey(tool))return RunStudioTool(peer,tool,args);
        if(tool=="get_lane_view"||tool=="set_lane_view")return Task.FromResult(LaneViewMcp(peer,tool,args));
        if(McpTools.Actions.Rows.Any(t=>t.S("name")==tool))return WriteMcp(peer,tool,args);
        return ReadMcp(peer.Client,tool,args);
    }
    void LogMcp(string client,string tool,O args,O data){
        string what=tool;
        int count=0;
        if(tool=="list_effects"||tool=="list_instruments"){
            what=(tool=="list_effects"?"FX":"音源")+"一覧  "+data.A("devices").Count+" 件";
        }else if(tool=="get_project"){
            count=data.A("tracks").Rows.Sum(t=>t.I("notes"));
            what="曲の概要  曲全体"+
                "  "+data.A("tracks").Count+" 本・"+count+" 音の集計";
        }else if(tool=="get_selection"){
            what="選択  "+data.A("groups").Count+" 組  "+String.Join("、",data.A("groups").Rows.Select(McpRange));
        }else{
            string id=args.S("selection_id",args.S("target",""));int k=-1;
            if(id.StartsWith(mcpEpoch+"-"))Int32.TryParse(id.Substring(mcpEpoch.Length+1),out k);
            string region=k>=0&&k<mcpGroups.Count?McpRange(mcpGroups.D(k)):"曲全体";
            if(id=="")region=args.S("track","全パート")+"  "+Num(args.N("start"))+" – "+Num(args.N("end",tempo.End))+" 拍";
            what=region+"  ·  "+(tool=="inspect_attacks"?data.A("events").Count+" 打の伴奏比":tool=="get_notes"?data.A("notes").Count+" 音を読取":
                tool=="get_analysis"?data.I("notes")+" 音を解析":tool=="measure"?"測定 1 件":"比較 1 件");
        }
        LogRow(client,what,null,null);
        if(mcpLog.Count>30)mcpLog.RemoveAt(mcpLog.Count-1);
    }
    O McpDocument(O song){
        var snapshot=new O();
        foreach(string field in new[]{"id","meter","tempo","key","master","fx","eq","references","scoreEnd","faderCurve"})
            if(song.ContainsKey(field))snapshot[field]=Json.Clone(song[field]);
        snapshot["markers"]=Json.Clone(song.A("markers"));
        snapshot["tracks"]=Json.Clone(song.A("tracks"));
        return snapshot;
    }
    async Task<O> ReadMcp(string client,string tool,O args){
        var busy=new O("refused","選択が変わったか、編集中です。選択を読み直してください。");
        if(loading||closing||drag!=""||doc==null)return busy;
        McpSync();string epoch=mcpEpoch;
        try{
            var request=new O("epoch",epoch,"tool",tool,"arguments",args);
            if(mcpSent!=epoch){
                var state=new O("filename",songPath==""?"無題":System.IO.Path.GetFileName(songPath),"version",mcpVersion,"epoch",epoch,"length",tempo.End,
                    "doc",McpDocument(doc),"groups",Json.Clone(mcpGroups));
                request["state"]=state;
            }
            var result=await engine.Ask("mcp-read",request);
            McpSync();
            if(closing||loading||drag!=""||epoch!=mcpEpoch)return busy;
            if(result.ContainsKey("data")){mcpSent=epoch;LogMcp(client,tool,args,result.D("data"));}
            return result;
        }catch{return new O("refused","読み取れません。Fugavia の選択を確認してください。");}
    }
    static StackPanel McpCommand(string title,string command){
        var text=Field(command);text.IsReadOnly=true;text.FontFamily=Mono;text.FontSize=12;
        text.TextWrapping=TextWrapping.Wrap;
        var copy=Btn("コピー",null,"PowerShell 用の登録コマンドをコピー",3);
        copy.Click+=delegate{
            try{Clipboard.SetText(command);copy.Content="コピー済み";}
            catch{text.Focus();text.SelectAll();}
        };
        return FieldGroup(title,Row(null,copy,text));
    }
    void McpPanel(){
        McpSync();
        var path="'"+Assembly.GetEntryAssembly().Location.Replace("'","''")+"'";
        var extras=new McpSkills().Additional;
        var commands=V(P("追加のスキル "+extras.Count+" 件　"+String.Join("、",extras)+"　信頼する手順だけを追加してください。",Gold),McpCommand("Codex","codex mcp add fugavia -- "+path+" --mcp"+McpPipe.Suffix),
            McpCommand("Claude Code","claude mcp add --scope user --transport stdio fugavia -- "+path+" --mcp"+McpPipe.Suffix),
            P("お使いの CLI のコマンドを PowerShell で一度実行してください。Fugavia を開き、待ち受けをオンにします。"));
        var listen=new CheckBox{Content="MCP の待ち受け",IsChecked=mcpHost!=null&&mcpHost.Listening,IsEnabled=!Program.Checking};
        var follow=new CheckBox{Content="画面の選択に追従",IsChecked=mcpLive,VerticalAlignment=VerticalAlignment.Center};
        var clients=P("",Mint);var log=P("");var list=V();var status=T("",12,Muted);
        long shown=-1;
        Action refresh=null;refresh=()=>{
            McpSync();var names=mcpHost==null?new string[0]:mcpHost.Clients();
            clients.Text="この画面　"+(songPath==""?"無題":System.IO.Path.GetFileName(songPath))+"　"+
                (listen.IsChecked==true?"待ち受け中":"待ち受けオフ")+"　·　"+(names.Length==0?"クライアントなし":String.Join("、",names));
            log.Text=mcpLog.Count==0?"まだ読み取りはありません。":String.Join("\n",mcpLog.Select(r=>r.S("text")));
            if(shown==mcpVersion)return;
            shown=mcpVersion;follow.IsChecked=mcpLive;
            status.Text="選択  ·  版 "+shown;
            list.Children.Clear();
            if(mcpGroups.Count==0)list.Children.Add(P("選択はありません。タイムラインで範囲を選択できます。"));
            foreach(var g in mcpGroups.Rows){
                bool pin=mcpPinned.Contains(g);
                var remove=pin?Btn("解除",()=>{mcpPinned.Remove(g);McpSync();},null,3):null;
                var mark=new Border{Width=4,Background=C(g.S("color")),Margin=new Thickness(0,3,10,3)};
                var key=Btn(g.B("locked")?"鍵を外す":"鍵を掛ける",()=>{
                    if(pin)g["locked"]=!g.B("locked");
                    else{
                        if(mcpPinned.Count>=16){Notify("固定できるのは16組までです。");return;}
                        var fixedGroup=g.Copy();fixedGroup["locked"]=true;mcpPinned.Add(fixedGroup);
                    }
                    refresh();
                },"鍵を掛けた選択の外の編集を禁止します。",g.B("locked")?2:3);
                key.IsEnabled=!g.B("stale")||g.B("locked");
                string detail=McpRange(g)+(g.B("stale")?"  再選択が必要です":"");
                if(pin||g.A("tracks").Count>1)detail+="\n"+String.Join("、",doc.A("tracks").Rows
                    .Where(t=>g.A("tracks").Contains(t.S("id"))).Select(t=>t.S("name")));
                list.Children.Add(Row(mark,H(key,remove),P(detail,Txt)));
            }
        };
        listen.Click+=delegate{
            if(!ListenMcp(listen.IsChecked==true)){
                listen.IsChecked=false;MessageBox.Show(mcpWindow??(Window)this,"ほかのウインドウの待ち受けを切ってから再試行してください。","接続");
            }
            if(listen.IsChecked!=true&&mcpRangePlay&&!mcpComparing)Silence();
            RefreshConnection();refresh();
        };
        follow.Click+=delegate{mcpLive=follow.IsChecked==true;refresh();};
        var panel=V(Row(listen,Btn("すべて切断",()=>{listen.IsChecked=false;ListenMcp(false);if(mcpRangePlay&&!mcpComparing)Silence();refresh();},null,3)),clients,
            P("オンの間、同じ Windows ユーザーのクライアントは曲全体を読み、配達確認後に直接編集できます。待ち受けは1画面だけ。次回起動時はオフです。"),
            Rule(),status,Space(),
            Row(follow,Btn("＋ 選択を固定",()=>{PinMcpGroup();refresh();},null,2)),
            Space(),list,P("選択は「ここ」の目印です。鍵を掛けると範囲を固定します。複数の鍵がある場合、どれかの中に収まる変更だけが可能です。"),
            Rule(),T("原案と現在",14,Txt,true),P("保存済みの状態が原案です。無題の曲は最初のエージェント編集の直前を残します。Ctrl＋Z で編集を1回ずつ戻せます。"),
            H(Btn("聴き比べ",()=>OriginalPanel(),null,2),Btn("原案に戻す",()=>RestoreOriginal(),null,3)),
            Rule(),new Expander{Header=T("クライアントを登録",14,Txt,true),Content=commands,IsExpanded=true},
            Rule(),T("作業履歴  ·  最新 30 件",14,Txt,true),log);
        if(Program.Checking){
            refresh();CaptureCard("desktop-qa-mcp",panel,660);
            TestAssert(listen.IsChecked==false&&follow.IsChecked==true,"MCP starts with listening disabled");
            return;
        }
        mcpWindow=Dialog("接続",panel,660,740);
        var timer=new DispatcherTimer{Interval=TimeSpan.FromMilliseconds(400)};
        timer.Tick+=delegate{refresh();};refresh();timer.Start();
        try{mcpWindow.ShowDialog();}finally{timer.Stop();mcpWindow=null;}
    }
}
}
