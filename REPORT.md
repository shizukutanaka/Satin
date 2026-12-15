# REPORT — satin-fromdict-datetime

更新: 2026-12-15  
ブランチ: `lane/satin-fromdict-datetime`（起点: master `8507bf0`）

## 対象ペアの列挙

`main/` を AST で走査し、`from_dict` / `to_dict` の両方を持つペアは次の 5 件だった。

| ペア | 置き場所 | 今回の扱い |
|---|---|---|
| `YouTubeVideo` | `main/youtube_integrator.py` | 数値フィールドを是正 |
| `WebPage` | `main/web_integrator.py` | `fetch_time` の欠損/null を是正 |
| `UserProfile` | `main/user_profile.py` | 既存の是正済み契約をプローブのみ（変更なし） |
| `MoodTracker` | `main/mood.py` | 数値レンジと日付文字列を是正 |
| `PluginConfig` | `main/config/plugins.py` | 日時・数値スカラーなし。既存契約をプローブのみ（変更なし） |

`to_dict` のみの型（`AcademicPaper`, `UnifiedContent`, `AggregationResult`, `CircuitBreakerMetrics`, `StructuredLog`, `Span`, `HealthCheckResult`, `ErrorContext`, `ErrorStatistics`, `SatinException`, `BreakReminderSession`）と、`from_dict` のみの型（`Persona`, `ConfigSchema`, `PluginMetadata` 単体）は「ペア」ではないため対象外とした。`PluginMetadata` は `PluginConfig` のネストした payload として既存テストで固定済み。

## プローブ結果（是正前）

### `YouTubeVideo.from_dict`

- 日時: `published_at` の欠損・null・bool・数値などは既に理由つき `ValueError`。解釈不能な ISO 文字列や存在しない月も `ValueError` で落ち、黙って化ける形はなかった。
- 数値: `duration`, `view_count`, `like_count`, `comment_count` は、欠損だと生の `TypeError`、null・bool・文字列・float・NaN・Inf・負数はすべて黙って属性に入った。巨大な正の int も入った。

### `WebPage.from_dict`

- 日時: `fetch_time` / `published_date` の非文字列・非 datetime は既に理由つき `ValueError`。解釈不能な ISO 文字列や存在しない日付も `ValueError`。
- 日時の残課題: `fetch_time` が欠損または null だと `__post_init__` により「復元時刻の現在時刻」へ黙って化けた。`to_dict()` は常に `fetch_time` を書き出すため、欠損/null は正しい往復値ではない。
- `published_date` の欠損/null は optional field の正しい形なので `None` として受理されていた。
- 数値スカラー: モデルになし。

### `UserProfile.from_dict`

- 日付: `birthday` の型違い・解釈不能文字列・存在しない日付は既に空文字へ縮退していた。
- 数値: `last_birthday_year` の型違い・bool・float・NaN・Inf・負数・10000 以上・巨大整数は既に 0 へ縮退していた。
- 他のプロフィール値を失わない既存契約どおりだったため変更しなかった。

### `MoodTracker.from_dict`

- 数値: 型違い・bool・NaN・Inf は既にフィールドごとの既定値へ縮退していた。
- 数値の残課題: `affinity` の 0–100 外はコンストラクタで 0 または 100 へ黙ってクランプされ、壊れた値が関係の極端値に化けた。`interactions`・タイムスタンプ・記念日カウント・ログイン連続日数・日次獲得量の負数は通り、小数のカウントは切り捨てられ、`daily_gain_total` は日次上限 30 超でも通った。`10**1000` 級の int は `float()` 変換で `OverflowError` になりうる形も残っていた。
- 日付: `last_login_date` / `daily_gain_date` は文字列型なら `not-a-date`・`2024-13-01`・`2024-02-30` でもそのまま保持された。`gift_history` も不正な日付値や非文字列値をそのまま保持した。

### `PluginConfig.from_dict`

- 日時・数値スカラーはない。`enabled` の非 bool は既存契約どおり fail-closed で `False`、`status` の未知値は `ValueError` だった。
- `settings` はプラグイン個別の任意 dict で、共通スキーマがないため数値検証の対象にしなかった。

## 是正内容と根拠

