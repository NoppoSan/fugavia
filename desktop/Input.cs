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

    string drag="";
    Point startPoint,lastPoint;
    double initial;
    O dragClip,oldClip;
    L origPoint;
    Dictionary<L,L> origNotes=new Dictionary<L,L>();
    L copied=new L();
    L copiedCues=new L();
    // A cue belongs to the MIDI note. Follow drags, quantize, transpose, copy and delete.
    static void FollowCues(O t,Dictionary<L,L> notes,bool remove){
        if(t.A("phrasing").Count==0)return;
        var changes=new Dictionary<Tuple<double,int>,L>();
        foreach(var p in notes)changes[Tuple.Create(p.Value.N(0),p.Value.I(2))]=p.Key;
        var keep=new L();
        foreach(var cue in t.A("phrasing").Lines){
            L n;
            if(changes.TryGetValue(Tuple.Create(cue.N(0),cue.I(1)),out n)){
                if(remove)continue;
                cue[0]=n[0];cue[1]=n[2];
            }
            keep.Add(cue);
        }
        t["phrasing"]=keep;
    }
    double copiedLen;
    bool dirtyDrag;
    int NoteAt(double y){return (int)Bound(keyTop-Math.Floor(y/KeyHeight),0,127);}
    void Wheel(Surface target,MouseWheelEventArgs e){
        e.Handled=true;
        if(Keyboard.Modifiers.HasFlag(ModifierKeys.Control))Zoom(scale*Math.Pow(1.18,e.Delta/120.0),BeatAt(e.GetPosition(target).X));
        else if(Keyboard.Modifiers.HasFlag(ModifierKeys.Shift)){left=Math.Max(0,left-e.Delta*.065/scale*16);RefreshView();}
        else if(target.Piano){keyTop=Bound(keyTop+Math.Round(e.Delta/40.0),Math.Ceiling((notes.ActualHeight-CCHeight)/KeyHeight),127);Invalidate();}
        else{panY-=e.Delta/2;AdjustScroll();Invalidate();}
    }
    void BeginDrag(Surface s,string kind,Point p){
        if(kind=="range"||kind=="box"||kind=="moveNote"||kind=="stretch")mcpBox=null;
        drag=kind;startPoint=lastPoint=p;dirtyDrag=false;s.CaptureMouse();
    }
    void MarkDrag(){if(!dirtyDrag){Remember();dirtyDrag=true;}}
    void SyncNoteSelection(){
        if(chosen.Count>0)SetRange(chosen.Min(n=>n.N(0)),chosen.Max(n=>n.N(0)+n.N(1)),false);
        else Selection();
        Invalidate();
    }
    void EndDrag(){
        if(drag=="")return;
        string prev=drag;drag="";
        if(dirtyDrag){
            if(origNotes.Count>0&&Track!=null){
                if(prev=="moveNote")FollowCues(Track,origNotes,false);
                foreach(var kv in origNotes)Zone(Track,Math.Min(kv.Key.N(0),kv.Value.N(0)),Math.Max(kv.Key.N(0)+kv.Key.N(1),kv.Value.N(0)+kv.Value.N(1)));
            }
            dirtyDrag=false;Finish();
        }
        origNotes.Clear();dragClip=oldClip=null;origPoint=null;
        if(prev=="range"||prev=="box"){
            O rectangle=null;
            if(prev=="box"){
                rectangle=McpGroup("ピアノロール",Palette[0],"pitch",new[]{tid},a,b,false);
                rectangle["pitch"]=new L(NoteAt(Math.Max(startPoint.Y,lastPoint.Y)),NoteAt(Math.Min(startPoint.Y,lastPoint.Y)));
            }
            SyncNoteSelection();mcpBox=rectangle;McpSync();Align();RefreshView();Restart();
        }
        else if(prev=="moveNote"||prev=="stretch"||prev=="draw"||prev=="velocity")SyncNoteSelection();
    }
    void PointerUp(Surface s,MouseButtonEventArgs e){
        if(s.IsMouseCaptured){PointerMove(s,e);EndDrag();s.ReleaseMouseCapture();}
    }
    O ClipAt(O t,double pos){
        double time=tempo.Sec(pos);
        return t.A("clips").Rows.LastOrDefault(c=>pos>=c.N("at")&&time<tempo.Sec(c.N("at"))+c.N("len"));
    }
    void PointerDown(Surface s,MouseButtonEventArgs e){
        if(doc==null)return;
        Point pt=e.GetPosition(s);
        if(e.ChangedButton==MouseButton.Middle){initial=left;BeginDrag(s,"hand",pt);return;}
        double pos=BeatAt(pt.X),tick=Snap(pos);
        bool right=e.ChangedButton==MouseButton.Right;
        if(!s.Piano){
            if(pt.Y>=Ruler){
                int i=(int)Math.Floor((pt.Y-Ruler+panY)/Lane);
                double y=pt.Y-Ruler+panY-i*Lane;
                if(i>=0&&i<doc.A("tracks").Count){
                    O t=doc.A("tracks").D(i);SelectTrack(t);
                    if(pt.X<Rail){
                        if(right||e.ClickCount>1||pt.X>181&&y<31){TrackSettings();return;}
                        if(Lane<68){
                            if(pt.X>=136&&pt.X<157){Change(()=>t["mute"]=!t.B("mute"));return;}
                            if(pt.X>=157&&pt.X<180){Change(()=>t["solo"]=!t.B("solo"));return;}
                        }
                        if(Lane==68&&y>32&&y<62){
                            if(pt.X>=34&&pt.X<62){Change(()=>t["mute"]=!t.B("mute"));return;}
                            if(pt.X>=62&&pt.X<93){Change(()=>t["solo"]=!t.B("solo"));return;}
                            if(pt.X>=93&&pt.X<=157){BeginDrag(s,"volume",pt);PointerMove(s,e);return;}
                        }
                        return;
                    }
                    // Do not trim or split an invisible clip through a MIDI lane.
                    var clip=ShowsRecordedClips(t)?ClipAt(t,pos):null;clipid=clip==null?"":clip.S("id");
                    if(clip!=null&&(right||e.ClickCount>1)){Tab("clip");Invalidate();return;}
                    if(mode=="clip")Tab(mode);
                    if(clip!=null&&tool=="split"){Split(clip,tick);return;}
                    if(clip!=null&&tool=="move"){
                        dragClip=clip;oldClip=clip.Copy();
                        double edge=X(tempo.Beat(tempo.Sec(clip.N("at"))+clip.N("len")));
                        BeginDrag(s,Math.Abs(pt.X-X(clip.N("at")))<7?"trimL":Math.Abs(edge-pt.X)<7?"trimR":"moveClip",pt);Invalidate();return;
                    }
                }else if(!doc.A("tracks").Any()&&e.ClickCount==2){ChooseImport();return;}
            }
            if(pt.X<Rail)return;
            if(right){Seek(tick);return;}
            chosen.Clear();initial=tick;BeginDrag(s,"range",pt);a=b=cur=anchor=tick;UpdateClock();Invalidate();return;
        }
        O row=Track;if(row==null)return;
        int key=NoteAt(pt.Y);
        if(pt.X<Rail){if(pt.X<Rail-65)TrackSettings();else PreviewNote(key);return;}
        if(pt.Y>=s.ActualHeight-CCHeight){
            if(cc=="vel"){
                L n=row.A("notes").Lines.OrderBy(k=>Math.Abs(X(k.N(0))-pt.X)).FirstOrDefault();
                if(n==null||Math.Abs(X(n.N(0))-pt.X)>13)return;
                if(!chosen.Contains(n)){chosen.Clear();chosen.Add(n);}
                foreach(L v in chosen)origNotes[v]=(L)Json.Clone(v);
                BeginDrag(s,"velocity",pt);PointerMove(s,e);
            }else{
                var line=row.D("cc").A(cc);
                L hit=line.Lines.FirstOrDefault(q=>Math.Abs(X(q.N(0))-pt.X)<7);
                if(right||Keyboard.Modifiers.HasFlag(ModifierKeys.Alt)){
                    if(hit!=null)Change(()=>{line.Remove(hit);Zone(row,hit.N(0),hit.N(0)+1);});return;
                }
                BeginDrag(s,"control",pt);MarkDrag();
                line=row.Sub("cc").Ensure(cc);origPoint=hit??new L(tick,80);
                if(hit==null)line.Add(origPoint);
                initial=origPoint.N(0);PointerMove(s,e);
            }
            return;
        }
        L note=row.A("notes").Lines.LastOrDefault(n=>n.I(2)==key&&pt.X>=X(n.N(0))-1&&pt.X<=X(n.N(0)+n.N(1))+2);
        if(note!=null){
            if(right){Change(()=>{Zone(row,note.N(0),note.N(0)+note.N(1));row.A("notes").Remove(note);chosen.Remove(note);});return;}
            if(Keyboard.Modifiers.HasFlag(ModifierKeys.Control)&&chosen.Contains(note)){chosen.Remove(note);SyncNoteSelection();return;}
            if(!chosen.Contains(note)&&!Keyboard.Modifiers.HasFlag(ModifierKeys.Control))chosen.Clear();
            chosen.Add(note);foreach(var n in chosen)origNotes[n]=(L)Json.Clone(n);
            BeginDrag(s,pt.X>X(note.N(0)+note.N(1))-5?"stretch":"moveNote",pt);PreviewNote(key);Invalidate();return;
        }
        if(right)return;
        chosen.Clear();
        if(pencil||e.ClickCount>1){
            double len=Step>0?Step:.5;
            var n=new L(tick,len,key,96,row.I("channel"));chosen.Add(n);
            BeginDrag(s,"draw",pt);MarkDrag();row.A("notes").Add(n);origNotes[n]=(L)Json.Clone(n);initial=tick;PreviewNote(key);Invalidate();return;
        }
        initial=tick;BeginDrag(s,"box",pt);
    }
    void PointerMove(Surface s,MouseEventArgs e){
        if(!s.IsMouseCaptured||drag=="")return;
        Point pt=e.GetPosition(s);lastPoint=pt;
        double x=Snap(BeatAt(pt.X));double dx=(pt.X-startPoint.X)/scale;
        double delta=Step>0?Math.Round(dx/Step,MidpointRounding.AwayFromZero)*Step:dx;
        double y=Bound((s.ActualHeight-4-pt.Y)/(CCHeight-10),0,1);
        if(drag=="hand"){left=Math.Max(0,initial-dx);RefreshView();return;}
        if(drag=="range"||drag=="box"){
            a=Math.Min(initial,x);b=Math.Max(initial,x);cur=anchor=a;
            if(drag=="box"){
                chosen.Clear();int low=NoteAt(Math.Max(pt.Y,startPoint.Y)),high=NoteAt(Math.Min(pt.Y,startPoint.Y));
                foreach(var n in Track.A("notes").Lines)if(n.N(0)+n.N(1)>a&&n.N(0)<b&&n.N(2)>=low&&n.N(2)<=high)chosen.Add(n);
            }
            UpdateClock();Invalidate();return;
        }
        if(drag=="volume"){MarkDrag();Track["vol"]=Math.Round(Bound((pt.X-98)/56*54-48,-48,6),1);}
        else if(drag=="control"){
            origPoint[0]=x;origPoint[1]=cc=="64"?(y>.5?127:0):(int)Math.Round(y*127);
            var line=Track.D("cc").A(cc);
            line.RemoveAll(item=>item!=origPoint&&Math.Abs(((L)item).N(0)-x)<1e-7);
            line.Sort((p,q)=>((L)p).N(0).CompareTo(((L)q).N(0)));
            Zone(Track,Math.Min(initial,x),Math.Max(initial,x)+tempo.Bar);
        }else if(dragClip!=null){
            double start=oldClip.N("at"),src=oldClip.N("start"),len=oldClip.N("len"),full=oldClip.N("original",oldClip.N("start")+oldClip.N("len"));
            double amount=tempo.Sec(Math.Max(0,start+delta))-tempo.Sec(start);
            if(drag=="moveClip"&&delta!=0){MarkDrag();dragClip["at"]=Snap(start+delta);}
            if(drag=="trimL"){
                amount=Bound(amount,-Math.Min(src,tempo.Sec(start)),len-.01);
                if(oldClip.B("reverse"))amount=Bound(amount,Math.Max(-tempo.Sec(start),src+len-full),len-.01);
                MarkDrag();dragClip["original"]=full;dragClip["at"]=tempo.Beat(tempo.Sec(start)+amount);dragClip["len"]=len-amount;
                if(!oldClip.B("reverse"))dragClip["start"]=src+amount;
            }
            if(drag=="trimR"){
                double end=tempo.Beat(tempo.Sec(start)+len);double add=tempo.Sec(Math.Max(0,end+delta))-tempo.Sec(end);
                add=Bound(add,.01-len,oldClip.B("reverse")?src:full-src-len);
                MarkDrag();dragClip["original"]=full;dragClip["len"]=len+add;if(oldClip.B("reverse"))dragClip["start"]=src-add;
            }
        }else if(origNotes.Count>0){
            int dy=NoteAt(pt.Y)-NoteAt(startPoint.Y);
            if(drag!="velocity"&&drag!="draw"&&dy==0&&delta==0&&!dirtyDrag)return;
            MarkDrag();
            foreach(var pair in origNotes){
                L n=pair.Key,old=pair.Value;
                if(drag=="draw")n[1]=Math.Max(old.N(1),x-initial);
                if(drag=="moveNote"){n[0]=Math.Max(0,old.N(0)+delta);n[2]=(int)Bound(old.N(2)+dy,0,127);}
                if(drag=="stretch")n[1]=Math.Max(.02,old.N(1)+delta);
                if(drag=="velocity")n[3]=(int)Bound(Math.Round(y*127),1,127);
            }
        }
        Invalidate();
    }
    List<L> SelectionNotes(){
        if(Track==null)return new List<L>();
        return chosen.Count>0?chosen.ToList():Track.A("notes").Lines.Where(n=>n.N(0)>=a&&n.N(0)<b).ToList();
    }
    void EditNotes(string action,int val=0){
        var t=Track;if(t==null)return;
        if(action=="paste"){
            if(copied.Count==0)return;
            double at=cur;Change(()=>{chosen.Clear();foreach(L n in copied.Lines){L z=(L)Json.Clone(n);z[0]=n.N(0)+at;z[4]=t.I("channel");chosen.Add(z);t.A("notes").Add(z);}
                foreach(L cue in copiedCues.Lines){var copy=(L)Json.Clone(cue);copy[0]=copy.N(0)+at;t.Ensure("phrasing").Add(copy);}
                Zone(t,at,at+copiedLen);a=at;b=at+copiedLen;});return;
        }
        var ns=SelectionNotes();if(ns.Count==0){Notify("音符または範囲を選択してください");return;}
        if(action=="copy"||action=="cut"||action=="duplicate"){
            double at=chosen.Count==0&&Selected?a:ns.Min(n=>n.N(0));copied.Clear();
            copiedLen=Math.Max(Selected&&chosen.Count==0?b-at:0,ns.Max(n=>n.N(0)+n.N(1))-at);
            foreach(var n in ns){var c=(L)Json.Clone(n);c[0]=c.N(0)-at;copied.Add(c);}
            copiedCues.Clear();
            var positions=new HashSet<Tuple<double,int>>(ns.Select(n=>Tuple.Create(n.N(0),n.I(2))));
            foreach(var cue in t.A("phrasing").Lines)if(positions.Contains(Tuple.Create(cue.N(0),cue.I(1)))){
                var c=(L)Json.Clone(cue);c[0]=c.N(0)-at;copiedCues.Add(c);
            }
            if(action=="duplicate"){cur=at+copiedLen;EditNotes("paste");return;}
            if(action=="copy"){Notify(ns.Count+" 音をコピーしました");return;}
            action="delete";
        }
        Change(()=>{
            var originals=ns.ToDictionary(n=>n,n=>(L)Json.Clone(n));
            foreach(var n in ns){
                double old=n.N(0);
                if(action=="delete")t.A("notes").Remove(n);
                if(action=="transpose")n[2]=(int)Bound(n.N(2)+val,0,127);
                if(action=="quantize")n[0]=Snap(old);
                Zone(t,Math.Min(n.N(0),old),Math.Max(n.N(0),old)+n.N(1));
            }
            FollowCues(t,originals,action=="delete");
            if(action=="delete")chosen.Clear();
        });
    }
    void Keys(object o,KeyEventArgs e){
        GuideKey(this,e);if(e.Handled)return;
        if(e.Key==Key.Escape&&requesting){e.Handled=true;CancelRequest();return;}
        if(doc==null||!mainGrid.IsEnabled)return;
        bool ctrl=Keyboard.Modifiers.HasFlag(ModifierKeys.Control);
        if(ctrl&&e.Key==Key.K){e.Handled=true;PatternList(Selected);return;}
        if(ctrl&&e.Key==Key.L){e.Handled=true;if(!showAside){showAside=true;LayoutSize();}RefreshConnection();return;}
        if(e.Key==Key.F4&&!ctrl&&Keyboard.Modifiers==ModifierKeys.None){e.Handled=true;ToggleBottom();return;}
        if(Keyboard.FocusedElement is TextBox){
            return;
        }
        if(Keyboard.FocusedElement is CheckBox&&e.Key==Key.Space)return;
        if(Keyboard.FocusedElement is ComboBox&&((ComboBox)Keyboard.FocusedElement).IsDropDownOpen)return;
        if(ctrl){
            switch(e.Key){
                case Key.N:NewProject();break;case Key.O:OpenSong();break;case Key.I:ChooseImport();break;
                case Key.S:SaveVersion();break;case Key.Z:History(Keyboard.Modifiers.HasFlag(ModifierKeys.Shift)?1:-1);break;case Key.Y:History(1);break;
                case Key.C:EditNotes("copy");break;case Key.X:EditNotes("cut");break;case Key.V:EditNotes("paste");break;case Key.D:EditNotes("duplicate");break;
                case Key.A:if(Track!=null){chosen.Clear();foreach(var n in Track.A("notes").Lines)chosen.Add(n);SyncNoteSelection();}break;
                default:return;
            }
        }else{
            switch(e.Key){
                case Key.B:OriginalPanel();break;
                case Key.Space:Toggle();break;case Key.Home:Stop(true);break;case Key.Enter:Stop(false);break;
                case Key.L:ToggleLoop();break;case Key.F:Fit();break;case Key.F1:Help();break;case Key.Q:EditNotes("quantize");break;
                case Key.D:pencil=!pencil;Tab("notes");break;
                case Key.D1:SetTool("select");break;case Key.D2:SetTool("move");break;case Key.D3:SetTool("split");break;
                case Key.Delete:if(mode=="clip")DeleteClip();else EditNotes("delete");break;
                case Key.Escape:chosen.Clear();SyncNoteSelection();break;
                case Key.M:case Key.S:if(Track!=null){var k=e.Key==Key.M?"mute":"solo";Change(()=>Track[k]=!Track.B(k));}break;
                default:return;
            }
        }
        e.Handled=true;
    }
    async void SaveVersion(){await SaveSong("save",Keyboard.Modifiers.HasFlag(ModifierKeys.Shift));}

}
}
