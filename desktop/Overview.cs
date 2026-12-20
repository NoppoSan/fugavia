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

    double Lane=28;
    double KeyHeight{get{return notes==null||notes.ActualHeight<20?9:Bound(Math.Floor((notes.ActualHeight-CCHeight)/24),6,16);}}
    GridLength priorTop,priorBottom;
    void CycleDensity(){
        double off=panY/Lane;
        Lane=Lane==28?44:Lane==44?68:28;
        panY=off*Lane;trackScroll.SmallChange=Lane;trackScroll.LargeChange=Lane*4;
        densityBtn.ToolTip="高さ "+Lane+"　クリックで変更";AdjustScroll();Invalidate();
    }
    void ToggleBottom(){
        var r=work.RowDefinitions;compactBottom=!compactBottom;
        if(compactBottom){
            priorTop=r[1].Height;priorBottom=r[4].Height;
            r[1].Height=Len(-1);r[4].MinHeight=36;r[4].Height=Len(36);
        }else{
            r[4].MinHeight=222;r[1].Height=priorTop;r[4].Height=priorBottom;
        }
        work.Children.OfType<GridSplitter>().First().IsEnabled=!compactBottom;
        collapseBtn.Content=Icon(compactBottom?"\uE70E":"\uE70D",14,Muted);
        editorControls.Visibility=compactBottom?Visibility.Collapsed:Visibility.Visible;
        lowerBody.Visibility=compactBottom?Visibility.Collapsed:Visibility.Visible;
        work.UpdateLayout();AdjustScroll();Align();Invalidate();
    }
    // Overview uses the actual peaks, or the note velocity on unrendered tracks.
    sealed class ArrangementMap:FrameworkElement{
        readonly Studio s;
        double[] envelope=new double[0];
        int serial=-1,version=-1,count=-1;
        O shown;
        public ArrangementMap(Studio parent){
            s=parent;Cursor=Cursors.Hand;ClipToBounds=true;
            ToolTip="曲全体　クリックで再生位置を移動・ドラッグで表示範囲を移動";
            MouseLeftButtonDown+=delegate(object sender,MouseButtonEventArgs e){
                if(s.doc==null||s.recording)return;
                CaptureMouse();Point p=e.GetPosition(this);MoveTo(p,true);e.Handled=true;
            };
            MouseMove+=delegate(object sender,MouseEventArgs e){if(IsMouseCaptured)MoveTo(e.GetPosition(this),false);};
            MouseLeftButtonUp+=delegate{ReleaseMouseCapture();};
        }
        void MoveTo(Point p,bool seek){
            double end=Math.Max(s.tempo.Bar,s.tempo.End),at=Bound(p.X/Math.Max(ActualWidth,1),0,1)*end;
            s.left=Math.Max(0,at-s.WidthBeats*.5);
            if(seek)s.Seek(at);else s.RefreshView();
        }
        void Rebuild(int size,double end){
            envelope=new double[size];serial=s.generation;version=s.revTick;count=s.peaks.Count;
            shown=s.Current;
            foreach(O track in shown.A("tracks").Rows){
                foreach(O c in track.A("clips").Rows){
                    Wave p;if(!s.peaks.TryGetValue(c.S("src"),out p)||p.length<=0||p.bins.Length==0)continue;
                    double at=s.tempo.Sec(c.N("at")),len=c.N("len");
                    for(int j=0;j<size;j++){
                        double rel=s.tempo.Sec(end*j/size)-at;if(rel<0||rel>=len)continue;
                        int i=(int)((c.N("start")+(c.B("reverse")?len-rel:rel))*p.bins.Length/p.length);
                        if(i>=0&&i<p.bins.Length)envelope[j]+=p.bins[i]/255.0;
                    }
                }
                if(track.A("clips").Count==0||track.S("mode")=="midi"){
                    foreach(L n in track.A("notes").Lines){
                        int index=(int)(n.N(0)*size/end);if(index>=0&&index<size)envelope[index]+=n.N(3)/127;
                    }
                }
            }
            double peak=Math.Max(.001,envelope.Max());
            for(int i=0;i<size;i++)envelope[i]=Math.Sqrt(envelope[i]/peak);
        }
        protected override void OnRender(DrawingContext d){
            double w=ActualWidth,h=ActualHeight;if(w<48||h<10||s.tempo==null)return;
            double end=Math.Max(s.tempo.Bar,s.tempo.End),px=w/end;
            int n=Math.Max(1,(int)(w/2));
            if(shown!=s.Current||serial!=s.generation||version!=s.revTick||count!=s.peaks.Count||envelope.Length!=n)Rebuild(n,end);
            Fill(d,"#101215",0,0,w,h,2);
            double a=s.left*px,b=Math.Min(w,(s.left+s.WidthBeats)*px);
            Fill(d,"#353A41",a,0,b-a,h);double mid=h*.5;
            for(int i=0;i<n;i++){
                double x=i*w/n,v=Math.Max(.6,envelope[i]*(mid-3));
                Fill(d,x>=a&&x<=b?"#D3D8DB":"#727980",x,mid-v,1.4,2*v);
            }
            if(s.Selected)Fill(d,Gold,s.a*px,0,Math.Max(2,(s.b-s.a)*px),2);
            Segment(d,Paper,a,0,a,h);Segment(d,Paper,b,0,b,h);
            Segment(d,Gold,s.cur*px,0,s.cur*px,h,1.6);
        }
    }

}
}
