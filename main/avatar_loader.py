import os
import json
import logging
import tempfile

try:
    import tkinter as tk
    from tkinter import filedialog, messagebox, PhotoImage
except ImportError:
    tk = filedialog = messagebox = PhotoImage = None  # type: ignore
try:
    from PIL import Image, ImageTk
except ImportError:
    Image = ImageTk = None  # type: ignore

SUPPORTED_EXTS = [".vrm", ".fbx", ".glb", ".gltf"]
HISTORY_FILE = "avatar_history.json"
THUMBNAIL_SIZE = (80, 80)

logger = logging.getLogger(__name__)

# 選択したアバターを本体 3D GUI と共有するための永続ストア。未import時は
# 従来の cwd 相対 avatar_history.json 挙動へフォールバックする。
try:
    import avatar_model_store as _store
except ImportError:  # pragma: no cover - defensive
    _store = None  # type: ignore


def _write_history_file(path, history):
    dest = os.path.abspath(path)
    _dir = os.path.dirname(dest) or "."
    os.makedirs(_dir, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=_dir, suffix=".tmp")
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as f:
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


def _mirror_fallback_history(history):
    if _store is None:
        return

    def write_one(getter_name):
        get_path = getattr(_store, getter_name, None)
        if not callable(get_path):
            return False
        mirror_path = None
        try:
            mirror_path = get_path()
            if not isinstance(mirror_path, str) or not mirror_path:
                raise ValueError("invalid fallback history path")
            if os.path.abspath(mirror_path) == os.path.abspath(HISTORY_FILE):
                return False
            _write_history_file(mirror_path, history)
            return True
        except Exception as e:
            logger.warning(
                "Avatar history fallback mirror write to %s failed; "
                "cross-directory recovery may be unavailable: %s",
                mirror_path if mirror_path is not None else "<unknown>",
                e,
            )
            return False

    if not write_one("fallback_history_path"):
        write_one("last_resort_fallback_history_path")


class AvatarLoaderApp:
    def __init__(self, root):
        self.root = root
        self.root.title("外部アバター読み込み - Satin")
        self.avatar_path = tk.StringVar()
        tk.Label(root, text="アバターファイルを選択:").pack(padx=10, pady=5)
        entry = tk.Entry(root, textvariable=self.avatar_path, width=50)
        entry.pack(padx=10, pady=5)
        try:
            entry.drop_target_register('DND_Files')
            entry.dnd_bind('<<Drop>>', self.on_drop)
        except AttributeError:
            pass  # tkinterdnd2 not available; drag-and-drop silently disabled
        tk.Button(root, text="ファイル選択", command=self.browse).pack(padx=10, pady=5)
        tk.Button(root, text="読み込み", command=self.load_avatar).pack(padx=10, pady=10)
        self.status = tk.Label(root, text="", fg="blue")
        self.status.pack(padx=10, pady=5)
        self.thumb_label = tk.Label(root)
        self.thumb_label.pack(padx=10, pady=5)
        tk.Label(root, text="最近使ったアバター:").pack(padx=10, pady=(15,2))
        self.history_list = tk.Listbox(root, width=60, height=3)
        self.history_list.pack(padx=10, pady=2)
        self.history_list.bind('<<ListboxSelect>>', self.select_history)
        self.load_history()

    def browse(self):
        f = filedialog.askopenfilename(
            title="アバターファイルを選択",
            filetypes=[("Avatar Files", "*.vrm *.fbx *.glb *.gltf")]
        )
        if f:
            self.avatar_path.set(f)
            self.show_thumbnail(f)

    def on_drop(self, event):
        files = self.root.tk.splitlist(event.data)
        if files:
            self.avatar_path.set(files[0])
            self.show_thumbnail(files[0])

    def load_avatar(self):
        path = self.avatar_path.get()
        if not path or not os.path.isfile(path):
            messagebox.showerror("エラー", "有効なファイルを選択してください")
            return
        ext = os.path.splitext(path)[1].lower()
        if ext not in SUPPORTED_EXTS:
            messagebox.showerror("エラー", f"対応拡張子: {', '.join(SUPPORTED_EXTS)}")
            return
        self.status.config(text=f"アバター読み込み成功: {os.path.basename(path)}", fg="green")
        self.show_thumbnail(path)
        self.add_history(path)
        print(f"[INFO] Avatar loaded: {path}")

    def show_thumbnail(self, path):
        ext = os.path.splitext(path)[1].lower()
        thumb = None
        if ext in [".png", ".jpg", ".jpeg"]:
            try:
                img = Image.open(path)
                img.thumbnail(THUMBNAIL_SIZE)
                thumb = ImageTk.PhotoImage(img)
            except Exception:
                thumb = None
        if thumb:
            self.thumb_label.config(image=thumb)
            self.thumb_label.image = thumb
        else:
            self.thumb_label.config(image='', text='[No Preview]')

    def load_history(self):
        # 共有ストア経由で読み込み、本体 3D GUI と同じ履歴を参照する。
        if _store is not None:
            try:
                self.history = _store.load_history()
                self.update_history_list()
                return
            except Exception as e:
                logger.warning(
                    "Shared avatar history store load failed; falling back to %s: %s",
                    os.path.abspath(HISTORY_FILE),
                    e,
                )
        else:
            logger.warning(
                "Shared avatar history store is unavailable; falling back to %s",
                os.path.abspath(HISTORY_FILE),
            )
        self.history = []
        if os.path.exists(HISTORY_FILE):
            try:
                with open(HISTORY_FILE, encoding='utf-8') as f:
                    data = json.load(f)
                # 破損ファイルが list 以外（dict/str 等）でも後続の
                # add_history().insert() が壊れないよう list のみ採用する
                self.history = []
                if isinstance(data, list):
                    for item in data:
                        if isinstance(item, str):
                            self.history.append(item)
                        else:
                            logger.warning(
                                "Dropping non-string avatar history entry from %s: %r",
                                HISTORY_FILE,
                                item,
                            )
            except Exception:
                self.history = []
        self.update_history_list()

    def add_history(self, path):
        # 共有ストアへ保存すると、次回の本体 3D GUI 起動でこのアバターが
        # 描画されるようになる。
        if _store is not None:
            try:
                self.history = _store.save_selection(path)
                self.update_history_list()
                return
            except Exception as e:
                logger.warning(
                    "Shared avatar history store save failed; falling back to %s: %s",
                    os.path.abspath(HISTORY_FILE),
                    e,
                )
        else:
            logger.warning(
                "Shared avatar history store is unavailable; falling back to %s",
                os.path.abspath(HISTORY_FILE),
            )
        if path in self.history:
            self.history.remove(path)
        self.history.insert(0, path)
        self.history = self.history[:5]
        _mirror_fallback_history(self.history)
        _write_history_file(HISTORY_FILE, self.history)
        self.update_history_list()

    def update_history_list(self):
        self.history_list.delete(0, tk.END)
        for h in self.history:
            self.history_list.insert(tk.END, h)

    def select_history(self, event):
        sels = self.history_list.curselection()
        if sels:
            path = self.history_list.get(sels[0])
            self.avatar_path.set(path)
            self.show_thumbnail(path)

if __name__ == "__main__":
    if tk is None:
        print("tkinter が未インストールです。pip install tk でインストールしてください。")
        raise SystemExit(1)
    try:
        import tkinterdnd2 as tkdnd
        tk.Tk = tkdnd.TkinterDnD.Tk
    except ImportError:
        pass
    root = tk.Tk()
    app = AvatarLoaderApp(root)
    root.mainloop()
