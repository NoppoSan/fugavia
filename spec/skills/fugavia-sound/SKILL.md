---
name: fugavia-sound
description: 音源の検索、音色の照合、試聴と割り当て、許可済み素材でのサンプラー・共鳴音源の作成。
---

先に `fugavia-workflow` で接続と鍵を確認する。録音を参照する場合も、聴き比べ、音色の分析、音源の登録を区別する。試聴後に割り当て、音符のあるパートで結果を確認する。外部機材や素材への許可を拡張しない。

## 操作と確認

引数名の末尾の ? は公開仕様で省略可の印。条件付きの入力は説明に従う。JSON は1回分の引数例。T・R・C は対象・参照パート・クリップの実IDに、機材や位置は確認した値に置き換える。例の整数 version は必ず最新の版に替える。

### `list_instruments()`

音源IDと設定範囲が必要な時に devices の id、name、params を読む。名前からIDを推測しない。絞り込みだけなら refresh_sounds を使う。

```json
{}
```

目的の音源と調整可能な param、最小・最大値を確認する。未登録の音色への置換は本人に伝える。

### `refresh_sounds(query?, instrument?, offset?, version)`

音源の追加後に再読込する。query は名前かIDの一部、offset は0から80件ずつ。絞り込み結果にある instrument ID を渡すと試聴向けの pitch を得られる。

```json
{"query":"pno","offset":0,"version":3}
```

items と total を確認する。候補の選択だけでパートへの割り当てが完了したとみなさない。

### `match_timbre(track, start, end, drum?)`

録音があるパートで目的の音を聴き取れる短い start～end 拍を選ぶ。打楽器は drum=true。省略時はパート設定を使う。

```json
{"track":"T","start":0,"end":2,"drum":false}
```

候補の音源と補正EQを控え、preview_sound で元録音と候補を比較する。素材がない場合は無理に候補を決めない。

### `preview_sound(kind, track?, instrument?, pitch?, eq?, start?, end?, velocity?, duration?, version)`

kind=source なら録音の track、start、end 拍。tone は候補音の instrument、pitch と必要に応じて3帯域 eq。key は画面鍵盤、pad はリズムパッド、piano はピアノロール。これらは pitch（0～127）と instrument または track、必要なら velocity（1～127）、duration（0.025～3秒）。

```json
{"kind":"key","instrument":"pno","pitch":60,"velocity":72,"duration":0.35,"version":3}
```

MIDIパネルが開いている時の key と pad は有効な仮想入力を使う。応答を確認し、試聴と割り当てを分ける。

### `assign_instrument(instrument, track?, eq?, version)`

試聴済みの instrument ID を指定する。live_gtr への変更時は既存の power_amp がなければFXの先頭に追加される。ampAdded と message で追加を確認し、希望があれば remove_effect で外せる。eq は必要な場合だけ低・中・高の順にdBで渡す。track 省略時や録音だけのパートでは新規MIDIパートを作る。既存の譜面パートはMIDI演奏に切り替わる。

```json
{"track":"T","instrument":"pno","eq":[0,0,0],"version":3}
```

get_project で割り当て先のID、モード、音数を確認する。元録音との二重再生にも注意する。

### `create_sound(kind, name, root?, layers?, auto?, drum?, track?, start?, end?, version)`

出典・利用条件と本人の依頼を確認する。pack は先に `fugavia-instruments` を読み、permissions.pack が true なら索引の name と最新の版だけを kind と共に渡す。パス指定不可。試行すると許可は消費される。sampler は permissions.sampler が正の時に許可済み素材で作る。root は基準音、layers は強弱の層、auto は名前からの推定、drum は打楽器。harmonics は permissions.harmonics が true の時に track、start、end 拍で作る。name は80文字以内。

```json
{"kind":"sampler","name":"試作鍵盤","root":60,"layers":1,"auto":false,"drum":false,"version":3}
```

登録許可はそれぞれ1回分。成功時は返った instrument を一覧で確認する。素材パスを渡したり、比較用の録音を流用したりしない。

### `shape_resonance(track, seconds, hz, version)`

本人が指定した単打素材と旋律用MIDIパートを使う。seconds は素材内の開始秒（0～3600）、hz は基準周波数（30～4000）。素材には開始後0.24秒を超える音が必要。

```json
{"track":"T","seconds":0,"hz":220,"version":3}
```

パートの音源変更を確認し、音高・音価は譜面で制御する。inspect_attacks で打点と余韻を比較する。素材が未指定なら処理を止める。
