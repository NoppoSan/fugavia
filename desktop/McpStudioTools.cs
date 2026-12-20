using System;
using System.Linq;
using System.Collections.Generic;

namespace Fugavia {
// Closed catalog shared by tools/list and the dispatcher. No path, worker
// command name, credential, or plug-in binary is accepted from a caller.
static class StudioTools {
    public static readonly L Reads=new L(), Writes=new L();
    public static readonly Dictionary<string,O> Specs=new Dictionary<string,O>();
    public static readonly Dictionary<string,string> Roles=new Dictionary<string,string>();
    static StudioTools(){
        Add("studio_state","現在の版、選択・再生・ループ・各パートの役割、制作目的、許可済みの保存操作を確認。","","r");
        Add("search_techniques","全曲または選択区間で技法を検索。40件ずつ。返った at と until は listen_pattern の start と end に指定。","scope:whole|selection? query? group? offset:i? track?","r");
        Add("get_clips","パートの録音クリップ一覧。配置は拍、start と len とフェードは秒。素材パスは返さない。","track offset:i?","r");
        Add("get_edit_history","現在の曲の編集履歴。個別に取り消せる変更と移動可能な場所を確認。","","r");
        Add("match_timbre","録音を分析し倍音、候補音源、補正EQを取得。開始と終了は拍。","track start:n end:n drum:b?","r");
        Add("measure_rebuild","再構築した曲の録音と演奏をパート別に測定する。","","r");
        Add("set_brief","曲内の制作目的・維持する要素・避ける要素・進捗メモを更新。省略欄は保持。","purpose? keep? avoid? progress?","e");
        Add("set_title","曲名を変更する。ファイル名は保持。","title","e");
        Add("track_options","楽器、音色、パート名、色（#RRGGBB）、順序（1から）、再生方法、立体演奏、3帯域EQ、パンを一括反映。master はEQ用。","track name? color? order:i? instrument? mode:midi|linked|audio? expressive:b? eq:eq? pan:n?","e");
        Add("track_action","複製、ゲイン初期化、録音を重ねる、音声化、音高推定で新規パートを作成。overlay は source、infer は start/end 拍を指定。","track action:duplicate|reset_gain|overlay|freeze|infer source? start:n? end:n?","d");
        Add("edit_clip","録音クリップを編集。at は配置拍、offset は開始秒、length と fade_in/out は秒。split は beat 拍。","track clip action:set|split|duplicate|reverse|delete at:n? offset:n? length:n? gain:n? fade_in:n? fade_out:n? beat:n?","d");
        Add("edit_rack","FXを前後に移動、指定範囲だけ適用、全長に戻す、範囲付き追加。slot は0起点。track はパートIDまたは master。","track device action:earlier|later|region|whole|add_region slot:i? start:n? end:n?","e");
        Add("quantize_notes","拍の格子に合わせて発音時刻を変更。indices または開始と終了の拍を指定。","track step:n indices:ints? start:n? end:n?","e");
        Add("assign_instrument","音源を選んで使用。音声のみのパートならMIDIパートを新設。候補の補正値は eq に指定。","instrument track? eq:eq?","e");
        Add("select_track","トラックを選択。settings は現在の設定を取得。notes・mix・rack・clip は対応パネルを表示。","track panel:notes|mix|rack|clip|settings?","w");
        Add("set_scope","対象パートと区間。pick は edit と reference のID配列、それ以外は対象外。bars は first と last を1から両端含む。 fx_selection は選択範囲だけにFXを追加。","target:active|pick|all|master? span:range|whole|bars|notes? track? edit:ids? reference:ids? first:i? last:i? start:n? end:n? indices:ints? fx_selection:b?","w");
        Add("set_analysis_scope","技法の解析対象を変更。","scope:all|track track?","w");
        Add("listen_pattern","技法の該当区間を選択し、任意で一度またはループで聴く。開始と終了を拍で指定。","start:n end:n action:select|once|loop track?","w");
        Add("transport","再生、一時停止、再開、先頭、指定拍への移動、範囲ループ、メトロノーム。切替は enabled を指定。","action:play|pause|resume|home|seek|loop|metronome beat:n? enabled:b? start:n? end:n?","w");
        Add("audition_original","原案Aと現在Bを同じ位置で聴き比べる。beat で開始位置を指定。","side:original|current|stop beat:n?","w");
        Add("edit_history","元に戻す、やり直す、個別の履歴に移動・取消、原案・保存済み状態の復元。jump と revert は履歴IDを指定。","action:undo|redo|jump|revert|original|saved entry?","x");
        Add("cancel_process","Fugaviaのキャンセル対応処理を中止。操作中でも使用可。","","w");
        Add("preview_sound","元の録音、候補、画面鍵盤、リズムパッド、ピアノロールの試聴。元音は track/start/end、他は pitch と instrument または track を指定。","kind:source|tone|key|pad|piano track? instrument? pitch:i? eq:eq? start:n? end:n? velocity:i? duration:n?","w");
        Add("keep_midi_take","MIDIパネルで録音停止済みのテイクを新規パートに追加。","","x");
        Add("refresh_sounds","音源一覧を再読み込み。検索語と音源IDで候補の絞り込みや選択も可能。","query? instrument? offset:i?","w");
        Add("create_sound","許可した素材だけで作成。pack は画面で指定したフォルダを1回だけ取り込む。name は索引と同一。sampler は基準音 root、強弱 layers、打楽器 drum、ファイル名で推定 auto。harmonics は track と開始・終了拍。","kind:sampler|harmonics|pack name root:i? layers:i? auto:b? drum:b? track? start:n? end:n?","x");
        Add("save_song","画面で許可された上書き保存、別名保存、写しを保存。ファイルパス指定不可。","action:save|save_as|copy","x");
        Add("export_song","許可済みの出力先に全曲または範囲を書き出す。pair はWAV・M4A・MIDI。background=true で開始だけ行い、studio_state で進捗を読む。","format:wav|flac|mid|m4a|pair start:n? end:n? background:b?","w");
        Add("save_guide","画面記録を許可された時、手順を新規HTML、追記、PNGで保存。","format:html|append|png title? memo?","w");
    }
    static void Add(string name,string text,string names,string role){
        bool read=role=="r";
        var props=new O();var required=new L();
        foreach(string raw in (names+(read?"":" version:i")).Split(new[]{' '},StringSplitOptions.RemoveEmptyEntries)){
            var kv=raw.TrimEnd('?').Split(':');
            string field=kv[0],type=kv.Length==2?kv[1]:"s";
            O schema;
            switch(type){
                case "i":schema=new O("type","integer");break;
                case "n":schema=new O("type","number");break;
                case "b":schema=new O("type","boolean");break;
                case "s":schema=new O("type","string","maxLength",field=="memo"?1500:field=="progress"?700:field=="keep"||field=="avoid"?320:field=="purpose"?260:128);break;
                case "ids":case "ints":case "eq":
                    schema=new O("type","array","minItems",type=="eq"?3:0,"maxItems",type=="ids"?128:type=="eq"?3:4096,
                        "items",type=="ids"?new O("type","string","maxLength",128):new O("type",type=="eq"?"number":"integer"));break;
                default:schema=new O("type","string","enum",new L(type.Split('|').Cast<object>().ToArray()));break;
            }
            props[field]=schema;if(!raw.EndsWith("?"))required.Add(field);
        }
        var spec=new O("type","object","properties",props,"required",required,"additionalProperties",false);
        Specs.Add(name,spec);Roles.Add(name,role);
        (read?Reads:Writes).Add(new O("name",name,"description",text,"inputSchema",spec,
            "annotations",new O("readOnlyHint",read,"destructiveHint",role=="d"||role=="x","openWorldHint",false)));
    }
}
}
