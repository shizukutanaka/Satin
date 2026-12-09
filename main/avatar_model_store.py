"""
選択されたアバターモデルの永続化と解決（純ロジック・LLM/GUI 非依存）。

`avatar_loader.py`（`--avatar-loader` で開くファイル選択ダイアログ）が選んだ
アバターファイルのパスを保存し、本体 3D GUI（`avatar_3d_autonomous_tts.py`）が
起動時にそれを読み取って描画できるようにする「唯一の受け渡し口」。

従来 `avatar_loader.py` は cwd 相対の `avatar_history.json` に履歴を書くだけで、
どのモジュールもそれを読まず、ユーザーが選んだアバターがどこにも反映されな
かった（商用品質監査 W7 の残課題）。ここに canonical な保存先とアトミック
書き込み・堅牢な読み込み・拡張子/実在チェック付きの解決を集約する。
"""
from __future__ import annotations

import json
import logging
import os
import tempfile
from typing import List, Optional

# 描画側 (pygltflib) が読める拡張子。.vrm は GLB コンテナなので glTF として
# 読める見込み。.fbx はバイナリ独自形式で本ワイヤーフレーム描画の対象外。
SUPPORTED_MODEL_EXTS = (".glb", ".gltf", ".vrm")

_MAX_HISTORY = 5

logger = logging.getLogger(__name__)


def _repo_root() -> str:
    """リポジトリルート（この main/ の親）を返す。"""
    here = os.path.dirname(os.path.abspath(__file__))
    return os.path.dirname(here)


def history_path() -> str:
    """アバター選択履歴の canonical な保存先（config/avatar_history.json）。

    `mood._default_mood_path` と同じ root 導出パターン。cwd に依存しないため、
    どのディレクトリから起動しても同じ履歴を参照できる。
    """
    return os.path.join(_repo_root(), "config", "avatar_history.json")


def fallback_history_path() -> str:
    """共有ストア保存失敗時の退避履歴（canonical 隣接、cwd 非依存）。

    旧来の cwd 相対ファイルは起動ディレクトリを跨ぐと発見できないため、
    退避履歴の複製を canonical と同じ config/ に置く。書き込み自体は
    best-effort で、従来の cwd 相対ファイルも併せて残る。
    """
    return os.path.join(
        os.path.dirname(os.path.abspath(history_path())),
        "avatar_history.fallback.json",
    )


def last_resort_fallback_history_path() -> str:
    """config/ 自体が書けない故障時の最終退避履歴（リポジトリルート）。

    会話ログ `avatar_event_log.jsonl` と同じく、この製品が既に個人データを
    置いているリポジトリルートへ置く。OS 別のユーザー設定領域を新設せず、
    cwd にも依存しない deterministic な退避先にするため。
    """
    return os.path.join(_repo_root(), "avatar_history.fallback.json")


def _legacy_cwd_path() -> str:
    """旧 `avatar_loader.py` が書いていた cwd 相対の履歴ファイル。"""
    return os.path.abspath("avatar_history.json")


def _read_list(path: str) -> Optional[List[str]]:
    """path から履歴 list を読む。存在しない/破損/list 以外なら None。"""
    if not os.path.exists(path):
        return None
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return None
    # 破損ファイルが list 以外（dict/str 等）でも安全に扱う。
    if not isinstance(data, list):
        return None
    entries = []
    for item in data:
        if isinstance(item, str):
            entries.append(item)
        else:
            logger.warning(
                "Dropping non-string avatar history entry from %s: %r", path, item
            )
    return entries


def _write_history(dest: str, history: List[str]) -> None:
    _dir = os.path.dirname(dest) or "."
    os.makedirs(_dir, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=_dir, suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(history, f, ensure_ascii=False)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, dest)
    except Exception:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def _mtime(path: str) -> Optional[float]:
    try:
        return os.path.getmtime(path)
    except OSError:
        return None


def _merge_history(primary: List[str], secondary: List[str]) -> List[str]:
    merged = []
    for item in primary + secondary:
        if item not in merged:
            merged.append(item)
    return merged[:_MAX_HISTORY]


