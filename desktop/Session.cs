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

    void LoadProject(O data){
        if(manualProject!=data.S("id")){manualProject=manualPath=manualSections=null;manualCount=0;}
        mcpPoint=null;Silence();loading=true;doc=data;sourceBox.IsEnabled=true;
        ResetRequestScope();
        var v=doc.D("view");a=v.N("a");b=v.N("b");cur=anchor=v.N("cur");left=v.N("left");
        scale=Bound(v.N("scale",22),.5,128);grid=v.N("grid",.25);scopeAll=v.S("scope")=="all";
        tid=v.S("track");if(Track==null)tid=doc.A("tracks").Rows.Select(t=>t.S("id")).FirstOrDefault()??"";
        panY=0;clipid="";mode="notes";loop=false;refIndex=-1;changed=false;undo.Clear();redo.Clear();chosen.Clear();
        peaks.Clear();waiting.Clear();generation++;revTick++;analysis=new O();
        snapBox.SelectedIndex=Array.FindIndex(grids,k=>Math.Abs(k-grid)<1e-5);
        sourceBox.Items.Clear();sourceBox.Items.Add("編集ミックス");foreach(O r in doc.A("references").Rows)sourceBox.Items.Add(r.S("name"));
        sourceBox.SelectedIndex=0;loading=false;
        RefreshAll();Align();ShowTrack();QueueWaves();
        if(!Program.Checking)CheckInventory();
        if(doc.D("rebuild").A("archivedVoiceScores").Count>0)Notify("声の譜面を音声クリップに置き換えました。元の音符も曲内に保管しました。");
        else Notify((doc.ContainsKey("collection")?doc.S("collection")+"    /    ":"")+doc.S("title")+"　　"+doc.A("tracks").Count+" トラック");
        if(fileMode)UpdateFileTitle();
    }
    void RefreshAll(){
        tempo=new Tempo(doc);loading=true;
        if(Track==null&&doc.A("tracks").Count>0)tid=doc.A("tracks").D(0).S("id");
        UpdateFileTitle();
        var name=T(doc.S("title"),13,Txt,true);name.MaxWidth=154;
        projectBtn.Content=H(name,Gap(10),Icon("\uE70D",11,Muted));
        trackCount.Text=doc.A("tracks").Count.ToString("00");
        master.Value=doc.N("master");masterText.Text=Num(master.Value)+" dB";
        summary.Text=Time(tempo.Sec(tempo.End)).Substring(0,5)+"    /    "+doc.A("tracks").Count+" tracks";
        undoBtn.IsEnabled=undo.Count>0;redoBtn.IsEnabled=redo.Count>0;

        StyleBtn(loopBtn,loop?2:0);
        loading=false;
        RefreshView();Tab(mode);Selection();QueueWaves();
    }
    O Snapshot(){
        var copy=doc.Copy();
        copy["view"]=new O("a",a,"b",b,"cur",cur,"left",left,"scale",scale,"grid",grid,"track",tid,"scope",scopeAll?"all":"track");
        return copy;
    }
    async Task<bool> Save(bool checkpoint){
        if(fileMode)return !checkpoint||await SaveSong();
        saveTimer.Stop();
        if(doc==null||Program.Test=="--check")return true;
        while(saving)await Task.Delay(35);
        if(!changed&&!checkpoint)return true;
        saving=true;int tick=revTick;var p=doc;
        try{
            saved.Text="保存中…";
            var r=await engine.Ask("save",new O("doc",Snapshot(),"checkpoint",checkpoint));
            if(doc.S("id")==p.S("id")){
                doc["rev"]=r["rev"];doc["updated"]=r["updated"];
                if(tick==revTick){changed=false;saved.Text="保存済み";saved.Foreground=C(Muted);}
                else{saveTimer.Stop();saveTimer.Start();}
            }
            if(checkpoint)Notify("復元用のバージョンを保存しました");return true;
        }catch(Exception ex){saved.Text="保存失敗";saved.Foreground=C(Red);Error(ex);return false;}
        finally{saving=false;}
    }
    async void ClosingStudio(object sender,System.ComponentModel.CancelEventArgs e){
        if(closing||Program.Checking)return;
        e.Cancel=true;
        if(requesting){exitAfterRequest=true;CancelRequest();return;}
        if(mcpWriting||mcpHistory){Notify("編集の完了後に終了してください。");return;}
        if(recording||editing){Notify(recording?"録音を停止してから終了してください。":"処理の完了後に終了してください。");return;}
        if(fileMode){
            if(fileBusy||saving||!await ConfirmLeave())return;
            fileBusy=true;Silence();
            mainGrid.IsEnabled=false;
            if(!await RecoverFile(true)&&!Confirm("復旧用の写しを作れませんでした。このまま閉じますか？")){mainGrid.IsEnabled=true;fileBusy=false;return;}
            closing=true;await Dispatcher.BeginInvoke(new Action(Close));return;
        }
        Silence();IsEnabled=false;
        try{
            bool ok=await Save(false);
            if(!ok&&MessageBox.Show(this,"保存できなかった変更を破棄して閉じますか？","Fugavia",MessageBoxButton.YesNo,MessageBoxImage.Warning)!=MessageBoxResult.Yes)return;
            closing=true;await Dispatcher.BeginInvoke(new Action(Close));
        }finally{IsEnabled=true;}
    }
    readonly System.Runtime.CompilerServices.ConditionalWeakTable<O,object> mcpSteps=new System.Runtime.CompilerServices.ConditionalWeakTable<O,object>();
    bool AgentStep(O step){object value;return mcpSteps.TryGetValue(step,out value);}
    void Remember(bool agent=false){
        var step=doc.Copy();undo.Add(step);
        if(agent)mcpSteps.Add(step,new object());
        if(undo.Count(s=>AgentStep(s)==agent)>(agent?128:25))
            undo.RemoveAt(undo.FindIndex(s=>AgentStep(s)==agent));
        redo.Clear();
    }
    void Finish(){
        mcpPoint=null;changed=true;revTick++;refIndex=-1;loading=true;sourceBox.SelectedIndex=0;loading=false;
        RefreshAll();if(!saveTimer.IsEnabled)saveTimer.Start();Restart();
    }
    void Change(Action act){
        if(loading||doc==null)return;
        Remember();try{act();Finish();}catch{doc=undo.Last();undo.RemoveAt(undo.Count-1);RefreshAll();throw;}
    }
    void History(int direction){
        var src=direction<0?undo:redo;var dest=direction<0?redo:undo;if(src.Count==0)return;
        if(src.Last().S("id")!=doc.S("id")){SwitchMcpHistory(direction);return;}
        if(AgentStep(src.Last())&&!AgentStep(doc))mcpSteps.Add(doc,new object());dest.Add(doc);var rev=doc["rev"];doc=src.Last();src.RemoveAt(src.Count-1);doc["rev"]=rev;
        chosen.Clear();clipid="";Finish();Notify(direction<0?"変更を取り消しました":"変更をやり直しました");
    }
    void RefreshView(){AdjustScroll();UpdateClock();Invalidate();}
    void Invalidate(){if(timeline!=null)timeline.InvalidateVisual();if(notes!=null)notes.InvalidateVisual();if(navigator!=null)navigator.InvalidateVisual();UpdateStripLevels();}
    void UpdateClock(){
        if(tempo==null)return;
        clock.Text=Time(tempo.Sec(cur));double unit=4/doc.A("meter").N(1);
        double tick=(cur%tempo.Bar)/unit;
        beatLabel.Text=preparingAudio?"音声を準備中…":((int)(cur/tempo.Bar)+1).ToString("000")+"  ·  "+((int)tick+1).ToString()+"  ·  "+((int)((tick%1)*100)).ToString("00");
        bpmBtn.Content=Num(Math.Round(tempo.Bpm(cur),2))+" BPM    "+doc.A("meter").S(0)+"/"+doc.A("meter").S(1);
    }
    double WidthBeats{get{return Math.Max(30,timeline.ActualWidth-Rail)/scale;}}
    void AdjustScroll(){
        if(doc==null||tempo==null||hScroll==null)return;
        bool old=loading;loading=true;
        double page=Math.Max(1,timeline.ActualHeight-Ruler);
        trackScroll.Maximum=Math.Max(0,doc.A("tracks").Count*Lane-page);trackScroll.ViewportSize=page;
        panY=Bound(panY,0,trackScroll.Maximum);trackScroll.Value=panY;
        hScroll.ViewportSize=WidthBeats;hScroll.Maximum=Math.Max(tempo.Bar*8,Math.Max(tempo.End,b)+tempo.Bar*6-WidthBeats);
        left=Bound(left,0,hScroll.Maximum);hScroll.Value=left;zoom.Value=Bound((Math.Log(scale,2)+1)*12.5,0,100);loading=old;
    }
    void Zoom(double val,double anchorBeat){
        if(tempo==null)return;
        double center=double.IsNaN(anchorBeat)?(cur>=left&&cur<=left+WidthBeats?cur:left+WidthBeats*.5):anchorBeat;
        double px=(center-left)*scale;scale=Bound(val,.5,128);left=Math.Max(0,center-px/scale);RefreshView();
    }
    void Fit(){left=0;scale=Bound((timeline.ActualWidth-Rail-12)/Math.Max(tempo.Bar*4,tempo.End+tempo.Bar),.5,128);RefreshView();}
    void ShowTrack(){
        if(Track==null)return;
        double row=doc.A("tracks").IndexOf(Track)*Lane,pg=Math.Max(80,timeline.ActualHeight-Ruler);
        if(row<panY||row+Lane>panY+pg)panY=Math.Max(0,row-Lane);
        AdjustScroll();Invalidate();
    }
    void SelectTrack(O t){
        if(t==null||tid==t.S("id"))return;
        mcpBox=null;
        tid=t.S("id");scopeAll=false;clipid="";chosen.Clear();Align();Tab(mode);Selection();
    }
    void SetRange(double l,double r,bool move=true){
        mcpBox=null;
        a=Math.Max(0,Math.Min(l,r));b=Math.Max(a,Math.Max(l,r));if(move)cur=anchor=a;
        if(!Selected)b=a;Selection();UpdateClock();Invalidate();
    }
    void SetTool(string value){tool=value;foreach(var p in tools)StyleBtn(p.Value,p.Key==tool?2:0);}
    void Align(){
        var t=Track;if(t==null||!t.A("notes").Any()){keyTop=70;return;}
        var ns=t.A("notes").Lines.Where(n=>n.N(0)+n.N(1)>a&&n.N(0)<b).ToList();
        if(ns.Count==0)ns=t.A("notes").Lines.Take(30).ToList();
        double rows=Math.Max(6,Math.Floor((notes.ActualHeight>0?notes.ActualHeight-CCHeight:168)/KeyHeight));
        keyTop=Bound(Math.Floor((ns.Max(n=>n.N(2))+ns.Min(n=>n.N(2))+rows)/2),rows-1,127);
    }
    async void CallQuiet(string op,O x){try{await engine.Send(op,x);}catch(Exception ex){Notify(ex.Message);}}
    void ToggleLoop(){loop=!loop;StyleBtn(loopBtn,loop?2:0);Restart();}
    void Restart(){if(playing){restartTimer.Stop();restartTimer.Start();}}
    void Toggle(){if(recording){Record();return;}if(playing){Silence();return;}anchor=cur;StartAudio();}
    bool mcpRangePlay;
    bool preparingAudio;
    void StartTransport(){
        playing=preparingAudio=true;
        playBtn.Content=T("…",15,Ink,true);
        playBtn.ToolTip="音声を準備中　クリックまたは Space で中止";
        UpdateClock();
    }
    void Silence(){
        mcpRangePlay=false;mcpAudibleTempo=null;
        restartTimer.Stop();playTimer.Stop();clockwatch.Reset();serial++;
        if(playing)CallQuiet("stop",new O());
        if(preparingAudio){preparingAudio=false;UpdateClock();}
        playBtn.ToolTip="再生／一時停止　Space";
        playing=false;playBtn.Content=Icon("\uE768",16,Ink);level.Width=0;meters=new O();peak=0;Invalidate();
    }
    void Stop(bool home){
        if(recording){Record();return;}
        Silence();cur=home?0:anchor;if(home)left=0;RefreshView();
    }
    void Seek(double pos){
        cur=anchor=Math.Max(0,pos);
        if(playing)StartAudio();RefreshView();
    }
    async void StartAudio(){
        Silence();if(doc==null||recording)return;
        if(!Current.A("tracks").Any()){Notify("音声またはMIDIトラックを追加してください。");return;}
        int num=serial;StartTransport();
        var args=new O("doc",doc.Copy(),"serial",num,"at",cur,"a",a,"b",b,"loop",loop,"reference",refIndex,"click",click);
        try{
            await engine.Ask("play",args);
        }catch(Exception ex){if(serial==num){Silence();Error(ex);}}
    }
    void EngineEvent(O ev){
        if(ev.S("event")=="phase"){
            if(requesting&&requestId!=null&&ev.S("requestId")==requestId)UpdateRequest(ev.S("phase"));
            return;
        }
        if(!playing||ev.I("serial")!=serial)return;
        if(ev.S("event")=="fault"){Silence();Notify(ev.S("error"));if(!Program.Checking)MessageBox.Show(this,ev.S("error"),"Fugavia");return;}
        if(ev.S("event")=="done"){Stop(false);return;}
        if(ev.S("event")!="meter")return;
        if(preparingAudio){
            preparingAudio=false;
            playBtn.Content=Icon("\uE769",16,Ink);
            playBtn.ToolTip="一時停止　Space";
            UpdateClock();
        }
        meters=ev.D("levels");peak=ev.N("peak");
        level.Width=86*Bound(1+Math.Log10(.001+peak)/3,0,1);level.Background=C(peak>.96?Red:"#92CBAB");
        meterBeat=ev.N("beat");if(midiClock!=null)midiClock(meterBeat);
        clockwatch.Restart();playTimer.Start();Animate();
    }
    void Animate(){
        if(!playing||timeline.IsMouseCaptured||notes.IsMouseCaptured)return;
        var audible=mcpAudibleTempo??tempo;
        cur=audible.Beat(audible.Sec(meterBeat)+Math.Min(.155,clockwatch.Elapsed.TotalSeconds));
        if(!mcpRangePlay&&loop&&b>a&&cur>=b)cur=tempo.Beat(tempo.Sec(a)+(tempo.Sec(cur)-tempo.Sec(a))%(tempo.Sec(b)-tempo.Sec(a)));
        if(cur<left||cur>left+WidthBeats-.15){left=Math.Max(0,cur-WidthBeats*.14);AdjustScroll();}
        UpdateClock();Invalidate();
    }
    async void PreviewNote(int k){
        if(Track==null||playing||Program.Checking||k<0||k>127)return;
        try{
            var packet=new O("n",k,"v",Track.S("voice"),"params",Track.D("voiceParams").Copy());
            await engine.Send("note",packet);
        }
        catch(Exception ex){Notify(ex.Message);}
    }
    void Zone(O t,double l,double r){
        if(t.S("mode")=="midi"||t.A("clips").Count==0)return;
        t["mode"]="linked";var all=t.Ensure("zones");all.Add(new L(Math.Max(0,l-.025),r+.08));
        var merged=new L();L last=null;
        foreach(L z in all.Lines.OrderBy(x=>x.N(0))){
            if(last!=null&&last.N(1)+.08>=z.N(0))last[1]=Math.Max(last.N(1),z.N(1));
            else{last=z;merged.Add(last);}
        }
        t["zones"]=merged;
    }

}
}
