using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Linq;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Input;
namespace Fugavia {
partial class Studio {
    sealed partial class MidiWindow {
        readonly StackPanel surface=V();
        readonly Dictionary<int,int> down=new Dictionary<int,int>();
        readonly List<Button> tiles=new List<Button>();
        static readonly Key[] pianoKeys={Key.A,Key.W,Key.S,Key.E,Key.D,Key.F,Key.T,Key.G,Key.Y,Key.H,Key.U,Key.J,Key.K};
        static readonly Key[] padKeys={Key.D1,Key.D2,Key.D3,Key.D4,Key.Q,Key.W,Key.E,Key.R,Key.A,Key.S,Key.D,Key.F,Key.Z,Key.X,Key.C,Key.V};
        static readonly string[] drums={"キック","スネア","ハット","開ハット","タム低","タム","タム中","タム高","リム","手拍子","ペダル","クラッシュ","タム上","ライド","タンバリン","カウベル"};
        bool Virtual{get{return source.SelectedIndex==1;}}
        bool Padded{get{return pads.SelectedIndex==1;}}
        int root=60;
        Key[] Keys{get{return Padded?padKeys:pianoKeys;}}
        void SetupKeyboard(){
            surface.Visibility=Visibility.Collapsed;
            dialog.Deactivated+=delegate{ReleaseKeys();};
            dialog.PreviewKeyDown+=(o,e)=>{
                if(!Virtual||!surface.IsEnabled||Keyboard.FocusedElement is TextBox||
                    (Keyboard.Modifiers&(ModifierKeys.Control|ModifierKeys.Alt|ModifierKeys.Windows))!=0||
                    new[]{source,pads,voice,listen,backing,first,sendChannel,destination}.Any(c=>c.IsDropDownOpen))return;
                int i=Array.IndexOf(Keys,e.Key);
                if(i<0)return;
                e.Handled=true;if(!e.IsRepeat)Press(i);
            };
            dialog.PreviewKeyUp+=(o,e)=>{
                int i=Array.IndexOf(Keys,e.Key);
                if(!Virtual||i<0||!down.ContainsKey(i))return;
                e.Handled=true;Release(i);
            };
        }
        void ReleaseKeys(){foreach(int i in down.Keys.ToArray())Release(i);}
        static bool Sharp(int i){return i==1||i==3||i==6||i==8||i==10;}
        void PaintKey(int i,bool pressed){
            var key=tiles[i];
            if(pressed){key.Background=C(Gold);key.Foreground=C(Ink);}
            else if(Padded)StyleBtn(key,3);
            else{key.Background=C(Sharp(i)?Bg:Paper);key.Foreground=C(Sharp(i)?Txt:Ink);}
        }
        void Press(int i){
            if(!Virtual||down.ContainsKey(i)||cancel!=null||Voice=="")return;
            int n=(Padded?first.SelectedIndex:root)+i;
            down[i]=n;PaintKey(i,true);
            Input(new byte[]{(byte)(Padded?153:144),(byte)n,(byte)(Keyboard.Modifiers.HasFlag(ModifierKeys.Shift)?120:85)},Stopwatch.GetTimestamp());
        }
        void Release(int i){
            int n;if(!down.TryGetValue(i,out n))return;
            down.Remove(i);
            if(i<tiles.Count)PaintKey(i,false);
            Input(new byte[]{(byte)(Padded?137:128),(byte)n,0},Stopwatch.GetTimestamp());
        }
        void Octave(int delta){
            ReleaseKeys();root=Math.Max(0,Math.Min(108,root+delta*12));DrawKeyboard();
        }
        void DrawKeyboard(){
            surface.Visibility=Virtual?Visibility.Visible:Visibility.Collapsed;
            surface.Children.Clear();tiles.Clear();if(!Virtual)return;
            if(!Padded)surface.Children.Add(H(Btn("−",()=>Octave(-1)),Gap(),T("C"+(root/12-1)+"　オクターブ",12),Gap(),Btn("＋",()=>Octave(1))));
            var keys=Keys;
            var piano=new Grid();
            for(int i=0;i<32;i++)piano.ColumnDefinitions.Add(new ColumnDefinition());
            Panel keypad=Padded?(Panel)new System.Windows.Controls.Primitives.UniformGrid{Columns=4}:piano;
            int white=0;
            keypad.Margin=new Thickness(0,6,0,6);
            for(int j=0;j<keys.Length;j++){
                int i=j;
                string cap=Padded?"1234QWERASDFZXCV"[i]+"　"+drums[i]:keys[i].ToString();
                var btn=Btn(cap,null,null,Padded?3:0);
                btn.Padding=new Thickness(0);btn.Margin=new Thickness(1);
                btn.Height=Padded?32:Sharp(i)?43:72;
                if(!Padded){
                    Grid.SetColumn(btn,4*white-(Sharp(i)?1:0));
                    Grid.SetColumnSpan(btn,Sharp(i)?2:4);
                    if(Sharp(i))System.Windows.Controls.Panel.SetZIndex(btn,1);
                    else{white++;btn.Padding=new Thickness(0,43,0,0);}
                }
                btn.VerticalAlignment=VerticalAlignment.Top;
                btn.Focusable=false;
                btn.PreviewMouseLeftButtonDown+=(o,e)=>{e.Handled=true;btn.CaptureMouse();Press(i);};
                btn.PreviewMouseLeftButtonUp+=(o,e)=>{e.Handled=true;Release(i);btn.ReleaseMouseCapture();};
                btn.LostMouseCapture+=delegate{Release(i);};
                tiles.Add(btn);PaintKey(i,false);keypad.Children.Add(btn);
            }
            surface.Children.Add(keypad);
        }
    }
}
}
