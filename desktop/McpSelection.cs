using System;
using System.Collections.Generic;
using System.Linq;
using System.Windows;
using System.Windows.Controls;

namespace Fugavia {
partial class Studio {
    // Selection metadata is session state. It is never added to the project or undo history.
    readonly L mcpPinned=new L();
    bool mcpLive=true;
    int mcpGeneration=-1,mcpTick=-1;
    long mcpVersion;
    string mcpSignature,mcpEpoch;
    O mcpBox;
    L mcpGroups=new L();
    static O McpGroup(string name,string color,string kind,IEnumerable<string> ids,double from,double until,bool locked){
        return new O("name",name,"color",color,"kind",kind,"tracks",new L(ids.Cast<object>().ToArray()),
                     "start",from,"end",until,"locked",locked);
    }
    L CurrentGroups(){
        var list=new L();
        string kind=SpanKind;
        if(kind=="range"&&mcpBox!=null&&mcpBox.A("tracks").S(0)==tid)kind="pitch";
        if(kind=="notes"||(kind=="range"&&chosen.Count>0)){
            if(Track==null||chosen.Count==0||(kind=="range"&&!Selected))return list;
            if(targetIndex==1&&!editableIds.Contains(tid)&&!referenceIds.Contains(tid))return list;
            var ns=Track.A("notes");
            var ix=new L();
            for(int i=0;i<ns.Count;i++)if(chosen.Contains((L)ns[i]))ix.Add(i);
            if(ix.Count!=chosen.Count)return list;
            var notesGroup=McpGroup("選択した音符",Palette[0],"notes",new[]{tid},
                kind=="range"?a:chosen.Min(n=>n.N(0)),kind=="range"?b:chosen.Max(n=>n.N(0)+n.N(1)),
                false);
            notesGroup["indices"]=ix;list.Add(notesGroup);return list;
        }
        if(kind=="range"&&!Selected)return list;
        double leftBeat=kind=="whole"?0:kind=="bars"?(firstBar-1)*tempo.Bar:a;
        double rightBeat=kind=="whole"?tempo.End:kind=="bars"?lastBar*tempo.Bar:b;
        if(kind=="pitch"){
            // The editor snaps a and b to whole notes after dragging. Preserve the
            // original rectangle, even for an empty box or a multi-track target.
            leftBeat=mcpBox.N("start");rightBeat=mcpBox.N("end");
            if(leftBeat>=rightBeat)return list;
        }
        if(targetIndex==3){
            list.Add(McpGroup("マスター",Palette[0],"master",new string[0],leftBeat,rightBeat,false));return list;
        }
        foreach(bool secondary in new[]{false,true}){
            if(secondary&&targetIndex!=1)continue;
            var tracks=secondary?doc.A("tracks").Rows.Where(t=>referenceIds.Contains(t.S("id"))).ToList():EditRows();
            if(tracks.Count==0)continue;
            var g=McpGroup(secondary?"追加パート":TargetDescription(),Palette[secondary?1:0],kind,tracks.Select(t=>t.S("id")),leftBeat,rightBeat,false);
            if(kind=="bars"){g["first"]=firstBar;g["last"]=lastBar;}
            if(kind=="pitch")g["pitch"]=mcpBox.A("pitch");
            list.Add(g);
        }
        return list;
    }
    void McpSync(){
        if(doc==null||tempo==null||loading||drag!="")return;
        if(mcpGeneration!=generation){
            mcpGeneration=generation;mcpLive=true;mcpPinned.Clear();mcpLog.Clear();
        }
        if(mcpTick!=revTick){
            // In particular, old note indices can never silently move to different notes.
            foreach(var g in mcpPinned.Rows.Where(x=>x.ContainsKey("indices")||x.ContainsKey("gear")))g["stale"]=true;
            mcpBox=null;mcpTick=revTick;
        }
        var groups=new L();groups.AddRange(mcpPinned);
        if(mcpLive)groups.AddRange(CurrentGroups());
        var signature=Json.Print(new L(generation,revTick,scopeRevision,tid,clipid,a,b,mcpLive,groups));
        if(mcpSignature==signature)return;
        mcpSignature=signature;mcpGroups=groups;
        mcpEpoch=Guid.NewGuid().ToString("N");mcpVersion++;
        if(mcpHost!=null)mcpHost.Changed();
        if(timeline!=null)Invalidate();
    }
    static string McpRange(O group){
        string result=group.S("name")+"  ·  "+group.A("tracks").Count+" 本";
        if(group.S("kind")=="gear")return result+"  "+group.D("gear").S("device")+"  "+group.D("gear").S("param");
        result+="  "+Num(group.N("start"))+" – "+Num(group.N("end"))+" 拍";
        if(group.ContainsKey("pitch"))result+="  "+Pitch(group.A("pitch").I(0))+" – "+Pitch(group.A("pitch").I(1));
        if(group.ContainsKey("notes"))result+="  "+group.I("notes")+" 音";
        if(group.ContainsKey("marker"))result+="  "+group.S("marker");
        return result;
    }
    List<O> GearOptions(){
        var options=new List<O>();
        Action<O,int,bool> add=(slot,index,master)=>{
            string key=index<0?slot.S("voice"):slot.S("device");
            if(key=="")return;
            string label=(master?"マスター  ":"")+(index<0?"音源  ":"FX "+(index+1)+"  ");
            var meta=config.D("devices").D(key);
            var gear=new O("device",key,"master",master,"slot",index,"label",label+meta.S("name",key));
            options.Add(gear);
            foreach(O p in meta.A("params").Rows){
                var item=gear.Copy();string id=p.S("id");
                item["label"]=item.S("label")+"  /  "+p.S("name",id);item["param"]=id;
                item["value"]=slot.D(index<0?"voiceParams":"params").N(id,p.N("initial"));
                options.Add(item);
            }
        };
        if(Track!=null)add(Track,-1,false);
        foreach(var row in new[]{Track,doc})if(row!=null){
            int ix=0;foreach(var fx in row.A("fx").Rows)add(fx,ix++,row==doc);
        }
        return options;
    }
    void PinMcpGroup(){
        McpSync();
        var now=CurrentGroups();
        var markers=doc.A("markers").Lines.OrderBy(m=>m.N(0)).ToList();
        var gear=GearOptions();
        var name=Field("選択 "+(mcpPinned.Count+1),202);
        var key=Combo(new[]{"鍵なし","範囲外を禁止"},0,125);
        var color=Combo(new[]{"青緑","青","藤","橙","水色","緑","薄紫","灰青"},mcpPinned.Count%Palette.Length,94);
        var kind=Combo(new[]{"画面の選択を固定","音域と拍の範囲","区間の名前","録音クリップの波形","音源・FX・つまみ"},0);
        var first=Field(Num(Selected?a:0),91);var last=Field(Num(Selected?b:tempo.End),91);
        var low=Field("0",75);var high=Field("127",75);
        var marker=Combo(markers.Select(m=>m.S(1)+"  ·  "+Num(m.N(0))+" 拍から"),0);
        var device=Combo(gear.Select(o=>o.S("label")),0);
        var current=Track;
        var clip=Clip;
        var times=H(FieldGroup("開始拍  (0 起点)",first),Gap(),FieldGroup("終了拍",last));
        var pitch=H(FieldGroup("低音  (MIDI)",low),Gap(),FieldGroup("高音",high));
        var details=V();
        Action rebuild=()=>{
            details.Children.Clear();
            int i=kind.SelectedIndex;
            if(i==0){
                details.Children.Add(P(now.Count==0?"パートと範囲を選択してください。":String.Join("\n",now.Rows.Select(McpRange))));
            }else if(i==1||i==3){
                details.Children.Add(P(i==1?"現在のパートの音域を指定します。":"選択したクリップ内で指定した時間だけを測定できます。"));
                details.Children.Add(times);if(i==1)details.Children.Add(pitch);
            }else details.Children.Add(i==2?marker:device);
        };
        kind.SelectionChanged+=delegate{rebuild();};rebuild();
        var body=V(H(FieldGroup("名前",name),Gap(),FieldGroup("編集の制限",key),Gap(),FieldGroup("色",color)),
            Space(),FieldGroup("種類",kind),Space(),details,
            P("固定すると画面への追従はオフになります。鍵を掛けると、その組の外への編集を禁止します。"));
        Form("選択を追加",body,"追加",()=>{
            string title=name.Text.Trim();int i=kind.SelectedIndex;
            if(title.Length==0||title.Length>48)throw new Exception("名前を 1 ～ 48 文字で入力してください。");
            var rows=new L();string hex=Palette[color.SelectedIndex];bool locked=key.SelectedIndex==1;
            if(i==0){
                foreach(var original in now.Rows){
                    var copy=original.Copy();copy["name"]=title+(now.Count>1?" · "+original.S("name"):"");
                    copy["color"]=hex;copy["locked"]=locked;rows.Add(copy);
                }
            }else if(i==4&&device.SelectedIndex>=0){
                var item=gear[device.SelectedIndex];
                var g=McpGroup(title,hex,"gear",item.B("master")?new string[0]:new[]{tid},0,0,locked);
                g["gear"]=item;rows.Add(g);
            }else if(i==2&&marker.SelectedIndex>=0){
                int m=marker.SelectedIndex;double from=markers[m].N(0);
                double to=m+1==markers.Count?tempo.End:markers[m+1].N(0);
                if(to<=from||targetIndex==3)throw new Exception("対象のパートと長さのある区間を指定してください。");
                var g=McpGroup(title,hex,"marker",EditRows().Select(t=>t.S("id")),from,to,locked);
                g["marker"]=markers[m].S(1);if(g.A("tracks").Count>0)rows.Add(g);
            }else if(current!=null&&(i==1||i==3)){
                double from=Number(first.Text,0,1000000),to=Number(last.Text,from,1000000);
                var g=McpGroup(title,hex,i==1?"pitch":"wave",new[]{tid},from,to,locked);
                if(i==1){
                    double lo=Number(low.Text,0,127),hi=Number(high.Text,lo,127);
                    if(lo%1!=0||hi%1!=0)throw new Exception("音高は 0 ～ 127 の整数で指定してください。");
                    g["pitch"]=new L((int)lo,(int)hi);
                }else{
                    if(clip==null)throw new Exception("タイムラインで録音クリップを選択してください。");
                    g["clip"]=clip.S("id");
                    g["start"]=Math.Max(clip.N("at"),from);g["end"]=Math.Min(to,tempo.Beat(tempo.Sec(clip.N("at"))+clip.N("len")));
                }
                if(g.N("end")>g.N("start"))rows.Add(g);
            }
            if(rows.Count==0)throw new Exception("対象と範囲を確認してください。");
            if(rows.Count+mcpPinned.Count>16)throw new Exception("固定できるのは 16 組までです。");
            mcpLive=false;mcpPinned.AddRange(rows);McpSync();
        },555);
    }
}
}
