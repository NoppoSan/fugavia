---
name: fugavia-session
description: 再生位置、ループ、原案との試聴、編集履歴と取り消し、曲の保存、音声出力、手順記録と処理中止。
---

先に `fugavia-workflow` で接続と鍵を確認する。再生、試聴、取り消し、保存は別の依頼として扱う。操作前に studio_state で再生中の処理と permissions を確認する。素材・出力先は利用者が画面で指定する。エージェントはパスを渡さない。

## 操作と確認

引数名の末尾の ? は公開仕様で省略可の印。条件付きの入力は説明に従う。JSON は1回分の引数例。T・R・C は対象・参照パート・クリップの実IDに、機材や位置は確認した値に置き換える。例の整数 version は必ず最新の版に替える。

### `play(from, to, version?)`

聴かせる区間の開始拍 from と終了拍 to を指定する。開始は曲内、長さは0秒より長く600秒以内。再生を依頼された範囲に限定する。

```json
{"from":0,"to":4,"version":3}
```

studio_state の playing、preparing、cursor を確認する。再生要求の成功と聴感評価は区別する。

### `stop(version?)`

試聴を終える時、または利用者から停止依頼があった時に使う。書き出しの中止は cancel_process を使う。

```json
{"version":3}
```

studio_state で再生と準備が止まったか確かめる。

### `transport(action, beat?, enabled?, start?, end?, version)`

action は play で再生、pause で一時停止、resume で再開、home で先頭、seek で指定 beat に移動。loop は enabled と必要なら start、end 拍、metronome は enabled で切り替える。

```json
{"action":"seek","beat":2,"version":3}
```

studio_state の cursor、playing、loop、metronome を読む。ループやクリックの一時変更は試聴後に戻す。

### `audition_original(side, beat?, version)`

原案があることを確認し、side は original が原案、current が現在、stop が停止。頭を揃えて聴き直す時は同じ beat で開始する。テンポと拍子が同じで再生中に切り替える時は beat を省く。

```json
{"side":"original","beat":0,"version":3}
```

同じ区間を順に提示する。試聴の切替で履歴の復元や採用を行わない。

### `get_edit_history()`

entries の entry、description、対象、reversible と undo・redo の件数を読む。名称だけで対象を決めず、位置とパートも照合する。

```json
{}
```

個別取消は reversible の項目を候補にする。直前の状態、原案、保存済み状態を区別する。

### `undo_last(version?)`

この接続で行った直前の編集を一度だけ取り消す。別接続の操作や手動変更、選択変更、版の不一致があれば適用しない。

```json
{"version":3}
```

undone と現在の値を確認する。拒否時に別の履歴操作へ勝手に切り替えない。

### `edit_history(action, entry?, version)`

履歴で対象を確認する。undo と redo は1段階、jump は entry の場所へ移動、revert は entry の修正を個別取消。original は原案、saved は保存済みの状態へ復元する。復元は本人が依頼した範囲でのみ行い、鍵がある時や後続変更と競合する時は止める。

```json
{"action":"undo","version":3}
```

復元後に get_project と履歴を再取得する。jump は表示位置の移動だけ。

### `prepare_review(sections, version)`

原案と未使用の試聴先がある時に、sections に start と end の拍の組を1～8区間渡す。各区間0.2～30秒、原案と現在のそれぞれで合計60秒以内。

```json
{"sections":[{"start":0,"end":4}],"version":3}
```

試聴用の写しと比較の生成結果を確認し、変換失敗はそのまま伝える。元の曲への上書きや採用は行わない。

### `save_song(action, version)`

曲ファイルと保存依頼を確認する。copy は現在の保存先を維持して写しを作る。save_as は新しい保存先に切替。どちらも未使用の permissions.draft が必要。既存ファイルの save は permissions.save が必要。未保存の新曲には先に新規保存先が要る。

```json
{"action":"copy","version":3}
```

saved、copy、file、warnings と changed を確認する。写し作成は元ファイルの保存ではなく、保存先変更時に上書き許可は引き継がれない。

### `export_song(format, start?, end?, background?, version)`

permissions.export を確認し、format に wav、flac、mid、m4a または pair（WAV、M4A、MIDIの一式）を指定。全曲は範囲を省き、区間なら start と end の両方を拍で指定する。未使用の出力名が必要。

```json
{"format":"wav","start":0,"end":4,"background":true,"version":3}
```

background=true は開始だけ。接続を維持し studio_state の同じ job.id を確認する。state が running の間は待ち、completed、failed、cancelled を区別する。

### `cancel_process(version)`

利用者から中止を頼まれたら studio_state で実行中の対象を確認する。中止できる処理だけが対象。非同期書き出しには開始した接続を維持する。

```json
{"version":3}
```

cancelling は中止要求の受理。processing が終了したか、書き出しなら job.state がどうなったかまで確認する。

### `save_guide(format, title?, memo?, version)`

画面記録を本人が許可し、permissions.guide が true で出力先も指定済みの時だけ使う。format は html で新規、append で直前の同じ曲の未変更の手順書へ追記、png で画像。title と memo に操作と確認点を書く。

```json
{"format":"html","title":"音符を確認する","memo":"対象のパートを選び、先頭の音を確認します。","version":3}
```

画面に個人情報が含まれないか確認し、保存結果を読む。画面のないファイル接続では使えない。
