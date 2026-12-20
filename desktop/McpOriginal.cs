using System;
using System.Threading.Tasks;
using System.Windows;
using System.Windows.Controls;

namespace Fugavia {
partial class Studio {
    async Task<O> ReadOriginal(){
        int project=generation;
        var result=await engine.Ask("mcp-original",new O("doc",new O("id",doc["id"]),"action","load"));
        return project==generation?result.V("original") as O:null;
    }
    async Task<bool> ReturnToOriginal(){
        var original=await ReadOriginal();
        if(original==null)return false;
        Silence();Remember();
        // Keep the current optimistic concurrency token, not the old file's revision.
        original["rev"]=doc["rev"];
        if(doc.ContainsKey("updated"))original["updated"]=doc["updated"];
        doc=original;chosen.Clear();clipid="";
        Finish();
        if(songPath!=""){changed=false;UpdateFileTitle();}
        Align();ShowTrack();return true;
    }
    void OriginalNotice(string message){
        MessageBox.Show(mcpWindow??(Window)this,message,"Fugavia",MessageBoxButton.OK,MessageBoxImage.Information);
    }
    bool AskOriginal(string message){
        return MessageBox.Show(mcpWindow??(Window)this,message,"Fugavia",MessageBoxButton.YesNo,MessageBoxImage.Question,
                               MessageBoxResult.No)==MessageBoxResult.Yes;
    }
    bool BeginOriginal(){
        if(McpBusy()||mcpWriting){OriginalNotice("録音、比較、編集中の操作が終了してからお試しください。");return false;}
        mcpComparing=true;return true;
    }
    async void RestoreOriginal(){
        if(!BeginOriginal())return;
        try{
            if(!AskOriginal("原案に戻しますか？ 今の演奏には Ctrl＋Z で戻せます。"))return;
            if(!await ReturnToOriginal())OriginalNotice("まだ原案はありません。");
            else Notify("原案に戻しました。Ctrl＋Z で直前の状態に戻せます。");
        }catch{OriginalNotice("原案を復元できません。");}
        finally{mcpComparing=false;}
    }
    async void OriginalPanel(){
        if(!BeginOriginal())return;
        try{
            var old=await ReadOriginal();
            if(old==null){OriginalNotice("まだ原案はありません。最初のエージェント編集時に作成します。");return;}
            Silence();
            bool paired=Json.Print(doc["tempo"])==Json.Print(old["tempo"])&&Json.Print(doc["meter"])==Json.Print(old["meter"]);
            double start=Selected?a:cur;
            var first=Btn("A   原案",null,null,3);var second=Btn("B   現在",null,null,3);
            var state=P("同じ位置から試聴できます。",Mint);
            var panel=V(P(paired?"再生中に切り替えると同じ位置で聴き比べられます。":
                "テンポか拍子が異なるため、切り替え時に同じ拍から再生し直します。"),
                H(first,Gap(),second,Gap(),Btn("停止",Silence,null,3)),state);
            var win=Dialog("原案と現在",panel,455);win.Owner=mcpWindow??(Window)this;
            Func<bool,Task> audition=async useOld=>{
                try{
                    StyleBtn(first,useOld?2:3);StyleBtn(second,useOld?3:2);
                    state.Text=useOld?"原案":"現在";
                    if(playing&&paired){
                        await engine.Ask("compare",new O("serial",serial,"side",useOld));return;
                    }
                    double at=playing?cur:start;
                    Silence();
                    var side=paired||!useOld?doc:old;
                    mcpAudibleTempo=new Tempo(side);mcpRangePlay=true;
                    cur=anchor=at;StartTransport();
                    var request=new O("serial",serial,"doc",side.Copy(),"at",at,"a",0,"b",0,"loop",false,"reference",-1);
                    if(paired){request["proposal"]=old.Copy();request["side"]=useOld;}
                    await engine.Ask("play",request);
                }catch{Silence();state.Text="試聴できません。機材と音声素材を確認してください。";}
            };
            first.Click+=async delegate{await audition(true);};
            second.Click+=async delegate{await audition(false);};
            win.ShowDialog();Silence();
        }catch{OriginalNotice("原案を読み込めません。");}
        finally{mcpComparing=false;}
    }
}
}
