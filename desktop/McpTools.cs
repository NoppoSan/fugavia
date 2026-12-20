using System;
using System.IO;
using System.Linq;
using System.Text;

namespace Fugavia {
// All wire names are defined here or in the read-only list. No desktop route names are forwarded.
static class McpTools {
    public const string AnchorUri="fugavia://anchor";
    public static readonly O Anchor=LoadAnchor();
    static O LoadAnchor(){
        try{
            var history=Json.Parse(File.ReadAllText(Path.Combine(AppDomain.CurrentDomain.BaseDirectory,
                "spec","anchor.json"),Encoding.UTF8)).A("history");
            var rule=history.D(history.Count-1);
            var recite=new L(rule.S("goal"));recite.AddRange(rule.A("acceptance"));
            if(String.IsNullOrWhiteSpace(rule.S("version"))||recite.Count<2||
               recite.Any(v=>String.IsNullOrWhiteSpace(v as string)))return null;
            return new O("version",rule.S("version"),"goal",rule.S("goal"),"acceptance",rule.A("acceptance"),"recite",recite);
        }catch{return null;}
    }
    public static bool Confirm(O args){
        return Anchor!=null&&args.Count==2&&args.V("version") is string&&args.S("version")==Anchor.S("version")&&
            args.A("recite").SequenceEqual(Anchor.A("recite"));
    }
    static O Type(string type){return new O("type",type);}
    static O Schema(string key){
        switch(key){
            case "mode":return new O("type","string","enum",new L("both","wave","notes"));
            case "reference":case "leap":case "layer":case "seed":case "velocity_jitter":case "version":case "slot":case "index":case "pitch":case "velocity":case "channel":return Type("integer");
            case "intensity":case "delay":case "gain":case "seconds":case "hz":case "gate":case "step":case "timing_jitter":case "start":case "end":case "from":case "to":case "duration":case "beat":case "value":
            case "volume":case "pan":case "bpm":return Type("number");
            case "curve":return new O("type","array","maxItems",512,"items",Fields("beat gain"));
            case "solo":case "cue":case "mute":return Type("boolean");
            case "meter":return new O("type","array","minItems",2,"maxItems",2,"items",Type("integer"));
            case "op":return new O("type","string","enum",new L("add","delete","update","move","resize","velocity"));
            case "sections":return new O("type","array","minItems",1,"maxItems",8,"items",Fields("start end"));
            case "operations":case "markers":
                return new O("type","array","maxItems",256,"items",key=="markers"?Fields("beat name"):
                    Fields("op index? beat? duration? pitch? velocity? channel? articulation? delay? intensity?"));
            default:return new O("type","string","maxLength",128);
        }
    }
    static O Fields(string fields){
        var props=new O();var required=new L();
        foreach(var field in fields.Split(new[]{' '},StringSplitOptions.RemoveEmptyEntries)){
            string k=field.TrimEnd('?');
            props[k]=Schema(k);if(k==field)required.Add(k);
        }
        return new O("type","object","properties",props,"required",required,"additionalProperties",false);
    }
    static O Tool(string name,string description,string fields){
        var schema=Fields(fields+" version?");
        if(name=="subtract_stem"||name=="shape_resonance"||name=="prepare_review"||name=="set_lane_view")schema.A("required").Add("version");
        if(name=="confirm_anchor"){
            schema["properties"]=new O("version",Type("string"),"recite",new O("type","array","items",Type("string")));
            schema["required"]=new L("version","recite");
        }
        bool destructive=name=="subtract_stem"||name=="shape_resonance"||name.StartsWith("remove_")||name=="edit_notes"||name=="apply_performance"||name=="undo_last"||name=="set_markers";
        return new O("name",name,"description",description,"inputSchema",schema,
            "annotations",new O("readOnlyHint",false,"destructiveHint",destructive,"openWorldHint",false));
    }
    public static readonly L Actions=new L(
        Tool("set_lane_view","上段のトラック表示だけを変更。both=波形＋音符、wave=波形のみ、notes=音符のみ。曲とピアノロールは変更しない。","mode"),
        Tool("confirm_anchor","仕様の version と recite 配列を順番どおりに返す。復唱が一致するまで操作不可。",""),
        Tool("subtract_stem","単独音の位相を反転し合奏から除く。単独音は画面で許可した素材か part ID。beat は開始拍、gain は補正 dB、reference は比較音源の番号。","track beat gain? reference? part?"),
        Tool("shape_resonance","許可した単打素材を共鳴音源に使う。seconds は素材中の開始秒、hz は基準の周波数。音高と長さはMIDIから。","track seconds hz"),
        Tool("prepare_review","指定区間の原案と現在を聴き比べる。利用者がこの画面で出力先を指定した場合だけ、新しい試聴用の写しを作成。保存や上書きはしない。","sections"),
        Tool("undo_last","この接続の直前の編集を一度だけ取り消す。版・選択が変わった場合は不可。",""),
        Tool("apply_performance","範囲内の既存音に奏法を適用。step(拍)とpitchを指定すると連打を追加。gateは音価比、leapは交互跳躍、layerは同時重ねの半音数。揺らぎは強さと拍の最大幅。最大256操作。","track start end step? pitch? velocity? gate? leap? layer? velocity_jitter? timing_jitter? seed?"),
        Tool("edit_notes","最大256操作。op は add（beat, duration, pitch）、delete（index）、update、move、resize、velocity。演奏音源の add と update は articulation（lead, legato, hit, marc, trem, pad, open, mute, ah 等。歌声は la 等の音節）、delay（ms）、intensity（倍率）を指定可能。index は呼び出し前の get_notes の値。","track operations"),
        Tool("add_track","登録済みの instrument ID で新しい MIDI パートを追加。音量は dB、定位は -1〜1。","name instrument volume? pan? mute?"),
        Tool("remove_track","ID を指定してパートを削除。","track"),
        Tool("set_track","パートの名前、音源、定位、ミュート、ソロ。master またはパートの volume（dB）と curve（beat, gain の昇順の自動フェーダー全点、空配列で解除）を変更。","track name? instrument? volume? pan? mute? solo? curve?"),
        Tool("set_device_param","track はパート ID または master。slot は音源 -1、FX は0から。device と param は登録済みの ID。FX は param=bypass で 1 無効、0 有効。","track device slot param value"),
        Tool("add_effect","登録済みエフェクトをパートまたは master に追加。","track device"),
        Tool("remove_effect","パートまたは master の slot と device が一致する FX を外す。","track device slot"),
        Tool("set_tempo","拍 beat（既定0）に bpm を指定。meter は全体の拍子 [分子,分母]。","bpm? beat? meter?"),
        Tool("set_markers","全マーカーを拍の昇順に置換。各要素は beat, name。","markers"),
        Tool("new_project","未保存の変更がない時だけ、無題の曲を開始する。ファイルは作らない。","title bpm? meter?"),
        Tool("play","from 拍から to 拍まで利用者に再生。","from to"),
        Tool("stop","再生を止める。",""),
        Tool("point_at","パートの start〜end 拍を画面に示し、短い説明を表示。cue=true なら開始拍へ移動（停止中のみ）。","track start end text pitch? cue?"));
    public static L List(L reads,bool live){
        var list=new L();list.AddRange(reads);
        list.AddRange(StudioTools.Reads);
        list.AddRange(StudioTools.Writes);
        foreach(O action in Actions.Rows)list.Add(action);
        return list;
    }
}
}
