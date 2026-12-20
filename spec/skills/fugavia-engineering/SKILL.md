---
name: fugavia-engineering
description: FXの追加・順序・区間・つまみの調整、音量測定、原案と分離参照の比較、伴奏の検査と同期音の差し引き。
---

先に `fugavia-workflow` で接続と鍵を確認する。get_project と studio_state で再生モードと現在値を確認し、音量や帯域を同一区間で比較する。パートはID、マスターは master。原案との試聴は fugavia-session を使う。

## 操作と確認

引数名の末尾の ? は公開仕様で省略可の印。条件付きの入力は説明に従う。JSON は1回分の引数例。T・R・C は対象・参照パート・クリップの実IDに、機材や位置は確認した値に置き換える。例の整数 version は必ず最新の版に替える。

### `list_effects()`

devices を読み、目的に合うFXの id と params の id、単位、調整範囲を調べる。

```json
{}
```

同名のFXが複数なら studio_state でパート、slot と適用範囲も照合する。

### `add_effect(track, device, version?)`

FX一覧の device ID を対象 track または master に追加する。studio_state の selectedOnly が有効で区間がある時はその区間に限られる。

```json
{"track":"T","device":"hall","version":3}
```

tracks の fx または masterFx を読み直し、追加後の slot と range を確認して次の調整に使う。

### `set_device_param(track, device, slot, param, value, version?)`

対象 track と実際に載っている device を照合する。音源は slot=-1、FXは0起点。master ではFXを扱う。param は一覧のID、value は公開範囲内の数値。FXの bypass は1が無効、0が有効。

```json
{"track":"T","device":"hall","slot":0,"param":"bypass","value":1,"version":3}
```

変更前の値を控え、get_project または studio_state で反映を確認する。同じ区間で効果を測る。

### `edit_rack(track, device, action, slot?, start?, end?, version)`

track または master のFXを操作する。add_region は start、end 拍を指定して追加する。既存FXは device と slot の組を指定し、earlier または later で隣へ、region と start、end で区間指定、whole で全長に戻す。

```json
{"track":"T","device":"hall","action":"add_region","start":0,"end":4,"version":3}
```

studio_state で slot、range と並び順を照合する。移動後は古い slot を使い回さない。

### `remove_effect(track, device, slot, version?)`

削除対象のパートまたは master の slot と device が一致することを直前に確認する。聴き比べだけなら bypass を使う。

```json
{"track":"T","device":"hall","slot":0,"version":3}
```

studio_state を再取得し、残ったFXの順序と区間が維持されたか確認する。

### `measure(target?, selection_id?, track?, start?, end?)`

同じ範囲で変更前後の音量・帯域・強弱・定位を測る。target か selection_id の片方に選択IDを渡すか、track と start、end 拍を直接指定する。IDと直接指定は混ぜない。track のない直接指定は合奏。

```json
{"track":"T","start":0,"end":4}
```

実時間で60秒以内に分ける。無音や測定不能を改善として扱わない。音量差を考慮して同じ対象で比較する。

### `compare(original_id?, selection_id?, track?, start?, end?)`

比較直前に get_selection を読み、original_id があることを確認する。編集や選択変更で版が進むと original_id も変わる。通常は省略して現在の原案と比較し、指定する時は最新のIDだけを渡す。selection_id か、start、end 拍と任意の track で範囲を指定し、60秒以内で比べる。

```json
{"start":0,"end":4}
```

差は現在から原案を引いた値。原案がないと返ったら、古いIDを送っていないか確認する。直前の変更だけを比較したい時は変更前後の measure を使う。

### `inspect_attacks(track, start, end)`

対象の打点が1～32個入る60秒以内の拍範囲を指定する。attackDb は最初の260 ms、edgeDb はその2～5 kHz、ringDb は520～970 msの伴奏比。

```json
{"track":"T","start":0,"end":4}
```

打点ごとの値とマスター前の合奏 peakDb を比較する。打点が多い時は分割する。

### `measure_rebuild()`

分離した楽器の比較参照を持つ再構築曲で使う。録音と譜面演奏の差をパートごとに測る。

```json
{}
```

各パートの missing を先に見る。比較参照の名前が残っていても、音声が同梱されず再生成もされていなければ測定はできない。欠落を成功と数えず、測定できたパートを compare_parts で区間ごとに調べる。

### `compare_parts(start, end, stem?)`

分離参照と同じ区間の演奏を60秒以内で比較する。stem は0が打楽器、1が低音、2がその他、4がギター、5が鍵盤。省略は全楽器。

```json
{"start":0,"end":4,"stem":1}
```

measured だけを評価する。missing は参照なし、reference_silent と replay_silent は無音。levelDb は演奏から参照を引いた差。音量を揃えて再測定する。

### `subtract_stem(track, beat, gain?, reference?, part?, version)`

同期した単独音を合奏から除く依頼に限る。track は先頭から続く未反転の録音クリップ1個の音声パート。beat は単独音の開始拍、gain は−48～12 dB。本人が許可した単独素材か、別パートの part ID（beat=0）を使う。reference は必要時だけ比較元の番号を0から指定。

```json
{"track":"T","beat":0,"gain":0,"version":3}
```

同期や素材の確認が通らなければ中止する。独立した譜面パートなら通常の音量・FX編集を優先する。処理後は原案と残音を比較する。
