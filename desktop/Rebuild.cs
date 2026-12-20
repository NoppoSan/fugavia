using System;
using System.IO;
using System.Linq;
using System.Windows;
using System.Windows.Controls;
using System.Threading.Tasks;
using Microsoft.Win32;
namespace Fugavia {
partial class Studio {
    static string UnusedMedia(double bytes){
        return "この曲には使わなくなった素材が約 "+(bytes>=1e8?(bytes/1e9).ToString("0.00")+" GB":Math.Ceiling(bytes/1e6)+" MB")+" あります。ファイルは残してあります。";
    }
    static string PartSummary(O row){
        if(row.B("missing"))return "比較音声が見つかりません";
        if(row.B("referenceSilent"))return "参照が無音";
        if(row.B("replaySilent"))return "演奏が無音";
        Func<string,string> metric=k=>row.V(k)==null?"—":row.N(k).ToString("0.00");
        return "音量差 "+metric("levelDb")+" dB　動き "+metric("envelopeCorrelation")+"　音色差 "+metric("timbreMeanDb")+" dB";
    }
    async void MeasureRebuild(){
        if(!CanSwitch()||requesting)return;
        Silence();editing=true;mainGrid.IsEnabled=false;BeginRequest("パートごとに比較中");
        O result=null;
        try{
            result=await RequestStep("rebuild-compare",new O("doc",Snapshot()),"分離した音声と比較中");
            GuardRequest();
        }catch(OperationCanceledException){result=null;Notify("比較を中止しました。");}
        catch(Exception ex){MessageBox.Show(this,ex.Message,"比較");}
        finally{editing=false;mainGrid.IsEnabled=true;EndRequest();}
        if(result!=null)RebuildMenu(result.A("parts"));
    }
    void RebuildMenu(){RebuildMenu(null);}
    void RebuildMenu(L measured){
        if(!CanSwitch()||requesting)return;
        var body=V();
        var w=Dialog("音声から再構築",body,685);
        if(doc.ContainsKey("rebuild")){
            var data=doc.D("rebuild");
            int total=doc.A("tracks").Rows.Where(t=>t.S("sourceRole")=="notes").Sum(t=>t.A("notes").Count);
            body.Children.Add(T(doc.S("title")+"　　"+total+" 音",14,Mint,true));
            body.Children.Add(P("上部の「編集ミックス」で、再構築した演奏と原曲・各分離パートを聴き比べます。書き出すのは楽器と音声クリップです。"));
            var notice=P("",Gold);
            body.Children.Add(notice);
            var parts=measured??data.D("comparison").A("parts");
            if(doc.A("references").Rows.Any(r=>r.ContainsKey("stemIndex"))){
                body.Children.Add(Row(T(measured==null?"前回の比較":"パートごとの比較",13,Mint,true),
                    Btn("いまの演奏を測る",()=>{w.Close();MeasureRebuild();},"声を除く各パートをソロで測定します。マスター処理の手前で比較します。",2)));
                foreach(var item in parts.Rows){
                    var reference=doc.A("references").Rows.FirstOrDefault(r=>r.I("stemIndex",-1)==item.I("stemIndex"));
                    var report=data.A("reports").Rows.FirstOrDefault(r=>r.I("stem",-1)==item.I("stemIndex"));
                    bool fitted=item.ContainsKey("fitted")?item.B("fitted"):report!=null&&
                        (report.ContainsKey("fitted")?report.B("fitted"):report.ContainsKey("volume")&&report.ContainsKey("trials"));
                    if(reference!=null)body.Children.Add(Row(T(reference.S("name")+(fitted?"  ※":""),12,fitted?Gold:Txt),T(PartSummary(item),12,Muted)));
                }
                body.Children.Add(P("※ は再構築時に同じ参照音で音量・EQ・強弱を調整したパートです。現在の演奏を測定しています。",Gold,12));
                body.Children.Add(P("目標　音量差 ±3 dB 以内　動きの一致 0.50 以上　平均音色差 8 dB 以内。声は測定対象外です。",Muted));
            }
            w.Loaded+=async(sender,args)=>{
                try{
                    double bytes=(await engine.Ask("rebuild-info",new O("doc",Snapshot()))).N("unused");
                    if(bytes>0)notice.Text=UnusedMedia(bytes);
                }catch(Exception){notice.Text="未使用の素材の大きさを確認できませんでした。";}
            };
            var table=V();
            foreach(var r in data.A("reports").Rows){
                string desc=r.S("part")+"　"+r.I("notes")+" 音（補完 "+r.I("supplement")+"）";
                table.Children.Add(Row(T(desc,12),T(config.D("voices").S(r.S("voice"),"未登録"),12,Muted)));
            }
            body.Children.Add(P("作成時の推定と楽器　　楽器名は候補です。個々の音は「音源」で比較できます。",Muted));
            body.Children.Add(table);body.Children.Add(Space(12));
            body.Children.Add(Btn("演奏とMIDIを書き出す",async()=>{w.Close();await PrintTakes();},"演奏をWAVとM4Aで保存",1));
            body.Children.Add(Rule());
        }
        var path=Field("");
        var title=Field("");
        var select=Btn("参照",()=>{
            var open=new OpenFileDialog{Title="元の音声を選ぶ",Filter="音声|*.m4a;*.wav;*.mp3;*.ogg;*.flac;*.aif;*.aiff"};
            if(open.ShowDialog(w)==true)path.Text=open.FileName;
        },null,3);
        body.Children.Add(T("新しいプロジェクトを作る",15,Txt,true));
        body.Children.Add(P("音声を6パートに分離します。楽器は譜面と音源で演奏し、声は音声クリップにします。元の曲は保持します。解析はこのPCの中で行います。"));
        body.Children.Add(FieldGroup("音声ファイル　　1秒 〜 10分",Row(null,select,path)));
        body.Children.Add(FieldGroup("曲名　　空欄ならファイル名から付けます",title));
        body.Children.Add(P("通常は数分かかります。歌や楽器の混ざり、音抜けや誤検出が残る場合があります。利用できる音声を選んでください。",Gold));
        var error=P("",Red);body.Children.Add(error);
        body.Children.Add(Row(Btn("閉じる",()=>w.Close()),Btn("分離・採譜を開始",async()=>{
            string src=path.Text.Trim().Trim('"');
            if(!File.Exists(src)||src.StartsWith(@"\\")||!Path.IsPathRooted(src)){error.Text="このPCの音声ファイルを選んでください。";return;}
            string name=title.Text.Trim();if(name=="")name=Path.GetFileNameWithoutExtension(src)+"　再構築";
            w.Close();await StartBuild(src,name);
        },null,1)));
        w.ShowDialog();
    }
    async Task StartBuild(string src,string name){
        if(!await LeaveProject())return;
        editing=true;mainGrid.IsEnabled=false;BeginRequest("音声を準備中");
        string tmp=null;
        try{
            if(new FileInfo(src).Length>550000000)throw new Exception("ファイルは550 MBまでです。");
            if(Path.GetExtension(src).ToLowerInvariant()==".m4a"){
                tmp=Path.Combine(Path.GetTempPath(),"Fugavia-"+Guid.NewGuid().ToString("N")+".wav");
                await ConvertAudio(src,tmp,false);src=tmp;
            }
            var p=await RequestStep("rebuild",new O("path",src,"title",name),"解析中");
            GuardRequest();ApplyFile(await engine.Ask("file-adopt",new O("doc",p)),true);Fit();Align();Tab("notes");
            Notify("再構築しました。上部の「編集ミックス」で原曲や分離したパートと比較できます。");
        }catch(OperationCanceledException){Notify("解析を中止しました。元のプロジェクトに戻りました。");}
        catch(Exception e){MessageBox.Show(this,e.Message,"音声から再構築",MessageBoxButton.OK,MessageBoxImage.Warning);}
        finally{
            editing=false;mainGrid.IsEnabled=true;EndRequest();
            if(tmp!=null&&File.Exists(tmp))File.Delete(tmp);
        }
    }
    async Task PrintTakes(){
        if(!CanSwitch()||requesting)return;
        Silence();editing=true;mainGrid.IsEnabled=false;BeginRequest("書き出し中");
        try{
            var panel=V();var copy=Snapshot();string folder="";
            foreach(string type in new[]{"instruments","midi"}){
                var p=copy.Copy();
                string suffix=type=="instruments"?"演奏":"譜面";
                string title=p.S("title");p["title"]=title.Substring(0,Math.Min(title.Length,48))+"_"+suffix;
                var args=new O("doc",p,"kind",type=="midi"?"mid":"wav");
                if(type!="midi"){
                    double duration=p.D("rebuild").N("duration");
                    args["region"]=new L(0,Math.Max(tempo.Beat(duration),tempo.End));
                }
                var result=await RequestStep("export",args,suffix+" を書き出し中");
                string dest=result.S("path");folder=Path.GetDirectoryName(dest);
                panel.Children.Add(P(Path.GetFileName(dest),Txt));
                if(type!="midi"){
                    UpdateRequest(suffix+" のM4Aを作成中");
                    await ConvertAudio(dest,Path.ChangeExtension(dest,".m4a"),true);
                    panel.Children.Add(P(Path.GetFileNameWithoutExtension(dest)+".m4a",Mint));
                }
            }
            panel.Children.Add(P(folder));Window w=Dialog("書き出しました",panel,640);
            panel.Children.Add(Row(Btn("保存先を開く",()=>CallQuiet("reveal",new O("id",doc.S("id"),"sub","exports"))),Btn("閉じる",()=>w.Close(),null,1)));
            w.ShowDialog();
        }catch(OperationCanceledException){Notify("書き出しを中止しました。作成済みのファイルは残ります。");}
        catch(Exception e){MessageBox.Show(this,e.Message,"書き出し");}
        finally{editing=false;mainGrid.IsEnabled=true;EndRequest();}
    }
}
}
