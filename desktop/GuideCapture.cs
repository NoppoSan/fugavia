using System;
using System.IO;
using System.Net;
using System.Text;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Input;
using System.Windows.Media;
using System.Windows.Media.Imaging;
using Microsoft.Win32;

namespace Fugavia {
partial class Studio {
    string manualPath,manualProject,manualSections;
    int manualCount;
    DateTime manualStamp;
    bool documenting;
    static byte[] Snap(FrameworkElement surface){
        surface.UpdateLayout();
        int w=(int)Math.Ceiling(surface.ActualWidth),h=(int)Math.Ceiling(surface.ActualHeight);
        if(w<1||h<1||(long)w*h>36000000)throw new Exception("ウィンドウの大きさを調整してください。");
        var snap=new RenderTargetBitmap(w,h,96,96,PixelFormats.Pbgra32);
        snap.Render(surface);
        var encoder=new PngBitmapEncoder();
        encoder.Frames.Add(BitmapFrame.Create(snap));
        using(var stream=new MemoryStream()){encoder.Save(stream);return stream.ToArray();}
    }
    static string GuideSection(int number,string title,string memo,byte[] png){
        return "<section><h2>"+number.ToString("00")+"　"+WebUtility.HtmlEncode(title)+"</h2><p>"+
            WebUtility.HtmlEncode(memo)+"</p><img alt=\"手順 "+number+
            " の画面\" src=\"data:image/png;base64,"+Convert.ToBase64String(png)+"\"></section>\n";
    }
    const string ManualHead="<!doctype html><html lang=\"ja\"><meta charset=\"utf-8\">"+
        "<meta name=\"viewport\" content=\"width=device-width,initial-scale=1\">"+
        "<meta http-equiv=\"Content-Security-Policy\" content=\"default-src 'none'; img-src data:; style-src 'unsafe-inline'\">"+
        "<title>Fugavia 操作手順</title><style>body{max-width:1100px;margin:auto;padding:4%;color:#202328;font:16px/1.65 sans-serif}"+
        "h1{font-size:16px;letter-spacing:.12em}h2{margin:0;font-size:1.3em}p{white-space:pre-wrap}"+
        "section{border-top:3px solid #c57e24;padding:1.5em 0 3em;break-inside:avoid;overflow-wrap:anywhere}img{max-width:100%;height:auto}"+
        "@media print{section+section{break-before:page}}</style><body><h1>Fugavia　操作手順</h1>";
    void GuideKey(Window owner,KeyEventArgs e){
        if(e.Key!=Key.F12||Keyboard.Modifiers!=(ModifierKeys.Control|ModifierKeys.Shift))return;
        e.Handled=true;CaptureGuide(owner);
    }
    void CaptureGuide(Window owner){
        if(documenting||doc==null)return;
        documenting=true;
        try{
            var surface=owner==this?mainGrid:(FrameworkElement)owner.Content;
            byte[] png=Snap(surface);
            string project=doc.S("id");
            bool append=manualProject==project&&manualCount>0&&manualSections.Length<36000000&&
                File.Exists(manualPath)&&File.GetLastWriteTimeUtc(manualPath)==manualStamp;
            var title=Field(owner==this?"編集画面":owner.Title.Split('·')[0].Trim());
            title.MaxLength=90;
            var memo=BriefField("",1500,78);
            var format=Combo(append?new[]{"手順 "+(manualCount+1)+" を追加　"+Path.GetFileName(manualPath),"新しい手順書（HTML）","画面だけ（PNG）"}:
                new[]{"新しい手順書（HTML）","画面だけ（PNG）"},0,420);
            var image=new BitmapImage();
            using(var ms=new MemoryStream(png)){
                image.BeginInit();image.CacheOption=BitmapCacheOption.OnLoad;image.DecodePixelWidth=450;
                image.StreamSource=ms;image.EndInit();image.Freeze();
            }
            Window win=null;
            var save=Btn("保存",()=>win.DialogResult=true,null,1);
            var box=V(new Image{Source=image,MaxHeight=156,Stretch=Stretch.Uniform},Space(5),
                P("この画面の文字も保存します。写したくない情報がないか確認してください。送信はしません。"),
                FieldGroup("保存先・形式",format),FieldGroup("操作の見出し",title),FieldGroup("どこをどう操作したか",memo),
                Row(null,H(Btn("キャンセル",()=>win.Close()),save)));
            win=Dialog("操作を記録",box,525);win.Owner=owner;
            format.SelectionChanged+=delegate{title.IsEnabled=memo.IsEnabled=format.SelectedIndex!=format.Items.Count-1;};
            if(win.ShowDialog()!=true)return;
            bool more=append&&format.SelectedIndex==0;
            bool raw=format.SelectedIndex==format.Items.Count-1;
            string path=manualPath;
            if(!more){
                var picker=new SaveFileDialog{
                    Filter=raw?"PNG 画像|*.png":"手順書|*.html",DefaultExt=raw?".png":".html",
                    AddExtension=true,OverwritePrompt=true,FileName="Fugavia-"+DateTime.Now.ToString("yyyyMMdd-HHmmss")};
                if(picker.ShowDialog(owner)!=true)return;
                path=picker.FileName;
            }
            if(!String.Equals(Path.GetExtension(path),raw?".png":".html",StringComparison.OrdinalIgnoreCase))
                throw new Exception("保存形式に合う拡張子を使ってください。");
            if(raw){File.WriteAllBytes(path,png);}
            else{
                int count=more?manualCount+1:1;
                string sections=(more?manualSections:"")+GuideSection(count,Clean(title.Text),Clean(memo.Text),png);
                string tmp=path+"."+Id()+".tmp";
                try{
                    File.WriteAllText(tmp,ManualHead+sections+"</body></html>",new UTF8Encoding(false));
                    if(more&&(!File.Exists(path)||File.GetLastWriteTimeUtc(path)!=manualStamp))
                        throw new Exception("手順書が変更されています。新しい手順書に保存してください。");
                    if(File.Exists(path))File.Replace(tmp,path,null);else File.Move(tmp,path);
                }finally{if(File.Exists(tmp))File.Delete(tmp);}
                manualSections=sections;manualProject=project;manualCount=count;manualPath=path;
                manualStamp=File.GetLastWriteTimeUtc(path);
            }
            Notify("保存しました　"+Path.GetFileName(path));
        }catch(Exception ex){MessageBox.Show(owner,ex.Message,"操作を記録",MessageBoxButton.OK,MessageBoxImage.Warning);}
        finally{documenting=false;}
    }
}
}
