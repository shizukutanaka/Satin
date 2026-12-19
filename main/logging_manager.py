"""
ログ管理システム
バージョン: 1.0.0
特徴:
- ローテーティングログ
- ログレベル管理
- ログファイル圧縮
- ログ検索機能
- ログ分析機能
"""
import logging
import logging.handlers
import gzip
import math
import shutil
import threading
from datetime import datetime
from typing import List, Dict
from pathlib import Path
from config_manager import get_config_manager

logger = logging.getLogger(__name__)


def _is_nonfinite_number(value) -> bool:
    try:
        return not math.isfinite(value)
    except (TypeError, OverflowError):
        return False


def _finite_int_or_default(value, default: int) -> int:
    """非有限な数値を既定値へフォールバックして int 化する。"""
    if _is_nonfinite_number(value):
        return default
    return int(value)


class LoggingManager:
    """ログ管理クラス"""

    @staticmethod
    def get_logger(name: str) -> logging.Logger:
        """
        名前付きロガーを返す (整合インターフェース)。

        async_integrator / content_aggregator / web_integrator / youtube_integrator が
        `LoggingManager.get_logger("...")` を呼ぶが、従来このメソッドが存在せず
        AttributeError で初期化に失敗していた。標準の logging.getLogger を返す。
        """
        return logging.getLogger(name)

    def __init__(self):
        """初期化"""
        self.config = get_config_manager()
        self.settings = self.config.get_plugin_config("logging_manager")
        
        if self.settings:
            self.log_dir = Path(self.config.config_path).parent / "logs"
            self.log_dir.mkdir(parents=True, exist_ok=True)
            
            self.log_levels = {
                "debug": logging.DEBUG,
                "info": logging.INFO,
                "warning": logging.WARNING,
                "error": logging.ERROR,
                "critical": logging.CRITICAL
            }
            
            self.current_level = self.settings.get("log_level") or "info"
            max_bytes = self.settings.get("max_bytes") or 10485760
            backup_count = self.settings.get("backup_count") or 10
            self.max_bytes = _finite_int_or_default(max_bytes, 10485760)  # 10MB
            self.backup_count = _finite_int_or_default(backup_count, 10)
            
            # ログフォーマッターの設定
            formatter = logging.Formatter(
                '%(asctime)s - %(name)s - %(levelname)s - %(message)s'
            )

            # Satin の RotatingFileHandler / StreamHandler を一意に識別するための
            # マーカー名。LoggingManager() が（テスト・プラグイン経由等で）複数回
            # インスタンス化されると、ルートロガーに同一ハンドラが二重・三重に
            # 追加され、ログが多重出力されるうえ Windows では同じファイルへの
            # ハンドルが複数開いた状態でローテーションが PermissionError になる
            # (Qiita 既知の落とし穴)。マーカー名で既存ハンドラを検出して退避する。
            _FILE_NAME = "satin.rotating_file"
            _CONSOLE_NAME = "satin.console"

            root_logger = logging.getLogger()
            root_logger.setLevel(self.log_levels[self.current_level])
            existing_names = {h.name for h in root_logger.handlers}

            if _FILE_NAME not in existing_names:
                file_handler = logging.handlers.RotatingFileHandler(
                    self.log_dir / "satin.log",
                    maxBytes=self.max_bytes,
                    backupCount=self.backup_count,
                    encoding='utf-8'
                )
                file_handler.name = _FILE_NAME
                file_handler.setFormatter(formatter)
                root_logger.addHandler(file_handler)

            if _CONSOLE_NAME not in existing_names:
                console_handler = logging.StreamHandler()
                console_handler.name = _CONSOLE_NAME
                console_handler.setFormatter(formatter)
                root_logger.addHandler(console_handler)
            
            # ログファイル圧縮スレッドの開始
            self._compression_stop = threading.Event()
            self.compression_thread = threading.Thread(
                target=self._compress_old_logs, name="log-compression", daemon=True
            )
            self.compression_thread.start()
    
    def set_log_level(self, level: str) -> None:
        """ログレベルの設定"""
        if level in self.log_levels:
            self.current_level = level
            root_logger = logging.getLogger()
            root_logger.setLevel(self.log_levels[level])
            logger.info(f"ログレベルを {level} に変更しました")
    
    def stop(self, wait: bool = True) -> None:
        """圧縮スレッドを停止する。"""
        if hasattr(self, '_compression_stop'):
            self._compression_stop.set()
        if wait and hasattr(self, 'compression_thread') and self.compression_thread.is_alive():
            self.compression_thread.join(timeout=5)

    def _compress_old_logs(self) -> None:
        """古いログファイルの圧縮"""
        while not self._compression_stop.is_set():
            try:
                # .log.1 以降のファイルを検索
                for file in sorted(self.log_dir.glob("*.log.*")):
                    if not file.suffix.endswith(".gz"):
                        # ファイルを圧縮
                        with open(file, 'rb') as f_in:
                            with gzip.open(f'{file}.gz', 'wb') as f_out:
                                shutil.copyfileobj(f_in, f_out)
                        # 元のファイルを削除
                        file.unlink()
                        logger.info(f"ログファイルを圧縮しました: {file}")

                # 30分間隔で実行（stop()で即時起床）
                self._compression_stop.wait(1800)
            except Exception as e:
                logger.error(f"ログファイルの圧縮中にエラーが発生しました: {e}")
                self._compression_stop.wait(1800)
    
    def search_logs(self, keyword: str, start_date: str = None, end_date: str = None) -> List[Dict]:
        """
        ログの検索
        
        Args:
            keyword: 検索キーワード
            start_date: 検索開始日時（YYYY-MM-DD HH:MM:SS）
            end_date: 検索終了日時（YYYY-MM-DD HH:MM:SS）
            
        Returns:
            List[Dict]: 検索結果のリスト
        """
        results = []
        try:
            # 日付範囲の設定
            start_dt = datetime.strptime(start_date, "%Y-%m-%d %H:%M:%S") if start_date else None
            end_dt = datetime.strptime(end_date, "%Y-%m-%d %H:%M:%S") if end_date else None
            
            # ログファイルの検索
            for file in sorted(self.log_dir.glob("*.log*")):
                try:
                    # 圧縮ファイルの場合は解凍して検索
                    if file.suffix.endswith(".gz"):
                        with gzip.open(file, 'rt', encoding='utf-8') as f:
                            self._search_file(f, keyword, start_dt, end_dt, results)
                    else:
                        with open(file, 'rt', encoding='utf-8') as f:
                            self._search_file(f, keyword, start_dt, end_dt, results)
                except Exception as e:
                    # ログ機構自身の不調をデバッグ可能にするため exc_info を残す。
                    logger.error(f"ログファイルの検索中にエラーが発生しました: {e}", exc_info=True)

            return results
        except Exception as e:
            logger.error(f"ログ検索中にエラーが発生しました: {e}")
            return []
    
    def _search_file(self, file_obj, keyword: str, start_dt: datetime, end_dt: datetime, results: List):
        """ファイル内の検索実行"""
        for line in file_obj:
            try:
                # 日時を抽出
                timestamp = line.split(' - ')[0]
                log_dt = datetime.strptime(timestamp, "%Y-%m-%d %H:%M:%S")
                
                # 日付範囲のチェック
                if (start_dt and log_dt < start_dt) or (end_dt and log_dt > end_dt):
                    continue
                
                # キーワード検索
                if keyword.lower() in line.lower():
                    results.append({
                        "timestamp": timestamp,
                        "level": line.split(' - ')[2],
                        "message": line.split(' - ')[3].strip()
                    })
            except Exception:
                continue
    
    def analyze_logs(self, start_date: str = None, end_date: str = None) -> Dict:
        """
        ログの分析
        
        Args:
            start_date: 分析開始日時（YYYY-MM-DD HH:MM:SS）
            end_date: 分析終了日時（YYYY-MM-DD HH:MM:SS）
            
        Returns:
            Dict: 分析結果
        """
        analysis = {
            "total_logs": 0,
            "error_count": 0,
            "warning_count": 0,
            "info_count": 0,
            "debug_count": 0,
            "critical_count": 0,
            "top_errors": [],
            "performance_issues": []
        }
        
        try:
            start_dt = datetime.strptime(start_date, "%Y-%m-%d %H:%M:%S") if start_date else None
            end_dt = datetime.strptime(end_date, "%Y-%m-%d %H:%M:%S") if end_date else None

            # Accumulators shared across all files so every file's errors are
            # counted, not just the last file (the previous per-call local dicts
            # caused only the last file's data to survive in top_errors).
            error_counts: Dict[str, int] = {}
            performance_counts: Dict[str, int] = {}

            # ログファイルの分析
            for file in sorted(self.log_dir.glob("*.log*")):
                try:
                    # 圧縮ファイルの場合は解凍して分析
                    if file.suffix.endswith(".gz"):
                        with gzip.open(file, 'rt', encoding='utf-8') as f:
                            self._analyze_file(f, start_dt, end_dt, analysis, error_counts, performance_counts)
                    else:
                        with open(file, 'rt', encoding='utf-8') as f:
                            self._analyze_file(f, start_dt, end_dt, analysis, error_counts, performance_counts)
                except Exception as e:
                    # ログ機構自身の不調をデバッグ可能にするため exc_info を残す。
                    logger.error(f"ログファイルの分析中にエラーが発生しました: {e}", exc_info=True)

            # Compute top-5 after all files are processed so results aggregate
            # across the full set of log files.
            analysis["top_errors"] = sorted(
                error_counts.items(), key=lambda x: x[1], reverse=True
            )[:5]
            analysis["performance_issues"] = sorted(
                performance_counts.items(), key=lambda x: x[1], reverse=True
            )[:5]

            return analysis
        except Exception as e:
            logger.error(f"ログ分析中にエラーが発生しました: {e}")
            return analysis

    def _analyze_file(
        self,
        file_obj,
        start_dt: datetime,
        end_dt: datetime,
        analysis: Dict,
        error_counts: Dict,
        performance_counts: Dict,
    ):
        """ファイル内の分析実行"""
        for line in file_obj:
            try:
                # 日時を抽出
                timestamp = line.split(' - ')[0]
                log_dt = datetime.strptime(timestamp, "%Y-%m-%d %H:%M:%S")

                # 日付範囲のチェック
                if (start_dt and log_dt < start_dt) or (end_dt and log_dt > end_dt):
                    continue

                # ログレベルのカウント
                level = line.split(' - ')[2]
                count_key = f"{level.lower()}_count"
                analysis[count_key] = analysis.get(count_key, 0) + 1
                analysis["total_logs"] += 1

                # エラーの分析
                if level == "ERROR":
                    error_msg = line.split(' - ')[3].strip()
                    error_counts[error_msg] = error_counts.get(error_msg, 0) + 1

                # パフォーマンス問題の検出
                if "performance" in line.lower():
                    perf_msg = line.split(' - ')[3].strip()
                    performance_counts[perf_msg] = performance_counts.get(perf_msg, 0) + 1
            except Exception:
                continue