1. `YouTubeVideo.from_dict` — `duration` / `view_count` / `like_count` / `comment_count` を、bool を除く非負の `int` のみ受理するようにした。不正・欠損・負数はフィールド名と実値を含む `ValueError` にする。キャッシュ復元側は既に例外時に evict + refetch するため、壊れたオブジェクトを後段へ流さない既存の strict cache-boundary 契約に揃えた。0 と巨大な正の int は、リポジトリに上限の定義がないため受理する。
2. `WebPage.from_dict` — `fetch_time` の欠損/null を理由つき `ValueError` にした。`published_date` は optional なので null/欠損を引き続き受理する。正しい `to_dict` 往復値の変換規則は変えていない。
3. `MoodTracker.from_dict` — 既存の「起動時の個人データはフィールドごとに寛容復元し、他の正しい値を失わない」契約を保ったまま、有限性だけでなく意味上のレンジも検証するようにした。
   - `affinity`: 0–100 外は既定値 50
   - `interactions` / `last_anniversary_days` / `login_streak`: 非負かつ整数値のみ。小数・負数は 0
   - `last_interaction_time` / `first_interaction_time`: 非負のみ。負数は 0
   - `daily_gain_total`: 0–30 のみ。範囲外は 0
   - `last_login_date` / `daily_gain_date`: 空または実在する `YYYY-MM-DD` のみ。不正文字列は空文字
   - `gift_history`: 文字列キーかつ実在する `YYYY-MM-DD` 値の項目のみ保持
   - 巨大 int の `float()` 変換 `OverflowError` を非有限・不正扱いとして防いだ

## テスト結果（実際に実行したもの）

- revert-verify: 実装ファイルだけを `git stash` し、新テストを残して `python3 -m unittest tests.test_youtube_video_from_dict_guard tests.test_youtube_integrator tests.test_cache_datetime_roundtrip tests.test_mood` を実行。`299` 件中 `69 failures, 5 errors` で失敗することを確認（期待どおり）。stash pop 後に同コマンドで `299` 件 `OK`。
- 対象テスト（pytest）:  
  `/home/hatch/workspace/tmp-work/3dcad-venv/bin/python -m pytest tests/test_youtube_video_from_dict_guard.py tests/test_youtube_integrator.py tests/test_cache_datetime_roundtrip.py tests/test_mood.py -q`  
  `299 passed, 98 subtests passed`。
- lint: `ruff check main/ tests/` — clean。
- 全走:  
  `/home/hatch/workspace/tmp-work/3dcad-venv/bin/python -m pytest tests/ -q`  
  `3086 passed, 4 skipped, 1 warning, 180 subtests passed`（89.85 秒）。
- テスト件数を記載している `AGENT_WORKORDERS.md` を、今回の全走結果に合わせて `3,086` に同期した。

## 未検証事項

- GUI・TTS・カメラ・外部 YouTube/Web API・実ネットワークは起動していない。検証はローカルの単体/統合テスト。
- すべての heavyweight optional dependency をインストールした環境ではないため、optional dependency によって変わる skip 数は環境依存。
- YouTube の巨大な正のカウントや MoodTracker の未来タイムスタンプに、実用上の上限を設けるべきかどうかはリポジトリ内に根拠がなく未決。今回は上限を新設していない。
- PR は作成していない（レーン指示どおり push まで）。

## ループへの還元

- `from_dict` 境界は 2 系統に分けて probe するとよい。cache から復元するデータモデルは strict に失敗させて evict/refetch、起動時の個人データはフィールド単位で寛容に縮退させる、という既存契約の分岐が有効だった。
- 型/NaN/Inf の guard だけでは不十分で、`affinity` の上限・カウントの負数・日次上限・`YYYY-MM-DD` の実在性まで見ないと、有限な不正値が静かに意味を持って残る。
- probe 対象列挙は grep ではなく AST で「両方のメソッドを持つクラス」を確認すると、`to_dict` だけ / `from_dict` だけの型を対象ペアに誤混入しにくい。

## 選ばなかった案と理由

- `MoodTracker` も strict raise にする案: 既存の明示的な契約が「起動時の寛容な復元」であり、1 フィールドの破損で関係データ全体を初期化しないため採用しなかった。
- YouTube の数値を 0 へ黙って補正する案: 壊れた再生数・duration が真の値として表示・集計されうるため。cache 再取得できるこの境界では既存どおり理由つき失敗が正しい。
- 巨大な正の整数や未来タイムスタンプに上限を新設する案: 製品・仕様・既存コードに上限の根拠がなく、レーンの「正しい値の変換規則を変えない」制約に触れる可能性があるため採用しなかった。
- `PluginConfig.settings` の中身まで共通検証する案: プラグインごとの任意設定で共通スキーマがなく、正当な値を壊す可能性があるため採用しなかった。
- `WebPage.fetch_time` の欠損を現行どおり現在時刻で補う案: `to_dict()` の正しい出力には常に `fetch_time` があり、復元時刻への置き換えはキャッシュ破損を別の事実に化けさせるため採用しなかった。
