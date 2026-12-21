"""
設定管理クラスモジュール
"""
import copy
import logging
import math
import os
import shutil
import threading
from pathlib import Path
from datetime import datetime
from typing import Dict, Any, Optional, List
from utils_config import get_config, update_config, validate_config, DEFAULT_CONFIG_FILE, _ensure_loaded, _load_json_object_file

logger = logging.getLogger(__name__)


def _finite_int_config_or_default(value, default: int) -> int:
    """設定ファイル由来の整数値を返す。非有限値・非整数は既定値へ倒す。

    JSON の 1e999 は float("inf")、NaN/Infinity は Python json の拡張解釈で
    inf/nan として読み込まれる。これらをスライスへそのまま使うと TypeError に
    なり、バックアップ保持処理全体が広範な例外ハンドラで静かに無効化される。
    文字列の整数は従来の緩い設定入力との互換のため受理し、整数でない float
    （5.5 等）や bool は受理しない。
    """
    if isinstance(value, bool):
        return default
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        if math.isfinite(value) and value.is_integer():
            return int(value)
        return default
    if isinstance(value, str):
        try:
            return int(value.strip())
        except ValueError:
            return default
    return default


class ConfigManager:
    """
    設定の読み込み、保存、バックアップ、復元を管理するクラス
    """
    def __init__(self, config_path: Optional[str] = None):
        """
        Args:
            config_path: 設定ファイルのパス。Noneの場合はデフォルトパスを使用
        """
        # 既定パスは utils_config の解決結果に合わせる（存在しない main/config/
        # config.json を指してバックアップが FileNotFound になるのを防ぐ）。
        self.config_path = config_path or str(DEFAULT_CONFIG_FILE)
        self.backup_dir = Path(self.config_path).parent / "backups"
        self.current_config = None
        # update_plugin_config()/save() の read-merge-write 区間を保護する。
        # utils_config.update_config() 自体はロック無しで
        # _ensure_loaded()（読み取り）→ merge_configs()（マージ）→
        # _config_instance 差し替え・save_config()（書き込み）を行うため、
        # 2つのプラグインがほぼ同時に初期化されると、両方が同じベース設定を
        # 読み、互いを知らずにマージして書き込み、後勝ちで片方の変更が
        # 静かに失われるロスト・アップデートが起こりうる。
        self._write_lock = threading.Lock()
        
    def load(self) -> Dict[str, Any]:
        """設定を読み込む"""
        self.current_config = get_config()
        return self.current_config
    
    def save(self, new_config: Dict[str, Any]) -> bool:
        """
        設定を保存する
        
        Args:
            new_config: 新しい設定
            
        Returns:
            bool: 保存に成功したかどうか
        """
        return update_config(new_config)
    
    def validate(self) -> Dict[str, List[str]]:
        """設定のバリデーションを実行"""
        if self.current_config is None:
            self.load()
        return validate_config(self.current_config)
    
    def create_backup(self) -> bool:
        """
        現在の設定のバックアップを作成
        
        Returns:
            bool: バックアップに成功したかどうか
        """
        try:
            # バックアップディレクトリの作成
            self.backup_dir.mkdir(parents=True, exist_ok=True)
            
            # ファイル名の生成 (マイクロ秒まで含め同秒内の上書きを防ぐ)
            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
            backup_file = self.backup_dir / f"config_backup_{timestamp}.json"
            
            # バックアップの作成
            shutil.copy2(self.config_path, backup_file)
            logger.info(f"設定のバックアップを作成しました: {backup_file}")
            
            # 古いバックアップの削除
            self._cleanup_old_backups()
            return True
        except Exception as e:
            logger.error(f"バックアップの作成に失敗しました: {e}")
            return False
    
    def restore_backup(self, backup_file: str) -> bool:
        """
        バックアップから設定を復元
        
        Args:
            backup_file: 復元するバックアップファイルのパス
            
        Returns:
            bool: 復元に成功したかどうか
        """
        try:
            backup_path = Path(backup_file)
            if not backup_path.exists():
                logger.error(f"バックアップファイルが見つかりません: {backup_file}")
                return False
            try:
                _load_json_object_file(backup_path)
            except (OSError, ValueError) as e:
                logger.error(f"バックアップファイルが不正です: {backup_file}: {e}")
                return False

            # 設定ファイルをバックアップ
            self.create_backup()

            import tempfile
            dest_dir = str(Path(self.config_path).parent)
            fd, tmp_path = tempfile.mkstemp(dir=dest_dir)
            os.close(fd)
            try:
                shutil.copy2(backup_path, tmp_path)
                os.replace(tmp_path, self.config_path)
            except Exception:
                try:
                    os.unlink(tmp_path)
                except OSError:
                    pass
                raise
            logger.info(f"設定を復元しました: {backup_file}")

            # 設定の再読み込み
            self.load()
            return True
        except Exception as e:
            logger.error(f"設定の復元に失敗しました: {e}")
            return False
    
    def _cleanup_old_backups(self):
        """古いバックアップファイルを削除"""
        try:
            # 設定から最大バックアップ数を取得
            config = get_config()
            raw_max_backups = ((config.get("settings") or {}).get("backup") or {}).get("max_backups", 5)
            max_backups = _finite_int_config_or_default(raw_max_backups, 5)
            
            # バックアップファイルを日付順にソート
            backup_files = sorted(
                self.backup_dir.glob("config_backup_*.json"),
                key=lambda x: x.stat().st_mtime,
                reverse=True
            )
            
            # 古いバックアップを削除
            for file in backup_files[max_backups:]:
                file.unlink()
                logger.info(f"古いバックアップを削除しました: {file}")
        except Exception as e:
            logger.error(f"バックアップのクリーンアップに失敗しました: {e}")
    
    def get_plugin_config(self, plugin_name: str) -> Optional[Dict[str, Any]]:
        """
        プラグインの設定を取得
        
        Args:
            plugin_name: プラグイン名
            
        Returns:
            Optional[Dict[str, Any]]: プラグインの設定（存在しない場合はNone）
        """
        if self.current_config is None:
            self.load()
        
        for plugin in self.current_config.get("plugins", []):
            if plugin.get("name") == plugin_name:
                return plugin.get("settings", {})
        return None
    
    def update_plugin_config(self, plugin_name: str, settings: Dict[str, Any]) -> bool:
        """
        プラグインの設定を更新

        Args:
            plugin_name: プラグイン名
            settings: 新しい設定

        Returns:
            bool: 更新に成功したかどうか
        """
        if self.current_config is None:
            self.load()

        # 保存は環境変数オーバーレイ抜きのベース設定に対して行う。
        # 以前は self.current_config（load() で取得した get_config() 由来の
        # 実効設定、SATIN_* 環境変数オーバーレイ込み）をそのまま save() へ
        # 渡していた。utils_config.update_config() 内部の
        # merge_configs(base, new_config) は override 側の値を優先するため、
        # new_config 全体が実効設定だと、対象プラグイン以外のフィールド
        # （log_level 等）まで含めて実行時の環境変数値がまるごとファイルへ
        # 焼き付いてしまう。utils_config.py 自身は update_config() の
        # 直接呼び出しに対してこれを意図的に防いでいる
        # （_ensure_loaded() でベース設定を使う設計、コメント参照）が、
        # ConfigManager 経由の呼び出しはこの保護を素通りしていた。
        # _ensure_loaded() が返す共有シングルトンを直接書き換えないよう
        # deepcopy してから操作する。
        with self._write_lock:
            base = copy.deepcopy(_ensure_loaded())

            found = False
            for plugin in base.get("plugins", []):
                if plugin.get("name") == plugin_name:
                    plugin["settings"] = settings
                    found = True
                    break

            if not found:
                logger.error(f"プラグインの設定が見つかりません: {plugin_name}")
                return False

            # current_config（実効設定のキャッシュ）も同期し、直後の
            # get_plugin_config() が古い値を返さないようにする。
            for plugin in self.current_config.get("plugins", []):
                if plugin.get("name") == plugin_name:
                    plugin["settings"] = settings
                    break

            return self.save(base)

# シングルトンインスタンス
_config_manager = None
_config_manager_lock = threading.Lock()
def get_config_manager() -> ConfigManager:
    """ConfigManagerのシングルトンインスタンスを取得（スレッドセーフ）。

    ダブルチェックロックで初期化競合を防ぐ。ロックが無いと 2 つのスレッドが
    同時に None を見て別々の ConfigManager を生成し、片方の
    update_plugin_config() の結果が黙って失われる（後勝ちで上書き）。
    """
    global _config_manager
    if _config_manager is None:
        with _config_manager_lock:
            if _config_manager is None:
                _config_manager = ConfigManager()
    return _config_manager