def load_history() -> List[str]:
    """アバター選択履歴（新しい順）を返す。無ければ空リスト。

    canonical パスを優先し、無ければ退避履歴へフォールバックする
    （既存ユーザーの履歴を失わないため）。退避履歴は canonical 隣接の
    cwd 非依存ファイル、リポジトリルートの最終退避ファイル、旧 cwd 相対
    ファイルを候補にする。複数あるときはファイル mtime が新しい順に重複除去
    マージし、canonical へ調停してフォールバック側だけに残った選択を残す
    （上限 _MAX_HISTORY 件）。
    """
    canonical_path = history_path()
    canonical_abspath = os.path.abspath(canonical_path)
    result = _read_list(canonical_path)

    candidates = [(0, canonical_path, result)]
    for priority, path in (
        (1, fallback_history_path()),
        (2, last_resort_fallback_history_path()),
        (3, _legacy_cwd_path()),
    ):
        if os.path.abspath(path) == canonical_abspath:
            continue
        candidates.append((priority, path, _read_list(path)))

    sources = []
    seen = set()
    for priority, path, data in candidates:
        abspath = os.path.abspath(path)
        if data is None or abspath in seen:
            continue
        seen.add(abspath)
        sources.append((priority, path, data, _mtime(path)))
    if not sources:
        return []

    def _source_order(source):
        priority, _path, _data, mtime = source
        return (mtime if mtime is not None else float("-inf"), -priority)

    merged: List[str] = []
    for _priority, _path, data, _mtime_value in sorted(
        sources, key=_source_order, reverse=True
    ):
        merged = _merge_history(merged, data)

    if result is not None and merged != result:
        fallback_paths = [
            path
            for _priority, path, _data, _mtime_value in sources
            if os.path.abspath(path) != canonical_abspath
        ]
        fallback_desc = ", ".join(fallback_paths)
        try:
            _write_history(canonical_path, merged)
            logger.warning(
                "Reconciled avatar history fallback entries from %s into %s",
                fallback_desc,
                canonical_path,
            )
        except Exception as e:
            logger.warning(
                "Avatar history fallback entries in %s could not be reconciled into %s: %s",
                fallback_desc,
                canonical_path,
                e,
            )
    return merged


def save_selection(path: str) -> List[str]:
    """選択されたアバター path を履歴の先頭に追加して保存し、更新後の履歴を返す。

    重複は除去し先頭へ、上限 _MAX_HISTORY 件。アトミック書き込み
    (mkstemp + os.replace) で途中クラッシュ時の破損を防ぐ
    （`avatar_loader.add_history` のパターンを移設・共通化）。
    空/None path は no-op（現在の履歴を返す）。
    """
    if not path:
        return load_history()
    history = load_history()
    if path in history:
        history.remove(path)
    history.insert(0, path)
    history = history[:_MAX_HISTORY]

    _write_history(history_path(), history)
    return history


def clear() -> bool:
    """アバター選択履歴を削除する（canonical + 退避 + 最終退避 + 旧 cwd 相対）。

    「全データ消去」でユーザーの選択痕跡も消すために使う。1 つでも削除したら
    True。どれも存在しなければ False。
    """
    removed = False
    for path in (
        history_path(),
        fallback_history_path(),
        last_resort_fallback_history_path(),
        _legacy_cwd_path(),
    ):
        try:
            if os.path.exists(path):
                os.remove(path)
                removed = True
        except OSError:
            pass
    return removed


def resolve_selected_avatar() -> Optional[str]:
    """描画に使える「現在のアバター」のパスを返す。無ければ None。

    履歴を新しい順に見て、実在し かつ 対応拡張子 (.glb/.gltf/.vrm) の最初の
    パスを返す。ユーザーが最後に選んだモデルが（まだ存在すれば）採用される。
    """
    for path in load_history():
        if not path:
            continue
        if os.path.splitext(path)[1].lower() not in SUPPORTED_MODEL_EXTS:
            continue
        if os.path.isfile(path):
            return path
    return None
