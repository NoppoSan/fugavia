---
name: fugavia-score
description: 楽譜を読み、音符や奏法を編集し、リズムを揃え、技法の検索結果を選択して聴く。
---

先に `fugavia-workflow` で接続と鍵を確認する。拍は四分音符を1とし、範囲は開始を含み終端を含まない。選択IDを使うかIDと範囲を明示する。長いパートは先に主題と節目を把握し、各節の前後を読み直す。

## 操作と確認

引数名の末尾の ? は公開仕様で省略可の印。条件付きの入力は説明に従う。JSON は1回分の引数例。T・R・C は対象・参照パート・クリップの実IDに、機材や位置は確認した値に置き換える。例の整数 version は必ず最新の版に替える。

### `get_notes(selection_id?, track?, start?, end?, page?)`

selection_id か、track と開始・終了拍を使う。併用しない。絞り込みなしは全曲。page は0から、同じ条件で nextPage の値を次の page に渡す。1ページ128音。

```json
{"track":"T","start":0,"end":8,"page":0}
```

nextPage がなくなるまで読み、版が変わったら取り直す。編集には結果の index を使い、ページ内の行番号で代用しない。

### `edit_notes(track, operations, version?)`

1パート、1～256操作、変更対象の音の端を含め1024拍以内。operations の op は add なら beat、duration、pitch が必要。delete は index、move は index と beat または pitch、resize は index と duration、velocity は index と velocity。update は同一 index の変更をまとめる。pitch は0～127、velocity は1～127、channel は0～15。演奏音源の add と update では articulation、delay（±500 ms）、intensity（0～5倍）も使える。

```json
{"track":"T","operations":[{"op":"update","index":0,"pitch":62,"velocity":88},{"op":"add","beat":8,"duration":0.75,"pitch":67,"velocity":80}],"version":3}
```

同じ index を重ねて操作しない。長い依頼は全体の設計を保ち節ごとに分け、毎回 get_notes で音高・時刻と新しい index を確認する。境界をまたぐ音も点検する。

### `apply_performance(track, start, end, step?, pitch?, velocity?, gate?, leap?, layer?, velocity_jitter?, timing_jitter?, seed?, version?)`

連打を追加する時は step と pitch を組にし、必要なら gate（音価比）と velocity を指定する。範囲内に収まる既存音だけを加工する時はこの4項目を省く。leap は交互、layer は同時に加える半音差。強弱幅 velocity_jitter と拍の揺れ timing_jitter は seed で再現できる。

```json
{"track":"T","start":0,"end":4,"step":0.25,"pitch":60,"gate":0.8,"velocity":78,"velocity_jitter":8,"timing_jitter":0.003,"seed":1,"version":3}
```

区間は最大1024拍、重ねる音を含め256操作以内に分ける。get_notes で密度と端のはみ出しを確認し、既存音に連打を二重追加しない。

### `quantize_notes(track, step, indices?, start?, end?, version)`

step は拍単位の格子。indices に変更する音番号を並べるか、start と end で発音位置を絞る。例は16分音符に合わせる。

```json
{"track":"T","step":0.25,"start":0,"end":4,"version":3}
```

get_notes で開始拍と拍の境界を検査する。既に合っていて変更がない場合は繰り返さない。

### `get_analysis(selection_id?, track?, start?, end?)`

対象は selection_id または track と拍の start、end。4096音以内で音域・密度・和音や技法を調べる。

```json
{"track":"T","start":0,"end":8}
```

大きすぎる時は分割する。気になる進行は get_notes で音高とリズムを確かめてから技法名を伝える。

### `set_analysis_scope(scope, track?, version)`

全パートを解析するなら scope=all、対象を絞るなら track とそのIDを使う。解析する範囲と編集する権限は別。

```json
{"scope":"track","track":"T","version":3}
```

studio_state の analysis と track を見る。検索で特定のパートに限定する場合は検索にも track を渡す。

### `search_techniques(scope?, query?, group?, offset?, track?)`

scope は whole か、区間選択済みの selection。必要に応じて query、分類 group、track で絞る。offset は0から40件ずつ進める。

```json
{"scope":"whole","query":"ゼクエンツ","offset":0}
```

該当項目の at と until を控える。空の結果なら無条件に技法を断定せず、範囲や語句を確認する。

### `listen_pattern(start, end, action, track?, version)`

検索結果の at を start、until を end に渡す。action は select で選択のみ、once で一度、loop で反復。track を付けると対象パートに移る。

```json
{"track":"T","start":0,"end":4,"action":"select","version":3}
```

studio_state の開始・終了拍と loop を確認する。試聴を終える時は停止し、必要なら元のループ設定に戻す。
