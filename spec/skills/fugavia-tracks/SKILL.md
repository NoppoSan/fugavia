---
name: fugavia-tracks
description: パートの作成・削除・複製、音量・定位・EQ、録音の重ね合わせ、クリップ編集とMIDI録音の取り込み。
---

先に `fugavia-workflow` で接続と鍵を確認する。どのパートで譜面と録音のどちらが鳴るかを先に確認する。パートやクリップを複製したら新IDを読み、元と区別する。音源の選択は fugavia-sound を参照。

## 操作と確認

引数名の末尾の ? は公開仕様で省略可の印。条件付きの入力は説明に従う。JSON は1回分の引数例。T・R・C は対象・参照パート・クリップの実IDに、機材や位置は確認した値に置き換える。例の整数 version は必ず最新の版に替える。

### `add_track(name, instrument, volume?, pan?, mute?, version?)`

list_instruments で存在を確認した instrument ID と1～62文字の name を使う。初期値を変える時は音量 volume（dB）、定位 pan、消音 mute を指定する。

```json
{"name":"鍵盤","instrument":"pno","volume":-6,"pan":0,"mute":false,"version":3}
```

get_project で追加したIDと音源を確認し、空のパートに edit_notes で音符を入れる。

### `set_track(track, name?, instrument?, volume?, pan?, mute?, solo?, curve?, version?)`

変更する項目だけを渡す。name、instrument、pan（−1～1）、mute、solo はパート用。volume（−48～6 dB）と curve は master にも使える。curve は beat 昇順に gain（−96～24 dB）を持つ全点を最大512件。例の形は [{"beat":0,"gain":-3},{"beat":4,"gain":0}]。空配列で解除。

```json
{"track":"T","volume":-3,"pan":-0.15,"version":3}
```

get_project で値とほかのソロ状態を照合する。動きのある音量を変えた時は同じ区間を measure する。

### `track_options(track, name?, color?, order?, instrument?, mode?, expressive?, eq?, pan?, version)`

必要な設定だけ送る。name、color（#RRGGBB）、order（1起点）、instrument、pan、expressive（立体演奏）、eq（低・中・高を各±15 dB）を指定できる。mode は midi が譜面、audio は録音が必要、linked は音符と録音が必要。master には eq のみ。

```json
{"track":"T","eq":[-2,0,1],"pan":0.15,"version":3}
```

studio_state で順序と設定、get_project で実際に鳴るモードを確認する。録音を残したい場合は切替を依頼範囲に限定する。

### `track_action(track, action, source?, start?, end?, version)`

duplicate は消音コピー、reset_gain は自動音量を消去。overlay は録音のない譜面に録音のみの source パートを重ね、元録音側を消音する。freeze は演奏を音声化してクリップを置換。infer は録音の start、end 拍を30秒以内で指定し音高推定した消音パートを作る。

```json
{"track":"T","action":"duplicate","version":3}
```

変更前に録音の有無を確認する。get_project と get_clips で追加ID、モード、消音と置換範囲を照合する。

### `get_clips(track, offset?)`

録音を持つパートIDで一覧を読み、offset は0から128件ごとに total まで進める。ここでの offset は件数。

```json
{"track":"T","offset":0}
```

対象 id を控える。at は配置拍、start は素材の開始秒、len と in・out は秒。gain、reverse、元の長さも確認する。

### `edit_clip(track, clip, action, at?, offset?, length?, gain?, fade_in?, fade_out?, beat?, version)`

get_clips の id を clip に使う。set は at（配置拍）、offset（素材内の秒）、length、fade_in、fade_out（秒）、gain（dB）の変更分だけ。split はクリップ内の beat で両側5 ms以上を残す。duplicate は複製、reverse は反転の切替、delete は削除。

```json
{"track":"T","clip":"C","action":"split","beat":4,"version":3}
```

split の返す clip は右側。後ろだけを反転するなら再取得後、そのIDに reverse を使う。最後の削除後は再生モードも確認する。

### `keep_midi_take(version)`

利用者が入力を選んで録音を停止し、studio_state の midiTake が true の時に限り、新規パートへの取り込みを行う。

```json
{"version":3}
```

返った count と track、get_notes の内容を照合する。取り込み済みのテイクを重ねない。

### `remove_track(track, version?)`

削除依頼の対象をID・名前・音数と録音で照合し、参照や除外パートを守る。比較のために一時的に外す用途なら mute を使う。

```json
{"track":"T","version":3}
```

get_project で対象IDだけが消えたこと、次の選択と版を確認する。
