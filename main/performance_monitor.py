"""
パフォーマンス監視システム
バージョン: 1.0.0
特徴:
- リアルタイムパフォーマンスモニタリング
- メモリ使用量監視
- CPU使用率監視
- ディスクIO監視
- ネットワークIO監視
- アラート通知機能
"""
import os
try:
    import psutil
except ImportError:
    psutil = None  # type: ignore
import logging
import math
import threading
import time
from datetime import datetime
from typing import Dict, Any
from config_manager import get_config_manager

logger = logging.getLogger(__name__)


def _finite_numeric_setting_or_default(value, default):
    """有限な数値設定だけを採用し、非有限値・非数値は既定値へ倒す。

    plugin 設定 JSON の 1e999/NaN/Infinity は inf/nan として読み込まれる。
    これらは truthy なので ``value or default`` では弾けず、nan/inf の閾値は
    比較を常に false にしてアラートを黙って無効化し、nan/inf の interval は
    time.sleep を例外で停止させる。falsy 値（None/0）は従来通り既定値扱い。
    """
    if not value:
        return default
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return default
    if isinstance(value, float) and not math.isfinite(value):
        return default
    return value


class PerformanceMonitor:
    """パフォーマンス監視クラス"""
    def __init__(self):
        """初期化"""
        self.config = get_config_manager()
        self.settings = self.config.get_plugin_config("performance_monitor")

        # Defaults — overridden below if plugin config is present
        self.interval = 5
        self.thresholds = {
            "memory": 80,
            "cpu": 90,
            "disk": 90,
            "network": 1_000_000,
        }
        self.alert_enabled = True
        self.alert_threshold = 3
        self.alert_count = 0
        self.last_alert = None
        self.monitor_thread = None
        self.running = False

        if self.settings:
            self.interval = _finite_numeric_setting_or_default(self.settings.get("interval"), 5)
            self.thresholds = {
                "memory": _finite_numeric_setting_or_default(self.settings.get("memory_threshold"), 80),
                "cpu": _finite_numeric_setting_or_default(self.settings.get("cpu_threshold"), 90),
                "disk": _finite_numeric_setting_or_default(self.settings.get("disk_threshold"), 90),
                "network": _finite_numeric_setting_or_default(self.settings.get("network_threshold"), 1_000_000),
            }
            _ae = self.settings.get("alert_enabled")
            self.alert_enabled = True if _ae is None else bool(_ae)
            self.alert_threshold = _finite_numeric_setting_or_default(self.settings.get("alert_threshold"), 3)
            
    def start_monitoring(self) -> None:
        """モニタリングを開始"""
        if not self.running:
            self.running = True
            self.monitor_thread = threading.Thread(target=self._monitor)
            self.monitor_thread.daemon = True
            self.monitor_thread.start()
            logger.info("パフォーマンス監視を開始しました")
    
    def stop_monitoring(self) -> None:
        """モニタリングを停止"""
        self.running = False
        if self.monitor_thread:
            # Bound the join so a sleeping interval doesn't hang the caller.
            self.monitor_thread.join(timeout=self.interval + 2)
            logger.info("パフォーマンス監視を停止しました")
    
    def _monitor(self) -> None:
        """モニタリングループ"""
        while self.running:
            try:
                # パフォーマンスデータの収集
                stats = self._collect_stats()
                
                # アラートチェック
                if self._check_alerts(stats):
                    self._send_alert(stats)
                
                # ログ記録
                self._log_stats(stats)
                
                time.sleep(self.interval)
            except Exception as e:
                logger.error(f"パフォーマンス監視中にエラーが発生しました: {e}")
                time.sleep(self.interval)
    
    def _collect_stats(self) -> Dict[str, Any]:
        """パフォーマンス統計を収集"""
        if psutil is None:
            return {}
        # disk_io_counters() returns None on platforms where the OS does not
        # expose per-disk I/O counters (e.g. some VMs / container runtimes).
        _disk_io = psutil.disk_io_counters()
        return {
            "timestamp": datetime.now().isoformat(),
            "memory": {
                "total": psutil.virtual_memory().total,
                "used": psutil.virtual_memory().used,
                "percent": psutil.virtual_memory().percent
            },
            "cpu": {
                "usage": psutil.cpu_percent(interval=1),
                "count": psutil.cpu_count()
            },
            "disk": {
                "io_read": getattr(_disk_io, 'read_bytes', 0),
                "io_write": getattr(_disk_io, 'write_bytes', 0),
                "percent": psutil.disk_usage('/').percent
            },
            "network": {
                "io_sent": psutil.net_io_counters().bytes_sent,
                "io_recv": psutil.net_io_counters().bytes_recv
            }
        }
    
    def _check_alerts(self, stats: Dict[str, Any]) -> bool:
        """アラート条件をチェック"""
        if not stats:
            return False
        alerts = []

        # メモリチェック
        if stats["memory"]["percent"] > self.thresholds["memory"]:
            alerts.append(f"メモリ使用率が{self.thresholds['memory']}%を超過")
        
        # CPUチェック
        if stats["cpu"]["usage"] > self.thresholds["cpu"]:
            alerts.append(f"CPU使用率が{self.thresholds['cpu']}%を超過")
        
        # ディスクチェック
        if stats["disk"]["percent"] > self.thresholds["disk"]:
            alerts.append(f"ディスク使用率が{self.thresholds['disk']}%を超過")
        
        # ネットワークチェック
        if stats["network"]["io_sent"] + stats["network"]["io_recv"] > self.thresholds["network"]:
            alerts.append(f"ネットワークIOが{self.thresholds['network']}bpsを超過")
        
        # アラート発生時
        if alerts:
            self.alert_count += 1
            if self.alert_count >= self.alert_threshold:
                return True
        else:
            self.alert_count = 0
        
        return False
    
    def _send_alert(self, stats: Dict[str, Any]) -> None:
        """アラートを送信"""
        if self.alert_enabled:
            message = f"パフォーマンス警告: {datetime.now().isoformat()}\n"
            message += f"メモリ: {stats['memory']['percent']}%\n"
            message += f"CPU: {stats['cpu']['usage']}%\n"
            message += f"ディスク: {stats['disk']['percent']}%\n"
            
            # アラート通知（プラットフォームに応じて）
            if os.name == 'nt':
                try:
                    import win10toast
                    toaster = win10toast.ToastNotifier()
                    toaster.show_toast(
                        "Satin Performance Alert",
                        message,
                        duration=10
                    )
                except ImportError:
                    logger.warning("win10toast not installed; falling back to console output")
                    print(f"\n警告: {message}")
            else:
                print(f"\n警告: {message}")
            
            self.last_alert = datetime.now()
            self.alert_count = 0
    
    def _log_stats(self, stats: Dict[str, Any]) -> None:
        """パフォーマンス統計をログに記録"""
        if not stats:
            return
        log_msg = f"パフォーマンス統計 - {stats['timestamp']}\n"
        log_msg += f"メモリ: {stats['memory']['percent']}%\n"
        log_msg += f"CPU: {stats['cpu']['usage']}%\n"
        log_msg += f"ディスク: {stats['disk']['percent']}%\n"
        log_msg += f"ネットワーク: {stats['network']['io_sent'] + stats['network']['io_recv']}bps\n"
        
        logger.info(log_msg)
