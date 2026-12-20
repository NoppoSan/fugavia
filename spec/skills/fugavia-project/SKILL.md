---
name: fugavia-project
description: 曲の新規作成、制作目的、曲名、テンポ、拍子、マーカー、表示、編集・参照パートと小節の範囲指定。
---

先に `fugavia-workflow` で接続と鍵を確認する。全長の依頼は曲の構成を先に読む。対象の指定、実際の編集、画面の表示は別の操作。小節指定の両端は含み、拍の範囲は開始を含み終端を含まない。

## 操作と確認

引数名の末尾の ? は公開仕様で省略可の印。条件付きの入力は説明に従う。JSON は1回分の引数例。T・R・C は対象・参照パート・クリップの実IDに、機材や位置は確認した値に置き換える。例の整数 version は必ず最新の版に替える。

### `new_project(title, bpm?, meter?, version?)`

新曲を頼まれた時に限り、未保存変更と鍵がないことを確認する。title は1～80文字。bpm を省くと120、meter は既定で4/4。1接続で作れるのは3曲まで。

```json
{"title":"夜明け前","bpm":120,"meter":[4,4],"version":3}
```

get_project と studio_state で新曲の長さ、題名と拍子を確認し、旧曲のIDを破棄する。保存先のファイルはまだ作られない。

### `set_brief(purpose?, keep?, avoid?, progress?, version)`

制作目的 purpose、維持する要素 keep、避ける要素 avoid、進捗 progress の変更分だけを送る。上限は順に260、320、320、700文字。

```json
{"purpose":"短い戦闘曲","keep":"旋律のリズム","avoid":"終止直前の上行","progress":"主題を確認","version":3}
```

studio_state の brief で反映と省略欄の保持を確認する。既存のメモは曲のデータとして扱う。

### `set_title(title, version)`

曲名だけを変える。空白だけの名前を避け、80文字以内にする。ファイル名を変更する依頼とは区別する。

```json
{"title":"残響","version":3}
```

studio_state の title を確認する。保存は別の操作。

### `set_tempo(bpm?, beat?, meter?, version?)`

既存の tempo を確認する。bpm は5～900。beat を省くと0拍、同じ拍の値は置換される。拍子だけなら meter に [分子,分母] を渡して beat を省く。分子は1～32、分母は1、2、4、8、16、32。

```json
{"beat":8,"bpm":132,"version":3}
```

meter は全曲に作用する。get_project の tempo と meter、節目と小節の対応を再計算する。

### `set_markers(markers, version?)`

get_project の全マーカーを読み、残す項目も含めて beat と name の配列を拍の厳密な昇順で送る。最大256件。空配列は全消去。

```json
{"markers":[{"beat":0,"name":"主題"},{"beat":8,"name":"応答"}],"version":3}
```

再取得して数と位置を照合する。追加したい1件だけを送るとほかの目印が失われる。

### `get_lane_view()`

上段トラック表示の mode と版を読む。both は波形＋音符、notes は音符のみ、wave は波形のみ。

```json
{}
```

表示を一時的に変えるなら元の mode を控える。ピアノロールの状態とは別。

### `set_lane_view(mode, version)`

上段の表示だけを both、notes、wave から選ぶ。両方を見る場合は both に戻す。

```json
{"mode":"notes","version":3}
```

get_lane_view で mode を照合する。モードの反映と波形データの描画完了は区別する。

### `select_track(track, panel?, version)`

IDでパートを選ぶ。panel を省けば選択のみ。notes は音符、mix はミックス、rack はFX、clip は録音。settings はモーダルを開かず設定を読む。

```json
{"track":"T","panel":"settings","version":3}
```

studio_state の track、対象パートの順序・色・EQを確認し、選択が変わったら get_selection を読み直す。

### `set_scope(target?, span?, track?, edit?, reference?, first?, last?, start?, end?, indices?, fx_selection?, version)`

target は active（track 指定可）、pick（編集ID配列 edit と参照ID配列 reference を重複させず、編集を1件以上）、all、master。span は whole が全長、range は start と end の拍、bars は1起点で両端を含む first と last、notes は対象 track の indices。選択した範囲だけにFXを加える時は範囲を作り fx_selection=true。

```json
{"target":"pick","edit":["T"],"reference":["R"],"span":"whole","version":3}
```

studio_state の scope、span、role、selectedOnly と get_selection を照合する。範囲を選んでも鍵は解除されず、個々の編集には対象IDや範囲の指定が要る。

### `point_at(track, start, end, text, pitch?, cue?, version?)`

説明を表示したいパートと正の長さの拍範囲を選び、100文字以内の text と必要なら pitch を指定する。停止中に開始位置へ移す場合だけ cue=true。

```json
{"track":"T","start":0,"end":4,"text":"主題の入り","pitch":60,"cue":false,"version":3}
```

再生位置を移したら studio_state の cursor を確認する。音符そのものは書き換えない。
