# 第三者のソフトウェアと素材

Fugavia 自体のソースコードは [MIT License](LICENSE) です。このライセンスは、下に挙げる第三者の成果物、楽曲、音源サンプル、名称やロゴには及びません。

## このリポジトリに含まれるもの

`native/include` に、次のヘッダーを各プロジェクトのライセンス文と共に収録しています。取得したコミットとハッシュは [native/sources.json](native/sources.json) にあります。

| 名称 | 場所 | ライセンス |
|---|---|---|
| [Steinberg VST3 interfaces](https://github.com/steinbergmedia/vst3_pluginterfaces) | `native/include/pluginterfaces` | MIT(`LICENSE.txt`) |
| [CLAP](https://github.com/free-audio/clap) | `native/include/clap` | MIT(`LICENSE`) |
| [TinySoundFont](https://github.com/schellingb/TinySoundFont) | `native/include/tsf` | MIT(`LICENSE`) |

VST3 の `base/ipluginbase.h` は注釈と例示用データの連絡先を省きました。宣言はそのままです。未使用の互換情報ヘッダーと CLAP の包括ヘッダーは収録せず、必要な宣言を個別に取り込みます。CLAP の著作権表示は Copyright (c) 2014...2022 Alexandre BIQUE です。[ライセンス全文](native/include/clap/LICENSE) を同梱します。

## このリポジトリに含まれず、実行やビルドに使うもの

利用者が自分の環境に用意します。ライセンスは各プロジェクトの表記によります。配布物に同梱する場合は、それぞれの最新の条件を確認してください。

| 名称 | 用途 | ライセンス(各プロジェクトの表記) |
|---|---|---|
| Python 3.12 | エンジンの実行 | PSF License |
| NumPy | 信号処理 | BSD-3-Clause |
| SciPy | 信号処理 | BSD-3-Clause |
| python-soundfile | 音声ファイルの読み書き | BSD-3-Clause(内部で使う libsndfile は LGPL-2.1 以降) |
| mido | MIDI の読み書き | MIT |
| cffi | python-soundfile が使用 | MIT |
| Zig 0.14.1 | ネイティブ部分のビルド | MIT |
| .NET Framework 4.x | 画面のビルドと実行 | Microsoft のライセンス |

Codex CLI と Claude Code は同梱しません。利用者が各自の契約で導入し、認証します。詳しくは [docs/agents.md](docs/agents.md) をご覧ください。

## 音源と楽曲

音源サンプル、プラグイン、楽曲のプロジェクト、書き出した音声は、このリポジトリに含みません。開発時に使った音源は VCSL と VSCO 2 Community Edition(どちらも CC0)です。

## 名称について

VST は Steinberg Media Technologies GmbH の商標です。Claude と Claude Code は Anthropic、Codex は OpenAI、Windows は Microsoft の名称です。Fugavia はこれらの企業と提携しておらず、承認も受けていません。

## 共通作曲スキル

[同梱の制作手順](spec/skills) はこのアプリの MCP の操作に合わせて独自に記述したもので、本体と同じ MIT ライセンスです。旧版で使用した外部の作曲教材と翻案文は収録していません。

## 演奏用サンプル

別途導入する録音は Versilian Studios の [VSCO 2 Community Edition](https://github.com/sgossner/VSCO-2-CE/tree/440300901dfe9275fd84e0b7763af1f8443ae62e) と [VCSL](https://github.com/sgossner/VCSL/tree/c1ea7bcc3c7309650ab0da9d15c9cd1fbc4a4c7e) の CC0 1.0 対象の WAV のみです。録音自体は同梱しません。利用条件は [VSCO 2 CE の LICENSE](https://github.com/sgossner/VSCO-2-CE/blob/440300901dfe9275fd84e0b7763af1f8443ae62e/LICENSE) と [VCSL の LICENSE](https://github.com/sgossner/VCSL/blob/c1ea7bcc3c7309650ab0da9d15c9cd1fbc4a4c7e/LICENSE) を参照してください。

Fugavia 本体がインターネットに接続するのは、利用者が「新規作成」の録音追加画面で、件数・合計サイズ・配布元・版・ライセンスを確認して「ダウンロードする」を押したときだけです。[基本の236件](spec/palette.json) または [追加の285件](spec/studio-samples.json) から選んだ一覧にある WAV だけを、上記の配布元の固定コミットから取得します。バイト数と SHA-256 が一致したファイルだけを保存します。外部のエージェントとプラグインの通信は各提供者の仕様に従います。

## 利用者が追加する楽器と歌声

2026-12-20 に配布元の条件を確認しました。Fugavia の公開物は以下の録音、音声モデル、ボコーダーを同梱しません。

- [VSCO 2 Community Edition の固定版の LICENSE](https://github.com/sgossner/VSCO-2-CE/blob/440300901dfe9275fd84e0b7763af1f8443ae62e/LICENSE) と [VCSL の固定版の LICENSE](https://github.com/sgossner/VCSL/blob/c1ea7bcc3c7309650ab0da9d15c9cd1fbc4a4c7e/LICENSE) は CC0 1.0 です。加工、商用利用、再配布が可能です。保証や第三者の権利についても原文を参照してください。
- [CHiAKi 公式の音源利用規約](https://chiaki.ch/en/character/chiaki)（2026-12-07 版）。歌声を使った作品は販売可能です。公開時は「Vocal: CHiAKi (DiffSinger)」、変声時は「Guide Vocal: CHiAKi (DiffSinger)」等のクレジットを記載してください。音源単体の再配布や単体への課金はできません。作品への組み込みにはクレジット、版、規約またはリンクが必要で、有料提供時は制作者への通知も必要です。モデル改変、重み抽出、なりすまし等に禁止事項があります。生成音声から作る派生モデルには研究・非営利目的等の制限があり、商用利用には事前連絡が必要です。利用者が規約を確認して自身で用意した場合のみ使えます。
- 同音源に付属のボコーダーは上の公式規約に明記された [Apache License 2.0](https://www.apache.org/licenses/LICENSE-2.0) の対象です。再配布時は LICENSE と NOTICE.txt を保持します。

## 任意導入のローカル解析・追加音源

モデル、ランタイム、録音ファイルはソース管理の対象外です。バイナリを再配布する場合は元のライセンスと必要な表示を保持してください。依存パッケージの検証値は requirements-analysis.txt、モデルの検証値は desktop/neural.py にあります。

- [HTDemucs 6s の ONNX 版](https://huggingface.co/StemSplitio/htdemucs-6s-onnx/tree/49df9b6989cf2150840ea65b0bef77a2e471b678) は配布元で MIT と表示されています。[Demucs のライセンス](https://github.com/facebookresearch/demucs/blob/main/LICENSE)も参照してください。[変換者の説明](https://huggingface.co/StemSplitio/htdemucs-6s-onnx#license--attribution) を確認して利用者が別途入手します。重みや変換済みバイナリは配布せず、元モデルとの数値的な同一性は保証しません。
- [Spotify Basic Pitch 0.4.0](https://pypi.org/project/basic-pitch/0.4.0/) は [Apache License 2.0](https://github.com/spotify/basic-pitch/blob/main/LICENSE) です。wheel から nmp.onnx とライセンス文を取り出します。
- [ONNX Runtime](https://github.com/microsoft/onnxruntime/blob/main/LICENSE) 1.32.0 は MIT、[FlatBuffers](https://github.com/google/flatbuffers/blob/master/LICENSE) 26.12.11 は Apache License 2.0、[Protocol Buffers](https://github.com/protocolbuffers/protobuf/blob/main/LICENSE) 7.37.1 は BSD 3-Clause です。各パッケージのライセンスと第三者表示も参照してください。
- 追加録音は上記 VCSL の同一固定版から取得する CC0 1.0 の WAV 285 点、9 楽器です。ファイル名、サイズ、SHA-256 は spec/studio-samples.json にあります。ダン・チャインはベトナムの楽器です。和楽器を模した内蔵の合成音とは別に表示します。
