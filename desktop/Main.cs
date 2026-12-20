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
[assembly:System.Reflection.AssemblyTitle("Fugavia")]
[assembly:System.Reflection.AssemblyProduct("Fugavia Studio")]
[assembly:System.Reflection.AssemblyVersion("1.0.0.0")]
namespace Fugavia {
partial class Studio:Window {
    const string Bg="#131518",Base="#1D1F23",Panel="#25282D",Line="#383B40",Txt="#F0F0F0",Muted="#A6ABB3",Mint="#F5B866",Gold="#FFB555",Soft="#493926",Red="#F18B81",Blue="#92B6DC";
    static readonly string[] Palette={"#7DC8BB","#A6B7F0","#D3A2C9","#E49C82","#93C6E1","#A9CC8F","#CEC99F","#A3A3C8"};
    const string Paper="#E3E4E5", Ink="#16181A";
    Button densityBtn,collapseBtn;
    bool compactBottom;
    ArrangementMap navigator;
    static readonly FontFamily UI=new FontFamily("Segoe UI, Yu Gothic UI, Meiryo"),Mono=new FontFamily("Consolas, Yu Gothic UI"),Icons=new FontFamily("Segoe MDL2 Assets");
    static readonly Dictionary<string,Brush> colors=new Dictionary<string,Brush>();
    static Brush C(string hex){
        Brush b;if(!colors.TryGetValue(hex,out b)){
            b=(Brush)new BrushConverter().ConvertFromString(hex);b.Freeze();colors[hex]=b;
        }return b;
    }
    static double Bound(double x,double a,double b){return Math.Min(Math.Max(x,a),Math.Max(a,b));}
    static string Id(){return Guid.NewGuid().ToString("N").Substring(0,14);}
    static string Num(double x){return x.ToString("0.###",CultureInfo.InvariantCulture);}
    static double Number(string s,double lo,double hi){
        double n;if(!double.TryParse(s,NumberStyles.Float,CultureInfo.InvariantCulture,out n)||double.IsNaN(n)||n<lo||n>hi)throw new Exception(Num(lo)+" 〜 "+Num(hi)+" の値を指定してください。");return n;
    }
    static string Time(double sec){var t=TimeSpan.FromSeconds(Math.Max(0,sec));return ((int)t.TotalMinutes).ToString("00")+":"+t.Seconds.ToString("00")+"."+t.Milliseconds.ToString("000");}
    static string[] Tones={"C","C♯","D","E♭","E","F","F♯","G","A♭","A","B♭","B"};
    static string Pitch(int n){return Tones[(n+120)%12]+(n/12-1);}
    // Text scale for the work surface and dialogs. Icon glyphs keep optical sizes.
    static double TypeSize(double size){return size<=11?11:size<=12?12:size<=14?13:size<=19?16:22;}
    static TextBlock T(string text,double size=13,string color=Txt,bool bold=false,bool mono=false){
        return new TextBlock{Text=text,FontSize=TypeSize(size),Foreground=C(color),FontWeight=bold?FontWeights.SemiBold:FontWeights.Normal,FontFamily=mono?Mono:UI,VerticalAlignment=VerticalAlignment.Center,TextTrimming=TextTrimming.CharacterEllipsis};
    }
    static TextBlock P(string text,string color=Muted,double size=12){
        var t=T(text,size,color);t.TextWrapping=TextWrapping.Wrap;t.LineHeight=t.FontSize*1.58;t.Margin=new Thickness(0,5,0,8);return t;
    }
    new static TextBlock Icon(string glyph,double sz=15,string color=Txt){var t=T(glyph,sz,color);t.FontSize=sz;t.FontFamily=Icons;return t;}
    static StackPanel Stack(bool horizontal,params UIElement[] list){var p=new StackPanel{Orientation=horizontal?Orientation.Horizontal:Orientation.Vertical};foreach(var x in list)if(x!=null)p.Children.Add(x);return p;}
    static StackPanel H(params UIElement[] list){return Stack(true,list);}
    static StackPanel V(params UIElement[] list){return Stack(false,list);}
    static Border Gap(double width=8){return new Border{Width=width,Height=1};}
    static Border Space(double height=8){return new Border{Height=height};}
    static Border Sep(){return new Border{Width=1,Height=19,Background=C(Line),VerticalAlignment=VerticalAlignment.Center,Margin=new Thickness(9,0,9,0)};}
    static Border Rule(){return new Border{Height=1,Background=C(Line),Margin=new Thickness(0,9,0,9)};}
    static Border Box(UIElement child,string color=Base,double padding=0,double corner=0,string edge=null){
        return new Border{Background=C(color),BorderBrush=edge==null?null:C(edge),BorderThickness=new Thickness(edge==null?0:1),Child=child,Padding=new Thickness(padding),CornerRadius=new CornerRadius(Math.Min(3,corner))};
    }
    static DockPanel Row(UIElement left,UIElement right,UIElement fill=null){
        var d=new DockPanel();if(right!=null){DockPanel.SetDock(right,Dock.Right);d.Children.Add(right);}
        if(left!=null){DockPanel.SetDock(left,Dock.Left);d.Children.Add(left);}
        d.Children.Add(fill??new Border());return d;
    }
    static Grid G(double[] rows,double[] cols=null){
        var g=new Grid();
        foreach(var r in rows)g.RowDefinitions.Add(new RowDefinition{Height=Len(r)});
        if(cols!=null)foreach(var w in cols)g.ColumnDefinitions.Add(new ColumnDefinition{Width=Len(w)});
        return g;
    }
    static GridLength Len(double n){return n<0?new GridLength(-n,GridUnitType.Star):n==0?GridLength.Auto:new GridLength(n);}
    static void Put(Grid g,UIElement el,int r,int col=0,int span=1){Grid.SetRow(el,r);Grid.SetColumn(el,col);Grid.SetColumnSpan(el,span);g.Children.Add(el);}
    static ScrollViewer Scroll(UIElement child,bool horizontal=false){
        return new ScrollViewer{Content=child,VerticalScrollBarVisibility=ScrollBarVisibility.Auto,HorizontalScrollBarVisibility=horizontal?ScrollBarVisibility.Auto:ScrollBarVisibility.Disabled,PanningMode=PanningMode.Both};
    }
    static Button Btn(string text,Action act=null,string tip=null,int style=0){
        var b=new Button{Content=text,Margin=new Thickness(2,0,2,0),VerticalAlignment=VerticalAlignment.Center,ToolTip=tip};
        if(act!=null)b.Click+=(s,e)=>act();StyleBtn(b,style);return b;
    }
    static void StyleBtn(Button b,int style){
        b.Background=C(style==1?Paper:style==2?Soft:style==3?"#2C2F34":"Transparent");
        b.Foreground=C(style==1?Ink:style==2?Mint:style==4?Red:Txt);
        b.BorderBrush=C(style==3?"#43464B":"Transparent");
    }
    static Button IB(string glyph,string tip,Action act,string title="",int style=0){
        var b=Btn("",act,tip,style);
        string fg=style==1?Ink:style==2?Mint:style==4?Red:Txt;
        b.Content=title==""?(object)Icon(glyph,15,fg):H(Icon(glyph,14,fg),Gap(7),T(title,12.5,fg,true));
        System.Windows.Automation.AutomationProperties.SetName(b,tip);return b;
    }
    static ComboBox Combo(IEnumerable<string> names,int i,double width=0){
        var c=new ComboBox{Margin=new Thickness(2,0,2,0)};
        if(width>0)c.Width=width;foreach(var name in names)c.Items.Add(name);c.SelectedIndex=i;return c;
    }
    static TextBox Field(string value="",double width=0){
        var b=new TextBox{Text=value,Margin=new Thickness(1,3,1,3),MinHeight=31};if(width>0)b.Width=width;return b;
    }
    static string BarText(double a,double b,double unit){
        int i=(int)Math.Floor(a/unit)+1,j=(int)Math.Ceiling(b/unit-1e-8);return (j>i?i+" – "+j:i.ToString())+" 小節";
    }
    static void Dark(Window w){
        w.FontFamily=UI;w.FontSize=13;w.Background=C(Bg);w.Foreground=C(Txt);
        w.UseLayoutRounding=true;w.SnapsToDevicePixels=true;
        TextOptions.SetTextFormattingMode(w,TextFormattingMode.Display);
        w.SourceInitialized+=delegate{try{int yes=1;DwmSetWindowAttribute(new WindowInteropHelper(w).Handle,20,ref yes,4);}catch{}};
    }
    [DllImport("dwmapi.dll")]static extern int DwmSetWindowAttribute(IntPtr h,int a,ref int v,int bytes);
    readonly Bridge engine=new Bridge();
    O config=new O(),doc,analysis=new O();
    Tempo tempo;
    string tid="",clipid="",mode="notes",tool="select",cc="vel";
    double a,b,cur,left,scale=22,grid=.25,anchor,panY,keyTop=76;
    bool loop,click,playing,recording,scopeAll,pencil,masterRack,loading,changed,closing,saving,showAside=true,editing;
    int serial,revTick,analysisToken,refIndex=-1,laneMode;
    readonly List<O> undo=new List<O>(),redo=new List<O>();
    readonly HashSet<L> chosen=new HashSet<L>();
    readonly DispatcherTimer saveTimer=new DispatcherTimer{Interval=TimeSpan.FromMinutes(2)};
    readonly DispatcherTimer analyzeTimer=new DispatcherTimer{Interval=TimeSpan.FromMilliseconds(180)};
    readonly DispatcherTimer restartTimer=new DispatcherTimer{Interval=TimeSpan.FromMilliseconds(150)};
    readonly DispatcherTimer playTimer=new DispatcherTimer{Interval=TimeSpan.FromMilliseconds(28)};
    readonly Stopwatch clockwatch=new Stopwatch();
    double meterBeat;
    O meters=new O();
    double peak;
    Grid mainGrid,body,work,lower;
    DockPanel barTop,toolbar;
    Border lowerBody,aside,lowerBar;
    Button projectBtn,playBtn,loopBtn,clickBtn,recBtn,undoBtn,redoBtn,panelBtn,bpmBtn,scopeBtn,fitBtn,viewBtn;
    TextBlock status,summary,saved,clock,beatLabel,rangeLabel,trackCount,masterText;
    ComboBox sourceBox,snapBox;
    Slider master,zoom;
    Border level;
    StackPanel analysisArea,editorControls;
    Surface timeline,notes;
    ScrollBar trackScroll,hScroll;
    Dictionary<string,Button> tabs=new Dictionary<string,Button>(),tools=new Dictionary<string,Button>();
    O Current {get{return doc;}}
    O Track{get{return doc==null?null:doc.A("tracks").Rows.FirstOrDefault(x=>x.S("id")==tid);}}
    new O Clip{get{return Track==null?null:Track.A("clips").Rows.FirstOrDefault(x=>x.S("id")==clipid);}}
    bool Selected {get{return b>a+.0001;}}
    double Step{get{return grid==4?tempo.Bar:grid;}}
    double Snap(double x){return Math.Max(0,Step>0?Math.Round(x/Step,MidpointRounding.AwayFromZero)*Step:x);}
    public Studio(){
        Dark(this);Title="Fugavia";MinWidth=990;MinHeight=630;
        Width=Program.Checking?1500:Math.Min(1560,SystemParameters.WorkArea.Width*.94);
        Height=Program.Checking?940:Math.Min(975,SystemParameters.WorkArea.Height*.94);
        WindowStartupLocation=WindowStartupLocation.CenterScreen;
        if(Program.Checking){ShowInTaskbar=false;WindowStyle=WindowStyle.None;Left=-20000;Top=-20000;WindowStartupLocation=WindowStartupLocation.Manual;}
        MakeLayout();
        engine.Push=EngineEvent;
        saveTimer.Tick+=async delegate{if(fileMode)await RecoverFile(false);else saveTimer.Stop();};
        analyzeTimer.Tick+=async delegate{analyzeTimer.Stop();await Analyze();};
        restartTimer.Tick+=delegate{restartTimer.Stop();if(playing)StartAudio();};
        playTimer.Tick+=delegate{Animate();};
        SizeChanged+=delegate{LayoutSize();};
        PreviewKeyDown+=Keys;
        AllowDrop=true;DragOver+=(s,e)=>{e.Effects=e.Data.GetDataPresent(DataFormats.FileDrop)?DragDropEffects.Copy:DragDropEffects.None;e.Handled=true;};
        Drop+=async(s,e)=>{if(e.Data.GetDataPresent(DataFormats.FileDrop))await Import((string[])e.Data.GetData(DataFormats.FileDrop));};
        Closing+=ClosingStudio;Closed+=delegate{StopMcp();engine.Dispose();};
        Loaded+=async delegate{
            try{
                StartInventory();
                config=await engine.Ask("init");
                if(Program.Checking){
                    await engine.Ask("check-workspace");
                    if(Program.Test=="--self-test"){await SelfTest();return;}
                    var demo=await engine.Ask("new",new O("title","Fugavia QA","bpm",120));
                    demo.A("tracks").Add(new O("name","Piano","id",Id(),"voice","pno","color",Mint,"vol",-3,"pan",0,"mode","midi",
                        "mute",false,"solo",false,"notes",new L(new L(0,1,60,80,0),new L(1,1,64,76,0)),"clips",new L(),"eq",new L(0,0,0),"zones",new L(),"channel",0));
                    LoadProject(demo);await RenderCheck();return;
                }
                await StartFiles();
                StartMcp();
                StartReviewPort();
                mainGrid.IsEnabled=true;LayoutSize();
            }catch(Exception e){Error(e);if(!Program.Checking){MessageBox.Show(this,e.Message,"Fugavia",MessageBoxButton.OK,MessageBoxImage.Error);closing=true;Close();}}
        };
    }
    void MakeLayout(){
        mainGrid=G(new double[]{44,62,-1,23});mainGrid.Background=C(Bg);mainGrid.IsEnabled=false;
        SetupRequestBar();
        var mark=new System.Windows.Shapes.Path{Data=Geometry.Parse("M0 4 L23 0 L23 5 L6 8 L6 12 L19 10 L19 15 L6 17 L6 24 L0 25 Z"),Fill=C(Gold),Width=23,Height=25,VerticalAlignment=VerticalAlignment.Center};
        projectBtn=Btn("プロジェクト",Projects,"ファイル操作　Ctrl+O で開く",3);projectBtn.MaxWidth=224;
        undoBtn=IB("\uE7A7","元に戻す　Ctrl+Z",()=>History(-1));redoBtn=IB("\uE7A6","やり直す　Ctrl+Y",()=>History(1));
        saved=T("",11,Muted);saved.Margin=new Thickness(6,0,0,0);
        var logo=T("Fugavia",16,Txt,true);
        var menu=H(mark,Gap(9),logo,Sep(),projectBtn,IB("\uE710","新規プロジェクト",NewProject,"新規"),Sep(),undoBtn,redoBtn,saved);
        var actions=H(IB("\uE74E","曲を保存　Ctrl+S",async()=>{await Save(true);},"保存"),
            Btn("音源",SoundBrowser,"音源を探す・作る・比較する",2),
            Btn("再構築",RebuildMenu,"音声から分離して、弾き直せるプロジェクトを作る",3),
            Btn("MIDI",MidiPanel,"鍵盤・パッドの演奏と録音、外部シンセへ送信",3),
            IB("\uE90F","機材管理",ManageGear,"機材",0),IB("\uE8B7","素材と曲ファイル",Files,"ファイル"),
            IB("\uE722","操作を記録　Ctrl+Shift+F12",()=>CaptureGuide(this)),
            IB("\uE897","使い方　F1",Help),Gap(5),IB("\uE898","書き出し",Export,"書き出し",3));
        barTop=Row(menu,actions);barTop.Margin=new Thickness(15,0,12,0);
        Put(mainGrid,Box(barTop,Base),0);
        playBtn=IB("\uE768","再生／一時停止　Space",Toggle,"",1);playBtn.Width=42;playBtn.Height=34;playBtn.Background=C(Gold);
        recBtn=IB("\uE7C8","音声録音　入力機器・モノラル／ステレオを選択",Record,"",4);
        loopBtn=IB("\uE8EE","範囲ループ　L",ToggleLoop);
        clickBtn=IB("\uE9D9","メトロノーム",()=>{click=!click;StyleBtn(clickBtn,click?2:0);Restart();});
        clock=T("00:00.000",22,Paper,true,true);beatLabel=T("001 · 1 · 00",11,Gold,false,true);
        var time=V(clock,beatLabel);time.Width=119;time.VerticalAlignment=VerticalAlignment.Center;
        bpmBtn=Btn("120  BPM",TempoSettings,"テンポと拍子");bpmBtn.MinWidth=106;
        var transport=H(IB("\uE892","先頭へ　Home",()=>{Stop(true);left=0;RefreshView();}),IB("\uE71A","停止　Enter",()=>Stop(false)),playBtn,recBtn,loopBtn,Sep(),time,Sep(),bpmBtn,clickBtn);
        sourceBox=Combo(new string[]{"編集ミックス"},0,118);
        sourceBox.SelectionChanged+=delegate{if(!loading&&sourceBox.SelectedIndex>=0){refIndex=sourceBox.SelectedIndex-1;Restart();Notify(refIndex<0?"編集ミックス":"比較用の音声を再生します");}};
        masterText=T("0 dB",11,Muted,false,true);masterText.Width=58;
        master=Fader(-48,6,0,.5,94);
        master.ValueChanged+=delegate{masterText.Text=Num(master.Value)+" dB";};
        ApplySlider(master,()=>{if(doc!=null&&doc.N("master")!=master.Value)Change(()=>doc["master"]=master.Value);});
        level=Box(null,Paper,0,2);level.Width=0;level.HorizontalAlignment=HorizontalAlignment.Left;
        var meter=Box(level,"#44474E",0,2);meter.Width=86;meter.Height=4;meter.HorizontalAlignment=HorizontalAlignment.Center;
        var vol=V(master,meter);vol.VerticalAlignment=VerticalAlignment.Center;
        panelBtn=IB("\uE945","接続パネルの開閉　Ctrl＋L",()=>{showAside=!showAside;LayoutSize();},"接続",2);
        mcpButton=Btn("接続",McpPanel,"MCP 接続、共有する選択と読み取り履歴",3);
        var output=H(sourceBox,Sep(),Icon("\uE767"),Gap(5),vol,Gap(6),masterText,Gap(4),mcpButton,panelBtn);
        navigator=new ArrangementMap(this);navigator.Margin=new Thickness(14,11,17,11);
        var tr=Row(transport,output,navigator);tr.Margin=new Thickness(12,0,10,0);
        var trBox=Box(tr,"#191B1E",0,0,Line);trBox.BorderThickness=new Thickness(0,1,0,1);
        Put(mainGrid,trBox,1);
        body=G(new double[]{-1},new double[]{-1,321});Put(mainGrid,body,2);
        work=G(new double[]{38,-1,12,4,-.54});work.RowDefinitions[1].MinHeight=160;work.RowDefinitions[4].MinHeight=222;work.Background=C(Bg);
        Put(body,work,0);
        trackCount=T("0",11,Muted,true,true);
        densityBtn=IB("\uE8FD","レーンの高さを変更　28 / 44 / 68",CycleDensity);densityBtn.Padding=new Thickness(4);var rail=Row(H(Gap(12),T("トラック",12,Txt,true),Gap(6),trackCount),H(densityBtn,IB("\uE8B5","音声・MIDIを読み込む",ChooseImport),IB("\uE710","トラック追加",AddTrack),Gap(4)));
        rail.Width=Rail;
        var switches=H(rail,Sep());
        foreach(var v in new[]{"select","move","split"}){
            string k=v;
            var z=IB(k=="select"?"\uE7C9":k=="move"?"\uE7C2":"\uE8C6",k=="select"?"範囲選択　1":k=="move"?"移動・トリム　2":"分割　3",()=>SetTool(k),k=="select"?"選択":k=="move"?"移動":"分割");z.Padding=new Thickness(6,3,6,3);
            switches.Children.Add(z);tools.Add(k,z);
        }
        SetTool("select");
        snapBox=Combo(new[]{"小節","1/4","1/8","1/16","1/32","1/8 T","自由"},3,76);
        snapBox.SelectionChanged+=delegate{if(!loading&&snapBox.SelectedIndex>=0){grid=grids[snapBox.SelectedIndex];Invalidate();}};
        switches.Children.Add(Gap(6));switches.Children.Add(snapBox);
        viewBtn=Btn("波形 ＋ 音符",()=>SetLaneView((laneMode+1)%3),"上段トラックの波形と音符を切り替えます。下段のピアノロールは編集用です。",3);
        switches.Children.Add(Gap(6));switches.Children.Add(viewBtn);
        fitBtn=IB("\uE9A6","全体を表示　F",Fit);
        zoom=Fader(0,100,50,.1,96);zoom.ValueChanged+=delegate{if(!loading&&tempo!=null)Zoom(Math.Pow(2,zoom.Value/12.5-1),double.NaN);};
        toolbar=Row(switches,H(fitBtn,IB("\uE738","縮小",()=>Zoom(scale/1.28,double.NaN)),zoom,IB("\uE710","拡大",()=>Zoom(scale*1.28,double.NaN)),Gap(7)));
        Put(work,Box(toolbar,Base),0);
        var arrange=G(new double[]{-1},new double[]{-1,11});
        timeline=new Surface(this,false);Put(arrange,timeline,0);
        trackScroll=new ScrollBar{SmallChange=Lane,LargeChange=Lane*4,Orientation=Orientation.Vertical};
        trackScroll.ValueChanged+=delegate{panY=trackScroll.Value;timeline.InvalidateVisual();};
        Put(arrange,trackScroll,0,1);Put(work,arrange,1);
        hScroll=new ScrollBar{Orientation=Orientation.Horizontal,Height=12,Margin=new Thickness(Rail,0,8,0),SmallChange=2,LargeChange=12};
        hScroll.ValueChanged+=delegate{if(!loading){left=hScroll.Value;Invalidate();}};
        Put(work,hScroll,2);
        var splitter=new GridSplitter{Background=C(Line),Height=5,HorizontalAlignment=HorizontalAlignment.Stretch,VerticalAlignment=VerticalAlignment.Center,ResizeDirection=GridResizeDirection.Rows,ResizeBehavior=GridResizeBehavior.PreviousAndNext};
        Put(work,splitter,3);
        lower=G(new double[]{36,-1});Put(work,lower,4);
        collapseBtn=IB("\uE70D","エディターの開閉　F4",ToggleBottom);collapseBtn.Padding=new Thickness(4);
        var tabbar=H(Gap(6),collapseBtn,Gap(4));
        foreach(string v in new[]{"notes","mix","rack","clip"}){
            string k=v;var button=Btn(k=="notes"?"ピアノロール":k=="mix"?"ミキサー":k=="rack"?"音源・FX":"クリップ",()=>{if(compactBottom)ToggleBottom();Tab(k);});
            button.FontSize=12;tabs.Add(k,button);tabbar.Children.Add(button);
        }
        editorControls=H();
        lowerBar=Box(Row(tabbar,editorControls),Base);Put(lower,lowerBar,0);
        lowerBody=Box(null,Bg);Put(lower,lowerBody,1);
        notes=new Surface(this,true);
        aside=Box(MakeAssistant(),Base,0,0,Line);aside.BorderThickness=new Thickness(1,0,0,0);Put(body,aside,0,1);
        status=T("音声エンジンを準備しています…",11,Muted);summary=T("",11,Muted);
        rangeLabel=T("",11,Muted);
        var info=Row(null,H(summary),status);
        info.Margin=new Thickness(13,0,14,0);Put(mainGrid,Box(info,Base),3);
        timeline.SizeChanged+=delegate{AdjustScroll();};notes.SizeChanged+=delegate{Invalidate();};
    }
    static readonly double[] grids={4,1,.5,.25,.125,1.0/3,0};
    void LayoutSize(){
        if(body==null)return;
        body.ColumnDefinitions[1].Width=Len(showAside?(ActualWidth>=1350?358:ActualWidth>=1110?315:283):0);
        aside.Visibility=showAside?Visibility.Visible:Visibility.Collapsed;
        saved.Visibility=ActualWidth>=1230?Visibility.Visible:Visibility.Collapsed;
        projectBtn.MaxWidth=ActualWidth>=1110?224:123;
        panelBtn.Content=ActualWidth>=1120?(object)H(Icon("\uE945",14,showAside?Mint:Txt),Gap(6),T("パネル",12,showAside?Mint:Txt,true)):Icon("\uE945",15,Mint);
        double free=ActualWidth-(showAside?body.ColumnDefinitions[1].Width.Value:0);
        zoom.Visibility=free>873?Visibility.Visible:Visibility.Collapsed;
        viewBtn.Visibility=free>764?Visibility.Visible:Visibility.Collapsed;
        navigator.Visibility=ActualWidth>=1060?Visibility.Visible:Visibility.Collapsed;
        StyleBtn(panelBtn,showAside?2:0);
        if(doc!=null){AdjustScroll();Invalidate();}
    }
    static Slider Fader(double min,double max,double v,double step,double width=0){
        var s=new Slider{Minimum=min,Maximum=max,Value=Bound(v,min,max),TickFrequency=step,SmallChange=step,LargeChange=Math.Max(step,(max-min)*.1),IsSnapToTickEnabled=step>0};
        if(width>0)s.Width=width;return s;
    }
    static void ApplySlider(Slider s,Action action){
        s.AddHandler(Mouse.PreviewMouseUpEvent,new MouseButtonEventHandler((o,e)=>{if(e.ChangedButton==MouseButton.Left)action();}),true);
        s.KeyUp+=(o,e)=>action();
    }
    void Notify(string text){if(status!=null){status.Text=text;status.ToolTip=text;}}
    public void Error(Exception e){
        Notify(e.Message);
        if(Program.FileMcp){closing=true;Application.Current.Shutdown(1);return;}
        if(Program.Checking){File.WriteAllText(Bridge.FileAt(@"support\desktop-test.log"),"FAIL\n"+e);closing=true;Application.Current.Shutdown(1);}
        else if(IsVisible&&!closing)MessageBox.Show(this,e.Message,"Fugavia",MessageBoxButton.OK,MessageBoxImage.Warning);
    }
}
}
