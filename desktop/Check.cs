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

    void TestAssert(bool ok,string label){if(!ok)throw new Exception("Test failed: "+label);File.AppendAllText(Bridge.FileAt("support\\desktop-test.log"),"OK "+label+"\n");}
    void Capture(string file,FrameworkElement surface=null){
        surface=surface??mainGrid;surface.UpdateLayout();
        int w=(int)Math.Ceiling(surface.ActualWidth),h=(int)Math.Ceiling(surface.ActualHeight);
        var snap=new RenderTargetBitmap(w,h,96,96,PixelFormats.Pbgra32);
        snap.Render(surface);
        if(surface==mainGrid){
            var pixels=new byte[w*h*4];snap.CopyPixels(pixels,w*4,0);
            int missing=0;
            for(int i=3;i<pixels.Length;i+=4)if(pixels[i]<253)missing++; // WPF may round composited alpha to 254.
            TestAssert(missing==0,file+" "+w+"x"+h+" px (96 dpi, 1 px/DIP) alpha<253="+missing);
        }
        var png=new PngBitmapEncoder();png.Frames.Add(BitmapFrame.Create(snap));
        using(var stream=File.Create(Bridge.FileAt("support\\"+file+".png")))png.Save(stream);
    }
    void MeasureLayout(string view){
        mainGrid.UpdateLayout();
        if(view.Contains("tracks")){
            int count=(int)Math.Floor((timeline.ActualHeight-Ruler+panY)/Lane)-(int)Math.Ceiling(panY/Lane);
            TestAssert(count>=14,view+" complete lane capacity "+count+" at "+Lane+" DIP");
        }
        if(view.Contains("piano")){
            int keys=(int)Math.Floor((notes.ActualHeight-CCHeight)/KeyHeight);
            TestAssert(keys>=24,view+" complete keys "+keys+" at "+KeyHeight+" DIP");
        }
        if(view.Contains("mix")){
            double x=lastHorizontal.HorizontalOffset,width=lastHorizontal.ViewportWidth;
            var stripsPanel=(StackPanel)lastHorizontal.Content;
            double unit=stripsPanel.Children.Count>0?((FrameworkElement)stripsPanel.Children[0]).ActualWidth:62;
            int full=(int)Math.Floor((width+x)/unit)-(int)Math.Ceiling(x/unit);
            TestAssert(full>=16,view+" capacity excluding master "+full+" ("+width+" / "+unit+" DIP)");
        }
    }
    void CheckRebuild(){
        var ampTest=new O("fx",new L(new O("device","hall")));
        TestAssert(InsertGuitarAmp(ampTest,"live_gtr")&&ampTest.A("fx").D(0).S("device")=="power_amp"&&
            !InsertGuitarAmp(ampTest,"live_gtr")&&ampTest.A("fx").Count==2,"DI adds one removable amp before FX");
        var part=new O("voice","pno","mode","midi","channel",0,"notes",new L());
        part["vol"]=-8;
        SetVoice(part,"vln",true);
        var voices=VoiceMenu(part.S("voice"));
        TestAssert(VoiceKey(voices)=="vln"&&voices.Items.Count==config.D("voices").Count,"one registered instrument per strip");
        TestAssert(part.S("mode")=="midi"&&part.N("vol")==-8,"switching instruments preserves fader");
        var metrics=new O("levelDb",-1.5,"envelopeCorrelation",.76,"timbreMeanDb",4);
        TestAssert(PartSummary(metrics).Contains("音色差")&&PartSummary(new O("missing",true)).Contains("見つかりません"),"part comparison and missing media");
    }
    async Task CheckLaneDisplay(){
        var first=doc.A("tracks").D(0);
        string original=Json.Print(doc);
        int revision=revTick;
        bool dirty=changed;
        for(int n=0;n<180;n++){
            LaneData row;
            if(laneData.TryGetValue(first.S("id"),out row)&&row.tiles.ContainsKey(0)&&!lanePending&&wantedTile==null)break;
            await Task.Delay(50);
        }
        LaneData result;
        TestAssert(laneData.TryGetValue(first.S("id"),out result)&&result.tiles.ContainsKey(0)&&
            result.tiles[0].Any(q=>q!=0),"lane actual MIDI signal");
        var pictures=new List<byte[]>();
        for(int mode=0;mode<3;mode++){
            TestAssert(laneMode==mode&&viewBtn.Content.ToString()==LaneLabels[mode],"lane button "+LaneKeys[mode]);
            string file="desktop-lane-"+LaneKeys[mode];
            Capture(file,timeline);
            pictures.Add(File.ReadAllBytes(Bridge.FileAt("support\\"+file+".png")));
            viewBtn.RaiseEvent(new RoutedEventArgs(Button.ClickEvent));
            await Task.Delay(80);
        }
        TestAssert(!pictures[0].SequenceEqual(pictures[1])&&!pictures[0].SequenceEqual(pictures[2])&&
            !pictures[1].SequenceEqual(pictures[2]),"three different lane drawings");
        TestAssert(laneMode==0&&changed==dirty&&revision==revTick&&original==Json.Print(doc),"lane display leaves score unchanged");
    }
    async Task RenderCheck(){
        File.WriteAllText(Bridge.FileAt("support\\desktop-test.log"),"Desktop read-only check\n");
        mainGrid.IsEnabled=true;panY=0;AdjustScroll();Align();LayoutSize();await Analyze();
        for(int i=0;i<100&&waiting.Count>0;i++)await Task.Delay(120);
        await Task.Delay(350);
        TestAssert(!String.IsNullOrEmpty(doc.S("id"))&&doc.N("rev")>=0,"project load "+doc.S("title")+" "+doc.A("tracks").Count);
        TestAssert(config.I("native")==3,"native DSP");
        TestAssert((await engine.Ask("file-check")).B("ok"),"portable file save, recover, reopen");
        TestAssert(Program.SongArgument(new[]{"First song.fuga"})==Path.GetFullPath("First song.fuga")&&
                   Program.SongArgument(new[]{"bad.wav"})==""&&Program.SongArgument(new[]{"a.fuga","b.fuga"})==""&&
                   SongAssociation.Command("App Path")=="\"App Path\" \"%1\"","file arguments and shell quoting");
        CheckRebuild();
        await CheckLaneDisplay();
        Capture("desktop-check");MeasureLayout("large tracks piano");
        if(doc.A("tracks").Count>0){
            partBox.SelectedIndex=2;spanBox.SelectedIndex=1;
            Capture("desktop-scope");
            TestAssert(focusName.Text.Contains("全トラック")&&focusBars.Text.Contains("全長"),"all tracks, full length");
            ResetRequestScope();RefreshScope();PatternList(Selected);
        }
        Tab("rack");await Task.Delay(180);Capture("desktop-fx");
        Tab("mix");await Task.Delay(200);Capture("desktop-mix");MeasureLayout("large mix");
        Tab("notes");Width=1150;Height=735;await Task.Delay(260);Align();Invalidate();await Task.Delay(100);
        Capture("desktop-small");MeasureLayout("small piano");
        ToggleBottom();await Task.Delay(140);Capture("desktop-small-tracks");MeasureLayout("small tracks");
        ToggleBottom();showAside=false;LayoutSize();Tab("mix");await Task.Delay(200);
        Capture("desktop-small-mix");MeasureLayout("small mix");
        TestAssert(true,"views and render");closing=true;Close();
    }
    void CaptureCard(string file,StackPanel fields,double width){
        var frame=Box(fields,Base,16);frame.Width=width;
        frame.Measure(new Size(width,Double.PositiveInfinity));
        frame.Arrange(new Rect(0,0,width,frame.DesiredSize.Height));frame.UpdateLayout();
        Capture(file,frame);
    }
    async Task CheckEditScopes(){
        // Synthetic two-part fixture. Never contacts an agent.
        SetRange(0,0);
        TestAssert(!Selected,"no implicit bars without selection");
        string beforeMcp=Json.Print(Snapshot());
        var empty=await ReadMcp("Fixture","get_selection",new O());
        TestAssert(empty.ContainsKey("data")&&empty.D("data").A("groups").Count==0,"MCP starts with no implicit bars");
        TestAssert(beforeMcp==Json.Print(Snapshot()),"reading MCP leaves the original unchanged");
        SetRange(4,8);
        var selected=await ReadMcp("Fixture","get_selection",new O());
        var group=selected.D("data").A("groups").D(0);
        var selector=new O("selection_id",group.S("selection_id"));
        var selectedNotes=await ReadMcp("Fixture","get_notes",selector);
        TestAssert(selectedNotes.D("data").I("total")>0&&selectedNotes.D("data").A("notes").Rows.All(n=>
            n.S("track")==tid&&n.N("beat")>=4&&n.N("beat")+n.N("duration")<=8),"MCP live selection to engine");
        SetRange(0,4);SetRange(4,8);
        TestAssert((await ReadMcp("Fixture","get_notes",selector)).ContainsKey("refused"),"MCP stale after switching back");
        McpSync();
        var entire=await ReadMcp("Fixture","get_project",new O());
        TestAssert(entire.D("data").A("tracks").Rows.Sum(t=>t.I("notes"))==128,"MCP whole song metadata despite active selection");
        McpSync();
        McpPanel();
        var fixedGroup=CurrentGroups().D(0).Copy();
        fixedGroup["locked"]=true;
        mcpPinned.Add(fixedGroup);SetRange(8,12);
        var combined=(await ReadMcp("Fixture","get_selection",new O())).D("data").A("groups");
        TestAssert(combined.Count==2&&combined.D(0).N("start")==4&&combined.D(0).B("locked")
            &&combined.D(1).N("start")==8,"MCP pinned and live groups are independent");
        mcpPinned.Clear();SetRange(4,8);
        mcpBox=McpGroup("test",Palette[0],"pitch",new[]{tid},4.25,7.75,false);
        mcpBox["pitch"]=new L(1,2);partBox.SelectedIndex=2;
        var rectangle=(await ReadMcp("Fixture","get_selection",new O())).D("data").A("groups").D(0);
        TestAssert(rectangle.A("tracks").Count==2&&rectangle.I("notes")==0&&rectangle.N("start")==4.25
            &&rectangle.N("end")==7.75&&rectangle.A("pitch").I(1)==2,"MCP empty rectangle stays empty across tracks");
        mcpBox=null;
        partBox.SelectedIndex=2;spanBox.SelectedIndex=1;
        TestAssert(TargetKind=="all"&&SpanKind=="whole"&&focusNotes.Text.Contains("128 音"),"scope controls show all tracks and all notes");
        partBox.SelectedIndex=0;spanBox.SelectedIndex=3;chosen.Clear();
        chosen.Add(Track.A("notes").Lines.First());chosen.Add(Track.A("notes").Lines.Last());SyncNoteSelection();
        TestAssert((await ReadMcp("Fixture","get_selection",new O())).D("data").A("groups").D(0).I("notes")==2,
                   "MCP sparse selection maps exact UI note identities");
        ResetRequestScope();chosen.Clear();SetRange(4,8);
    }
    sealed partial class MidiWindow {
        public async Task CheckPanel(){
            await Scan();
            ui.TestAssert(!state.Text.Contains("検索できません")&&!record.IsEnabled&&!play.IsEnabled&&port==null&&output==null,
                "MIDI device scan without opening ports; inputs "+inputs.Count+", outputs "+outputs.Count);
            pads.SelectedIndex=1;
            ui.TestAssert(Voice=="clubkit"&&first.IsEnabled,"pad voice and base note");
            source.SelectedIndex=1;
            ui.TestAssert(Virtual&&record.IsEnabled&&tiles.Count==16,"onscreen instrument needs no physical device");
            listen.SelectedIndex=1;
            Record();Press(0);Press(2);Release(2);Stop();
            ui.TestAssert(take.Count==2&&take.Notes[9].Lines.First().I(2)==36&&down.Count==0&&keep.IsEnabled,"virtual pad recording and stop");
            take=null;Update();listen.SelectedIndex=0;
            state.Text="画面のボタンか、表示の英数字キーで演奏。Shiftで強く弾けます。";
            display.Text="録音待ち";
            var screen=(FrameworkElement)dialog.Content;
            screen.Measure(new Size(590,Double.PositiveInfinity));
            screen.Arrange(new Rect(0,0,590,screen.DesiredSize.Height));screen.UpdateLayout();
            ui.Capture("desktop-qa-midi",screen);
            pads.SelectedIndex=0;
            listen.SelectedIndex=1;Record();Octave(1);Press(0);Press(4);ReleaseKeys();Stop();
            ui.TestAssert(take.Notes[0].Lines.Select(n=>n.I(2)).SequenceEqual(new[]{72,76}),"virtual piano octave and chord");
            Update();listen.SelectedIndex=0;
            screen.Measure(new Size(590,Double.PositiveInfinity));
            screen.Arrange(new Rect(0,0,590,screen.DesiredSize.Height));screen.UpdateLayout();
            ui.Capture("desktop-qa-keys",screen);
            take=null;
            poll.Stop();dialog.Close();
        }
    }
    async Task CheckMidi(){
        TestAssert(config.A("monitorVoices").Count>=50,"instrument catalogue");
        var microphones=(await engine.Ask("record-inputs")).A("devices");
        TestAssert(microphones.Count>0&&microphones.D(0).I("index")==-1,"enumerate audio endpoints without recording");
        int pitch;
        TestAssert(MidiTake.Decode(new byte[]{153,61,120},9,60,out pitch)&&pitch==38&&
                   !MidiTake.Decode(new byte[]{144,61,120},9,60,out pitch)&&
                   !MidiTake.Decode(new byte[]{153,59,120},9,60,out pitch)&&
                   !MidiTake.Decode(new byte[]{240,0,0},-1,-1,out pitch),"16 pads, channel selection and SysEx exclusion");
        var map=new Tempo(new O("meter",new L(4,4),"tempo",new L(new L(0,120),new L(4,60))));
        var data=new MidiTake(map,3);
        data.Feed(0,144,62,118);data.Feed(.1,145,62,75);data.Feed(.4,176,64,127);
        data.Feed(.5,144,62,93);data.Feed(1,144,62,0);data.Feed(1.25,128,62,0);
        data.Feed(1.3,177,11,100);data.Finish(2);
        var parts=RecordedParts(data,"ep");
        var notes=parts.D(0).A("notes").Lines.ToArray();
        TestAssert(parts.Count==2&&notes[0].I(3)==118&&notes[0].N(0)==3&&notes[0].N(1)==1.5&&notes[1].N(1)==.75,
            "overlap, velocity zero, channel split and tempo map");
        TestAssert(parts.D(0).D("cc").A("64").Lines.Last().I(1)==0&&parts.D(1).A("notes").Lines.First().N(1)>2,
            "held note and pedal flushed on stop");
        var seq=MidiSignal.Score(parts.D(0),map,4,7);
        TestAssert(seq.Count==5&&seq[0].Data[0]==183&&seq[1].Data[0]==151&&seq[1].When==0&&seq.Last().When==.75,
            "seek in sustained chord, MIDI CC, output channel and scheduling");
        var sent=new List<byte[]>();
        var sender=new MidiSender(sent.Add,7);
        foreach(MidiSignal signal in seq.Take(3))sender.Play(signal.Data);
        sender.Stop();sender.Stop();
        TestAssert(sent.Count==6&&sent[3][1]==64&&sent[3][2]==0&&sent[5][0]==135,"send stop releases only our own notes and pedal");
        AddTake(parts);await engine.Ask("validate",new O("doc",doc));
        TestAssert(doc.A("tracks").Count==2&&Track.A("notes").Count==2,"editable MIDI recording");
        CheckRebuild();
        await new MidiWindow(this).CheckPanel();
        var bytes=Snap(mainGrid);
        string html=ManualHead+GuideSection(1,"<b>","A & B",bytes)+GuideSection(2,"Test","ok",bytes);
        TestAssert(bytes.Length>5000&&bytes[0]==137&&html.Contains("&lt;b&gt;")&&html.Contains("A &amp; B")&&
            html.Contains("02　Test")&&html.Contains("data:image/png;base64,"),"local multi-step guide with escaped text and PNG");
        History(-1);TestAssert(!doc.A("tracks").Any(),"one undo removes complete take");
    }
    async Task SelfTest(){
        File.WriteAllText(Bridge.FileAt("support\\desktop-test.log"),"Fugavia WPF\n");
        foreach(string group in new[]{"palette","studio"}){
            var plan=await engine.Ask("palette-plan",new O("source",group));
            string info=DownloadInfo(plan);
            TestAssert(plan.I("count")==(group=="studio"?285:236)&&plan.N("bytes")==(group=="studio"?490420312:592820752)
                &&plan.S("digest").Length==64&&info.Contains("CC0 1.0")&&info.Contains("VCSL")&&info.Contains("バイト")
                &&(group=="studio"||info.Contains("VSCO-2-CE")),"offline download confirmation "+group);
        }
        if(config.A("projects").Count==0)TestAssert(config.I("native")==3,"fresh installation, local editor and native DSP");
        var song=await engine.Ask("new",new O("title","Fugavia QA","bpm",156));
        var t=new O("name","第1ヴァイオリン","id",Id(),"voice","vln","color",Mint,"vol",-3,"pan",0,"mode","midi","mute",false,"solo",false,"notes",new L(),"clips",new L(),"eq",new L(0,0,0),"zones",new L(),"channel",0);
        for(int i=0;i<12;i++)t.A("notes").Add(new L(i,.86,new int[]{60,64,67,62}[i%4]+2*(i/4),80+i,0));
        song.A("tracks").Add(t);LoadProject(song);mainGrid.IsEnabled=true;SetRange(0,12);await Analyze();
        TestAssert(analysis.A("hits").Rows.Any(r=>r.S("title")=="上行ゼクエンツ"),"pattern");
        var query=Query();query["filter"]="上行ゼクエンツ";query["here"]=true;
        var catalogue=await engine.Ask("catalogue",query);
        TestAssert(catalogue.I("total")>0&&catalogue.A("items").D(0).S("title")=="上行ゼクエンツ","technique catalogue");
        chosen.Add(Track.A("notes").Lines.First());chosen.Add(Track.A("notes").Lines.Last());
        SyncNoteSelection();await Analyze();
        TestAssert(focusNotes.Text.Contains("選択 2"),"two notes selected");
        chosen.Clear();SetRange(0,12);
        UpdateBrief("荘厳な戦闘曲","女声を保つ","末尾の急上昇","弦の重なりを検討");
        TestAssert(doc.D("brief").I("revision")==1,"fixed intent version");
        UpdateBrief("荘厳な戦闘曲","女声を保つ","末尾の急上昇","低弦の確認");
        TestAssert(doc.D("brief").I("revision")==1,"progress separate");
        var silent=Snapshot();silent.A("tracks").D(0)["mute"]=true;int frames=0;
        var watch=engine.Push;
        engine.Push=ev=>{if(ev.S("event")=="meter"&&ev.N("peak")==0)frames++;};
        await engine.Ask("play",new O("doc",silent,"serial",999,"at",0,"a",0,"b",4));
        for(int i=0;i<90&&frames<3;i++)await Task.Delay(50);
        await engine.Ask("stop");engine.Push=watch;TestAssert(frames>=3,"silent native output");
        Change(()=>Track.A("notes").Lines.ElementAt(8)[2]=60);
        History(-1);TestAssert(((L)Track.A("notes")[8]).I(2)==64,"undo");
        History(1);TestAssert(((L)Track.A("notes")[8]).I(2)==60,"redo");
        Change(()=>Track["fx"]=new L(new O("device","hall","params",new O("mix",25),"range",new L(0,4))));
        TestAssert(Track.A("fx").D(0).D("params").N("mix")==25,"region FX");
        Tab("rack");await Task.Delay(180);Capture("desktop-qa-rack");
        Tab("mix");await Task.Delay(180);Tab("notes");SetRange(0,4);
        EditNotes("copy");cur=12;EditNotes("paste");TestAssert(Track.A("notes").Count==16,"copy paste");History(-1);
        await Freeze(Track);TestAssert(Track.A("clips").Any(),"freeze");
        Tab("clip");Split(Clip,2);TestAssert(Track.A("clips").Count==2,"split");History(-1);
        await Save(true);var reload=await engine.Ask("load",new O("id",doc.S("id")));
        TestAssert(reload.D("brief").S("purpose")=="荘厳な戦闘曲","brief saved");
        TestAssert(reload.A("tracks").Count==1,"save and restore");
        var exported=await engine.Ask("export",new O("doc",Snapshot(),"kind","wav","region",new L(0,2)));
        TestAssert(exported.N("size")>50000,"WAV");
        string path=System.IO.Path.ChangeExtension(exported.S("path"),".m4a");
        await ConvertAudio(exported.S("path"),path,true);
        var m4a=await Ingest(doc.S("id"),path);TestAssert(m4a.A("tracks").Count==1,"M4A");
        Tab("notes");Align();await Analyze();await Task.Delay(350);Capture("desktop-qa");
        var exportedMidi=await engine.Ask("export",new O("doc",Snapshot(),"kind","mid"));
        var midi=await engine.Ask("new-midi",new O("path",exportedMidi.S("path")));
        TestAssert(midi.A("tracks").Count==1&&midi.S("id")!=doc.S("id"),"new project from MIDI");
        var blank=await engine.Ask("new",new O("title","Fugavia QA","bpm",144));
        LoadProject(blank);
        for(int j=0;j<2;j++){
            var row=t.Copy();row["id"]=Id();row["notes"]=new L();row["clips"]=new L();
            for(int k=0;k<64;k++)row.A("notes").Add(new L(k*.5,.4,60+k%5,85,0));
            blank.A("tracks").Add(row);
        }
        LoadProject(blank);await CheckEditScopes();
        blank["tracks"]=new L();LoadProject(blank);
        await CheckMidi();
        await CheckMcpEdits();
        TestAssert(true,"PASS");closing=true;Close();
    }
}
}
