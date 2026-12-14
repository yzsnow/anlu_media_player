# -*- coding: utf-8 -*-
"""
FPGA 多媒体播放器 素材工具 (图形界面)

把同目录下几个命令行脚本的功能集中到一个窗口里:
  图片   : 任意图片 -> 24bit BMP (默认 640x400, 输出分辨率可自定义; 拉伸 / 裁剪铺满 / 补黑边), 可调整播放顺序
           (FPGA 放大成 1280x800 输出, 16:10 显示器全屏无黑边)
           每次转换输出到新的子目录 输出/图片/<宽x高>_<日期_时间>/, 文件名 01_原名_<宽x高>.bmp, 不覆盖以前的结果
  音乐   : 任意 WAV (装有 ffmpeg 时也可 mp3/flac) -> 16bit PCM WAV, 可试听
           输出到 输出/音乐/<原名>_<采样率>Hz_<单声道|立体声>.wav, 重名时加 _2 _3 ..., 不覆盖; 写卡时改名为 MUSIC.WAV
  字幕   : UTF-8 文本 -> SUB.TXT + SUB.FNT, 按 FPGA 显示效果实时预览
           每次生成输出到新的子目录 输出/字幕/<日期_时间>/, 不覆盖以前的结果
  所有转换结果统一放在 输出/ 下 (图片 / 音乐 / 字幕 三个子目录), 写入 TF 卡页面默认取各自最近一次的结果
  写入TF卡: 清空 TF 卡并写入 IMG01~16.BMP / MUSIC.WAV / SUB.TXT / SUB.FNT

只依赖 Python 3.8+ 自带的 tkinter 和 Pillow (pip install Pillow).
用法: python media_tool_gui.py   (Windows 下也可双击 media_tool_gui.bat)
"""
import os
import re
import sys
import time
import queue
import string
import threading
import traceback

import tkinter as tk
from tkinter import ttk, filedialog, messagebox, font as tkfont
from tkinter.scrolledtext import ScrolledText

# 界面配色 (浅色卡片风格)
C_BG = "#EEF1F6"          # 窗口底色
C_CARD = "#FFFFFF"        # 页面 / 卡片
C_BORDER = "#D9DEE7"
C_TEXT = "#1F2937"
C_SUB = "#6B7280"         # 提示文字
C_ACCENT = "#2563EB"
C_ACCENT_H = "#1D4ED8"
C_ACCENT_P = "#1E40AF"
C_SEL = "#DBE7FF"         # 选中行
C_BTN = "#F3F5F9"
C_BTN_H = "#E5EAF2"
C_OK = "#16A34A"
C_ERR = "#DC2626"
C_NAV = "#F6F7F9"         # 左侧导航
C_NAV_H = "#ECEEF2"       # 导航悬停
UI_FONT = "Microsoft YaHei UI"
ICON_FONT = "Segoe Fluent Icons"
# 页面: 导航名, (未用), 标题, 副标题; 图标见 ICONS (Segoe Fluent Icons)
ICONS = [chr(0xE91B), chr(0xE8D6), chr(0xE7F0), chr(0xE7F1)]   # 图片 / 音乐 / 字幕 / TF 卡
PAGE_INFO = [
    ("图片", "", "图片转换", "任意图片转 24 位 BMP, 每张图片的分辨率、缩放、锐化和播放时长各自独立"),
    ("音乐", "", "音乐转换", "转成 FPGA 可直接播放的 PCM WAV, 可试听"),
    ("字幕", "", "滚动字幕", "生成 SUB.TXT 与 16x16 点阵字库 SUB.FNT, 按 FPGA 效果实时预览"),
    ("写入TF卡", "", "写入 TF 卡", "按播放列表写入图片、音乐和字幕, 自动生成 PLAY.CFG"),
]


def ease_out(t):
    return 1 - (1 - t) ** 3


def mix(c1, c2, t):
    """两种 #RRGGBB 颜色按 t (0~1) 混合"""
    a = [int(c1[i:i + 2], 16) for i in (1, 3, 5)]
    b = [int(c2[i:i + 2], 16) for i in (1, 3, 5)]
    return "#%02X%02X%02X" % tuple(round(x + (y - x) * t) for x, y in zip(a, b))


class Pages(ttk.Frame):
    """代替 ttk.Notebook 的页面容器 (无页签, 由左侧导航切换), 切换时新页面从右侧滑入.
    保留 Notebook 用到的接口: add / tabs / select / index("current") / <<NotebookTabChanged>>"""

    def __init__(self, master, app):
        super().__init__(master, style="Main.TFrame")
        self.app = app
        self.items = []
        self.cur = None

    def add(self, child, text=""):
        self.items.append(child)
        if self.cur is None:
            self.cur = child
            child.place(x=0, y=0, relwidth=1, relheight=1)

    def tabs(self):
        return [str(c) for c in self.items]

    def index(self, what):
        return self.items.index(self.cur) if what == "current" else self.tabs().index(str(what))

    def select(self, what=None):
        if what is None:
            return str(self.cur)
        new = self.items[what] if isinstance(what, int) else self.nametowidget(str(what))
        if new is self.cur:
            return
        old, self.cur = self.cur, new
        dx = int(36 * self.app.k)
        new.place(x=dx, y=0, relwidth=1, relheight=1)
        new.lift()
        old.place_forget()
        self.app.animate("page", 220, lambda t: new.place_configure(x=round(dx * (1 - ease_out(t)))))
        self.event_generate("<<NotebookTabChanged>>")

try:
    from PIL import Image, ImageTk
except ImportError:
    tk.Tk().withdraw()
    messagebox.showerror("缺少依赖", "需要 Pillow, 请先执行:\n\npip install Pillow")
    sys.exit(1)

HERE = os.path.dirname(os.path.abspath(__file__))
OUT_ROOT = os.path.join(HERE, "输出")                 # 所有转换结果
IMG_ROOT = os.path.join(OUT_ROOT, "图片")             # 每次转换一个子目录 <宽x高>_<日期_时间>
WAV_ROOT = os.path.join(OUT_ROOT, "音乐")             # <原名>_<采样率>Hz_<声道>.wav
SUB_ROOT = os.path.join(OUT_ROOT, "字幕")             # 每次生成一个子目录 <日期_时间>, 内含 SUB.TXT / SUB.FNT
sys.path.insert(0, HERE)
import convert_images_to_bmp as cimg      # noqa: E402
import convert_wav as cwav                # noqa: E402
import make_subtitle as msub              # noqa: E402
import sync_to_sd as ssd                  # noqa: E402

try:
    import winsound
except ImportError:
    winsound = None

FONT_ROM = os.path.join(HERE, "..", "..", "src", "user_source", "hdl_source", "player", "osd_font_rom.v")
IMG_TYPES = [("图片", " ".join("*" + e for e in cimg.SUPPORTED_FORMATS)), ("所有文件", "*.*")]
RATES = ["48000", "44100", "32000", "22050", "16000", "11025", "8000", "保持原采样率"]
KEEP_RATE = RATES[-1]
FIT_NAMES = {"stretch": "拉伸铺满 (可能变形)", "crop": "等比放大, 居中裁剪", "pad": "等比缩小, 补黑边"}
FIT_SHORT = {"stretch": "拉伸", "crop": "裁剪铺满", "pad": "补黑边"}
ORIG = "原图分辨率"          # 分辨率选项: 每张图保持自己的原始分辨率


def orig_size(p):
    """图片的原始分辨率 (按 EXIF 方向旋正后); 宽或高超过 FPGA 能读的 4096 时等比缩小到 4096 以内"""
    with Image.open(p) as im:
        w, h = im.size
        try:
            if im.getexif().get(0x0112) in (5, 6, 7, 8):
                w, h = h, w
        except Exception:
            pass
    s = min(1.0, ssd.BMP_MAX / max(w, h))
    return (max(ssd.BMP_MIN, min(ssd.BMP_MAX, round(w * s))),
            max(ssd.BMP_MIN, min(ssd.BMP_MAX, round(h * s))))


def latest_dir(root):
    """root 下最近修改的含 BMP 的子目录 (每次图片转换一个); 没有时返回 root 本身 (兼容旧版直接输出的 BMP)"""
    try:
        subs = [os.path.join(root, n) for n in os.listdir(root)]
        subs = [d for d in subs if os.path.isdir(d) and any(x.lower().endswith(".bmp") for x in os.listdir(d))]
    except OSError:
        return root
    return max(subs, key=os.path.getmtime) if subs else root


def latest_file(root, ext, fallback):
    """root 下最近修改的 ext 文件; 没有时返回 fallback"""
    try:
        fs = [os.path.join(root, n) for n in os.listdir(root) if n.lower().endswith(ext)]
    except OSError:
        fs = []
    return max(fs, key=os.path.getmtime) if fs else fallback


def latest_sub(root):
    """root 下最近修改的含 SUB.TXT 的子目录; 没有时返回 root 本身"""
    try:
        subs = [os.path.join(root, n) for n in os.listdir(root)]
        subs = [d for d in subs if os.path.isfile(os.path.join(d, "SUB.TXT"))]
    except OSError:
        return root
    return max(subs, key=os.path.getmtime) if subs else root


def open_folder(path):
    """在资源管理器中打开目录 (不存在时先建立)"""
    try:
        os.makedirs(path, exist_ok=True)
        os.startfile(path)
    except (OSError, AttributeError) as e:
        messagebox.showerror("打开文件夹", str(e))


def unique_path(p):
    """p 已存在时在扩展名前加 _2, _3 ..., 不覆盖已有文件 / 目录"""
    base, ext = os.path.splitext(p)
    n = 2
    while os.path.exists(p):
        p = f"{base}_{n}{ext}"
        n += 1
    return p


def human(n):
    if n >= 1048576:
        return f"{n / 1048576:.1f} MB"
    return f"{n / 1024:.0f} KB" if n >= 1024 else f"{n} B"


EXTRA_FONTS = ["simkai.ttf", "simfang.ttf", "Deng.ttf", "Dengb.ttf", "msyhbd.ttc", "STSONG.TTF", "STKAITI.TTF"]


def load_ascii_rom(log):
    """从 osd_font_rom.v 读取 FPGA 内置 ASCII 字库, 返回 128 个 16 行字模; 读不到时用 Pillow 默认字体近似"""
    glyphs = [bytearray(16) for _ in range(128)]
    try:
        with open(FONT_ROM, encoding="utf-8") as f:
            for line in f:
                m = re.match(r"\s*13'h([0-9a-fA-F]+):\s*q\s*<=\s*8'h([0-9a-fA-F]+);", line)
                if m:
                    a = int(m.group(1), 16)
                    if a < 128 * 16:
                        glyphs[a >> 4][a & 15] = int(m.group(2), 16)
        return glyphs
    except OSError:
        log(f"[提示] 找不到 {os.path.normpath(FONT_ROM)}, ASCII 预览使用近似字体")
    from PIL import ImageDraw, ImageFont
    font = ImageFont.load_default()
    for c in range(0x21, 0x7F):
        im = Image.new("1", (8, 16), 0)
        ImageDraw.Draw(im).text((1, 2), chr(c), fill=1, font=font)
        glyphs[c] = bytearray(sum(0x80 >> x for x in range(8) if im.getpixel((x, r))) for r in range(16))
    return glyphs


def glyph_rows(code, fnt, ascii_rom):
    """与 video_compositor 一致: <0x20 显示空格, 0x20~0x7F 内置字库, 0x80~0xFF 用户字库"""
    if code >= 0x80:
        return fnt[(code - 0x80) * 16:(code - 0x80) * 16 + 16]
    if code < 0x20:
        return ascii_rom[0x20]
    return ascii_rom[code]


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("FPGA 多媒体播放器 素材工具")
        self.k = max(1.0, self.winfo_fpixels("1i") / 96.0)     # 高分屏缩放系数
        sw, sh = self.winfo_screenwidth(), self.winfo_screenheight()
        self.geometry(f"{min(int(1200 * self.k), sw - 40)}x{min(int(860 * self.k), sh - 80)}")
        self.minsize(min(int(1040 * self.k), sw - 40), min(int(520 * self.k), sh - 80))
        self.msgq = queue.Queue()
        self.busy = False

        # 各页面的输出位置 (每次转换生成新的子目录 / 文件, 不覆盖); 写入 TF 卡页面默认取最近一次的结果
        self.img_out = tk.StringVar(value=IMG_ROOT)
        self.wav_dir = tk.StringVar(value=WAV_ROOT)
        self.sd_img = tk.StringVar(value=latest_dir(IMG_ROOT))
        self.sd_wav = tk.StringVar(value=latest_file(WAV_ROOT, ".wav", ""))
        self.sub_out = tk.StringVar(value=SUB_ROOT)

        self.apply_theme()
        self.anims = {}                         # 动画 key -> after id
        self.page_view = {}                     # 页面 -> (canvas, inner)
        self.secs = {}                          # 页序号 -> 分区收纳信息 (sec_area)

        # 左侧导航 (一级: 页面, 二级: 页面内的分区)
        self.nav = tk.Canvas(self, width=int(196 * self.k), bg=C_NAV, highlightthickness=0, borderwidth=0)
        self.nav.pack(side=tk.LEFT, fill=tk.Y)
        tk.Frame(self, bg=C_BORDER, width=1).pack(side=tk.LEFT, fill=tk.Y)

        main = ttk.Frame(self, style="Main.TFrame")
        main.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

        # 底部: 状态栏 + 可展开的日志抽屉 (先 pack, 窗口缩小时不被挤掉)
        self.status = tk.StringVar(value="就绪")
        self.last_log = tk.StringVar()
        bar = ttk.Frame(main, style="Main.TFrame", padding=(20, 6, 16, 8))
        bar.pack(side=tk.BOTTOM, fill=tk.X)
        self.log_btn = ttk.Button(bar, text="日志  ▴", style="Link.TButton", command=self.log_toggle)
        self.log_btn.pack(side=tk.LEFT)
        ttk.Label(bar, textvariable=self.status, style="Bar.TLabel").pack(side=tk.LEFT, padx=(10, 0))
        self.prog = ttk.Progressbar(bar, length=int(200 * self.k), mode="determinate")
        self.prog.pack(side=tk.RIGHT, pady=2)
        ttk.Label(bar, textvariable=self.last_log, style="Bar.TLabel", width=1).pack(
            side=tk.LEFT, fill=tk.X, expand=True, padx=12)

        self.log_h = int(130 * self.k)
        self.log_drawer = tk.Frame(main, bg=C_CARD, height=0, highlightthickness=0)
        self.log_drawer.pack_propagate(False)
        tk.Frame(self.log_drawer, bg=C_BORDER, height=1).pack(fill=tk.X)
        self.log_box = ScrolledText(self.log_drawer, height=4, state=tk.DISABLED, font=("Consolas", 9),
                                    bg="#F8FAFC", fg="#334155", relief=tk.FLAT, borderwidth=0,
                                    highlightthickness=0, padx=14, pady=6)
        self.log_box.pack(fill=tk.BOTH, expand=True)
        self.log_open = False

        # 页面标题 + 页面
        th = ttk.Frame(main, style="Main.TFrame", padding=(24, 16, 24, 6))
        th.pack(fill=tk.X)
        self.page_title = ttk.Label(th, style="PageTitle.TLabel")
        self.page_title.pack(anchor=tk.W)
        self.page_sub = ttk.Label(th, style="PageSub.TLabel")
        self.page_sub.pack(anchor=tk.W, pady=(2, 0))
        self.nb = Pages(main, self)
        self.nb.pack(fill=tk.BOTH, expand=True, padx=(16, 8))

        self.build_image_tab()
        self.build_music_tab()
        self.build_sub_tab()
        self.build_sync_tab()
        self.nav_init()
        self.after(100, self.poll)
        self.log("TF 卡要求: FAT32; 图片 / 音乐 / 字幕分别放 IMG / MUSIC / SUB 文件夹, 根目录 PLAY.CFG 为播放顺序和每张秒数 "
                 "(“写入TF卡”页自动生成; 旧版全部放根目录也可). BMP 任意分辨率 16~4096, 最多 16 张, 640x400 加载最快")

    # ------------------------------------------------------------------ 公共
    def apply_theme(self):
        """统一的扁平浅色主题: 基于 clam, 页面白色卡片, 蓝色强调色; 主要操作按钮用 Big.TButton (蓝底白字)"""
        for name, size in (("TkDefaultFont", 9), ("TkTextFont", 9), ("TkMenuFont", 9),
                           ("TkHeadingFont", 9), ("TkTooltipFont", 9)):
            try:
                tkfont.nametofont(name).configure(family=UI_FONT, size=size)
            except tk.TclError:
                pass
        self.configure(bg=C_CARD)
        st = ttk.Style(self)
        st.theme_use("clam")
        pad = max(1, round(self.k))
        st.configure(".", background=C_CARD, foreground=C_TEXT, font=(UI_FONT, 9),
                     bordercolor=C_BORDER, lightcolor=C_CARD, darkcolor=C_CARD,
                     troughcolor="#E6EAF0", focuscolor=C_ACCENT,
                     selectbackground=C_SEL, selectforeground=C_TEXT,
                     fieldbackground=C_CARD, insertcolor=C_TEXT)
        st.map(".", foreground=[("disabled", "#A0A7B4")])

        # 窗口骨架: 左侧浅灰导航, 右侧白色主区
        st.configure("Main.TFrame", background=C_CARD)
        st.configure("PageTitle.TLabel", background=C_CARD, foreground=C_TEXT, font=(UI_FONT, 15, "bold"))
        st.configure("PageSub.TLabel", background=C_CARD, foreground=C_SUB, font=(UI_FONT, 9))
        st.configure("Bar.TLabel", background=C_CARD, foreground=C_SUB, font=(UI_FONT, 9))

        # 分组: 极浅的细边框, 标题用灰色小字, 不抢内容
        st.configure("TLabelframe", background=C_CARD, bordercolor="#E7EAF0", relief=tk.SOLID,
                     borderwidth=1, padding=(10, 4, 10, 8))
        st.configure("TLabelframe.Label", background=C_CARD, foreground=C_SUB, font=(UI_FONT, 9, "bold"))
        st.configure("Hint.TLabel", foreground=C_SUB, font=(UI_FONT, 9))
        st.configure("Info.TLabel", foreground=C_ACCENT, font=(UI_FONT, 9))

        # 按钮: 次要操作为白底细边框, 主要操作蓝色; Link 为无边框文字按钮
        st.configure("TButton", background="#F6F7F9", foreground=C_TEXT, bordercolor="#DCE1E8",
                     lightcolor="#F6F7F9", darkcolor="#F6F7F9", relief=tk.FLAT, padding=(10, 3), focusthickness=0)
        st.map("TButton",
               background=[("pressed", "#E2E7EE"), ("active", "#EDF0F4"), ("disabled", "#F6F7F9")],
               lightcolor=[("pressed", "#E2E7EE"), ("active", "#EDF0F4")],
               darkcolor=[("pressed", "#E2E7EE"), ("active", "#EDF0F4")],
               bordercolor=[("focus", C_ACCENT), ("active", "#BFC7D3")],
               foreground=[("disabled", "#B0B6C0")])
        st.configure("Big.TButton", background=C_ACCENT, foreground="#FFFFFF", bordercolor=C_ACCENT,
                     lightcolor=C_ACCENT, darkcolor=C_ACCENT, padding=(22, 6), font=(UI_FONT, 10, "bold"))
        st.map("Big.TButton",
               background=[("disabled", "#9DB7F0"), ("pressed", C_ACCENT_P), ("active", C_ACCENT_H)],
               lightcolor=[("pressed", C_ACCENT_P), ("active", C_ACCENT_H)],
               darkcolor=[("pressed", C_ACCENT_P), ("active", C_ACCENT_H)],
               bordercolor=[("pressed", C_ACCENT_P), ("active", C_ACCENT_H)],
               foreground=[("disabled", "#F1F5FF")])
        st.configure("Link.TButton", background=C_CARD, foreground=C_SUB, bordercolor=C_CARD,
                     lightcolor=C_CARD, darkcolor=C_CARD, padding=(6, 1), font=(UI_FONT, 9))
        st.map("Link.TButton", foreground=[("active", C_ACCENT)], background=[("active", "#F3F6FB")],
               lightcolor=[("active", "#F3F6FB")], darkcolor=[("active", "#F3F6FB")],
               bordercolor=[("active", "#F3F6FB")])

        # 输入框 / 下拉框 / 数字框: 白底细边框, 获得焦点时蓝框
        for w in ("TEntry", "TCombobox", "TSpinbox"):
            st.configure(w, fieldbackground=C_CARD, background=C_BTN, bordercolor=C_BORDER,
                         lightcolor=C_CARD, darkcolor=C_CARD, arrowcolor=C_SUB, padding=(5, 2),
                         arrowsize=int(13 * self.k))
            st.map(w, bordercolor=[("focus", C_ACCENT)], lightcolor=[("focus", C_ACCENT)],
                   fieldbackground=[("readonly", C_CARD), ("disabled", "#F3F4F6")],
                   background=[("active", C_BTN_H)], arrowcolor=[("disabled", "#B8BEC9")])
        st.map("TCombobox", selectbackground=[("readonly", C_CARD)], selectforeground=[("readonly", C_TEXT)])
        self.option_add("*TCombobox*Listbox.background", C_CARD)
        self.option_add("*TCombobox*Listbox.selectBackground", C_SEL)
        self.option_add("*TCombobox*Listbox.selectForeground", C_TEXT)
        self.option_add("*TCombobox*Listbox.font", (UI_FONT, 10))

        # 勾选框 / 单选框
        for w in ("TCheckbutton", "TRadiobutton"):
            st.configure(w, background=C_CARD, indicatorbackground=C_CARD, indicatorforeground="#FFFFFF",
                         indicatormargin=(0, 0, 6, 0), indicatorsize=int(15 * self.k), padding=(0, 2),
                         focusthickness=0)
            st.map(w, indicatorbackground=[("disabled", "#F3F4F6"), ("selected", C_ACCENT), ("active", "#EEF3FF")],
                   background=[("active", C_CARD)],
                   upperbordercolor=[("selected", C_ACCENT)], lowerbordercolor=[("selected", C_ACCENT)])

        # 表格
        st.configure("Treeview", background=C_CARD, fieldbackground=C_CARD, bordercolor=C_BORDER,
                     lightcolor=C_CARD, darkcolor=C_CARD, rowheight=int(24 * self.k))
        st.map("Treeview", background=[("selected", C_SEL)], foreground=[("selected", C_TEXT)])
        st.configure("Treeview.Heading", background="#F5F7FA", foreground=C_SUB, relief=tk.FLAT,
                     bordercolor=C_BORDER, lightcolor="#F5F7FA", darkcolor="#F5F7FA",
                     font=(UI_FONT, 9, "bold"), padding=(6, 4))
        st.map("Treeview.Heading", background=[("active", "#ECEFF4")])

        # 滚动条 / 进度条 / 滑块
        for o in ("Vertical", "Horizontal"):        # 细滚动条, 去掉两端箭头
            st.configure(f"{o}.TScrollbar", background="#D3D9E2", troughcolor=C_CARD, bordercolor=C_CARD,
                         lightcolor="#D3D9E2", darkcolor="#D3D9E2", gripcount=0, arrowsize=int(9 * self.k))
            st.map(f"{o}.TScrollbar", background=[("active", "#AEB8C7")],
                   lightcolor=[("active", "#AEB8C7")], darkcolor=[("active", "#AEB8C7")])
            st.layout(f"{o}.TScrollbar", [(f"{o}.Scrollbar.trough", {"sticky": "nswe", "children": [
                (f"{o}.Scrollbar.thumb", {"expand": "1", "sticky": "nswe"})]})])
        st.configure("Horizontal.TProgressbar", background=C_ACCENT, troughcolor="#DDE3EC",
                     bordercolor=C_CARD, lightcolor=C_ACCENT, darkcolor=C_ACCENT, thickness=int(6 * self.k))
        st.configure("Horizontal.TScale", background=C_ACCENT, troughcolor="#DDE3EC", bordercolor=C_CARD,
                     lightcolor=C_ACCENT, darkcolor=C_ACCENT, sliderthickness=int(14 * self.k),
                     sliderlength=int(14 * self.k), borderwidth=pad)
        st.map("Horizontal.TScale", background=[("active", C_ACCENT_H)])

        self.theme_images(st)

        # 原生 tk 控件 (列表框 / 文本框)
        for k, v in (("background", C_CARD), ("foreground", C_TEXT), ("selectBackground", C_SEL),
                     ("selectForeground", C_TEXT), ("relief", "flat"), ("borderWidth", 0),
                     ("highlightThickness", 1), ("highlightBackground", C_BORDER),
                     ("highlightColor", C_ACCENT)):
            self.option_add(f"*Listbox.{k}", v)
            self.option_add(f"*Text.{k}", v)
        self.option_add("*Text.insertBackground", C_TEXT)

    def theme_images(self, st):
        """勾选框 / 单选框 / 滑块用图片元素绘制 (clam 自带的是叉号和条纹方块). 先 4 倍尺寸画再缩小, 边缘平滑"""
        from PIL import ImageDraw
        k, ss = self.k, 4
        self._ui_imgs = []

        def mk(w, h, draw):
            im = Image.new("RGBA", (w * ss, h * ss), (0, 0, 0, 0))
            draw(ImageDraw.Draw(im), ss)
            ph = ImageTk.PhotoImage(im.resize((w, h), Image.LANCZOS))
            self._ui_imgs.append(ph)
            return ph

        n = int(16 * k)
        gap = int(6 * k)

        def box(fill, line, check, rad):
            def d(dr, s):
                lw = max(1, round(k)) * s
                if rad:
                    dr.ellipse((s, s, (n - 1) * s, (n - 1) * s), fill=fill, outline=line, width=lw)
                    if check:
                        r = n * s * 0.22
                        c = n * s / 2
                        dr.ellipse((c - r, c - r, c + r, c + r), fill="#FFFFFF")
                else:
                    dr.rounded_rectangle((s, s, (n - 1) * s, (n - 1) * s), radius=int(4 * k * s),
                                         fill=fill, outline=line, width=lw)
                    if check:
                        p = [(0.27, 0.52), (0.44, 0.69), (0.74, 0.34)]
                        dr.line([(x * n * s, y * n * s) for x, y in p], fill="#FFFFFF",
                                width=int(2.2 * k * s), joint="curve")
            return mk(n + gap, n, d)

        for kind, rad in (("check", False), ("radio", True)):
            off = box(C_CARD, "#AEB6C4", False, rad)
            hov = box("#EEF3FF", C_ACCENT, False, rad)
            on = box(C_ACCENT, C_ACCENT, True, rad)
            on_h = box(C_ACCENT_H, C_ACCENT_H, True, rad)
            dis = box("#F3F4F6", "#D1D5DB", False, rad)
            dis_on = box("#9DB7F0", "#9DB7F0", True, rad)
            st.element_create(f"Mod.{kind}", "image", off,
                              ("disabled", "selected", dis_on), ("disabled", dis),
                              ("selected", "active", on_h), ("selected", on), ("active", hov),
                              sticky="")
        st.layout("TCheckbutton", [("Checkbutton.padding", {"sticky": "nswe", "children": [
            ("Mod.check", {"side": "left", "sticky": ""}),
            ("Checkbutton.label", {"side": "left", "sticky": "w"})]})])
        st.layout("TRadiobutton", [("Radiobutton.padding", {"sticky": "nswe", "children": [
            ("Mod.radio", {"side": "left", "sticky": ""}),
            ("Radiobutton.label", {"side": "left", "sticky": "w"})]})])

        # 滑块: 细圆角轨道 + 白底蓝边圆形拇指
        t = int(18 * k)

        def thumb(line):
            def d(dr, s):
                dr.ellipse((s, s, (t - 1) * s, (t - 1) * s), fill="#FFFFFF", outline=line,
                           width=int(2.5 * k * s))
            return mk(t, t, d)

        def trough(dr, s):
            h = int(4 * k) * s
            y = (t * s - h) // 2
            dr.rounded_rectangle((0, y, t * 2 * s - 1, y + h), radius=h // 2, fill="#D5DCE6")
        tr = mk(t * 2, t, trough)
        st.element_create("Mod.trough", "image", tr, border=(t // 2, 0), sticky="ew")
        st.element_create("Mod.slider", "image", thumb(C_ACCENT),
                          ("pressed", thumb(C_ACCENT_P)), ("active", thumb(C_ACCENT_H)), sticky="")
        st.layout("Horizontal.TScale", [("Mod.trough", {"sticky": "nswe", "children": [
            ("Mod.slider", {"side": "left", "sticky": ""})]})])
        st.configure("Horizontal.TScale", background=C_CARD)

    def page(self, text, padding):
        """新建一个可上下滚动的页面, 返回放内容的 Frame.
        内容比可见区域矮时撑满 (列表等仍可随窗口伸缩), 比可见区域高时出现滚动条, 鼠标滚轮滚动页面"""
        outer = ttk.Frame(self.nb, style="Main.TFrame")
        self.nb.add(outer, text=text.strip())
        cv = tk.Canvas(outer, highlightthickness=0, borderwidth=0, bg=C_CARD)
        sb = ttk.Scrollbar(outer, orient=tk.VERTICAL, command=cv.yview)
        cv.configure(yscrollcommand=sb.set)
        cv.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        inner = ttk.Frame(cv, padding=padding)
        win = cv.create_window(0, 0, anchor=tk.NW, window=inner)
        self.page_view[outer] = (cv, inner)

        def fit(_e=None):
            need = inner.winfo_reqheight()
            h = max(need, cv.winfo_height())
            cv.itemconfigure(win, width=cv.winfo_width(), height=h)
            cv.configure(scrollregion=(0, 0, cv.winfo_width(), h))
            if need > cv.winfo_height() + 1:
                if not sb.winfo_ismapped():
                    sb.pack(side=tk.RIGHT, fill=tk.Y, before=cv)
            elif sb.winfo_ismapped():
                sb.pack_forget()
                cv.yview_moveto(0)
        cv.bind("<Configure>", fit)
        inner.bind("<Configure>", fit)

        def wheel(e):
            w = self.winfo_containing(e.x_root, e.y_root)
            if w is None or not sb.winfo_ismapped() or not str(w).startswith(str(outer)):
                return
            if w.winfo_class() in ("Listbox", "Text", "Treeview", "Canvas") and w is not cv:
                return                      # 列表 / 文本 / 预览图自己处理滚轮
            self.stop_anim("scroll")
            cv.yview_scroll(int(-e.delta / 120) or (-1 if e.delta > 0 else 1), "units")
        self.bind_all("<MouseWheel>", wheel, add="+")
        return inner

    # ---- 动画 ----
    def animate(self, key, ms, step, done=None):
        """在 ms 毫秒内以约 60 帧/秒调用 step(t), t 从 0 到 1; 同一 key 的新动画会取消旧的"""
        self.stop_anim(key)
        t0 = time.perf_counter()

        def tick():
            t = min(1.0, (time.perf_counter() - t0) * 1000 / ms)
            try:
                step(t)
            except tk.TclError:             # 控件已销毁
                self.anims.pop(key, None)
                return
            if t < 1:
                self.anims[key] = self.after(15, tick)
            else:
                self.anims.pop(key, None)
                if done:
                    done()
        tick()

    def stop_anim(self, key):
        aid = self.anims.pop(key, None)
        if aid:
            self.after_cancel(aid)

    # ---- 左侧导航 (只有页面一级; 页内分区由页面上方的分段标签切换) ----
    def nav_init(self):
        k = self.k
        self.nav_main_h = int(44 * k)
        self.nav_top = int(86 * k)
        self.nav_cur = 0
        self.nav_ind = 0.0                  # 选中块位置 (页序号, 动画时为小数)
        self.nav_hover = None               # 悬停的页序号
        self.nav.bind("<Motion>", lambda e: self.nav_set_hover(self.nav_hit(e.y)))
        self.nav.bind("<Leave>", lambda e: self.nav_set_hover(None))
        self.nav.bind("<Button-1>", self.nav_click)
        self.nav.bind("<Configure>", lambda e: self.nav_draw())
        self.nav_show_title()
        self.nav_draw()
        # 分区区域宽度固定为最宽一组, 切换分区时两侧布局不跳动
        self.update_idletasks()
        for s in self.secs.values():
            w = max(p.winfo_reqwidth() for _, p in s["panels"])
            ttk.Frame(s["body"], width=w, height=1).pack(side=tk.BOTTOM)

    def nav_y(self, i):
        return self.nav_top + i * (self.nav_main_h + int(4 * self.k))

    def nav_draw(self):
        c, k = self.nav, self.k
        c.delete("all")
        w = int(c.winfo_width()) or int(196 * k)
        x0 = int(12 * k)
        # 标识
        s = int(30 * k)
        c.create_rectangle(int(20 * k), int(26 * k), int(20 * k) + s, int(26 * k) + s, fill=C_ACCENT, outline="")
        c.create_text(int(20 * k) + s // 2, int(26 * k) + s // 2, text=ICONS[3], fill="#FFFFFF",
                      font=(ICON_FONT, 12))
        c.create_text(int(60 * k), int(33 * k), text="素材工具", anchor=tk.W, fill=C_TEXT,
                      font=(UI_FONT, 11, "bold"))
        c.create_text(int(60 * k), int(51 * k), text="FPGA 多媒体播放器", anchor=tk.W, fill=C_SUB,
                      font=(UI_FONT, 8))
        h, r = self.nav_main_h, int(8 * k)
        # 选中块 + 左侧蓝条 (在两项之间滑动)
        lo = int(self.nav_ind)
        hi = min(lo + 1, len(PAGE_INFO) - 1)
        yi = self.nav_y(lo) + (self.nav_y(hi) - self.nav_y(lo)) * (self.nav_ind - lo)
        self.round_rect(c, x0, yi + int(3 * k), w - x0, yi + h - int(3 * k), r, fill="#E8EFFE")
        c.create_rectangle(x0, yi + int(13 * k), x0 + int(3 * k), yi + h - int(13 * k), fill=C_ACCENT, outline="")
        for i in range(len(PAGE_INFO)):
            y = self.nav_y(i)
            sel = i == self.nav_cur
            if self.nav_hover == i and not sel:
                self.round_rect(c, x0, y + int(3 * k), w - x0, y + h - int(3 * k), r, fill=C_NAV_H)
            col = C_ACCENT if sel else "#4B5563"
            c.create_text(int(34 * k), y + h / 2, text=ICONS[i], fill=col, font=(ICON_FONT, 12))
            c.create_text(int(56 * k), y + h / 2, text=PAGE_INFO[i][0], anchor=tk.W, fill=col if sel else C_TEXT,
                          font=(UI_FONT, 10, "bold" if sel else "normal"))
        c.create_text(int(20 * k), c.winfo_height() - int(18 * k), anchor=tk.W, fill="#A3AAB6",
                      text="EG4S20 · 640x400 · FAT32", font=(UI_FONT, 8))

    @staticmethod
    def round_rect(c, x1, y1, x2, y2, r, **kw):
        pts = [x1 + r, y1, x2 - r, y1, x2, y1, x2, y1 + r, x2, y2 - r, x2, y2,
               x2 - r, y2, x1 + r, y2, x1, y2, x1, y2 - r, x1, y1 + r, x1, y1]
        return c.create_polygon(pts, smooth=True, outline="", **kw)

    def nav_hit(self, y):
        for i in range(len(PAGE_INFO)):
            if self.nav_y(i) <= y < self.nav_y(i) + self.nav_main_h:
                return i
        return None

    def nav_set_hover(self, i):
        if i != self.nav_hover:
            self.nav_hover = i
            self.nav.configure(cursor="hand2" if i is not None else "")
            self.nav_draw()

    def nav_click(self, e):
        i = self.nav_hit(e.y)
        if i is not None and i != self.nav_cur:
            self.nav_select(i)

    def nav_select(self, i):
        old = self.nav_cur
        self.nav_cur = i
        self.nb.select(i)
        self.nav_show_title()
        start = self.nav_ind

        def step(t):
            self.nav_ind = start + (i - start) * ease_out(t)
            self.nav_draw()
        self.animate("ind", 260 if abs(i - old) < 2 else 320, step)

    def nav_show_title(self):
        _, _, title, sub = PAGE_INFO[self.nav_cur]
        self.page_title.configure(text=title)
        self.page_sub.configure(text=sub)

    # ---- 分区收纳: 一页里的设置分组同一时间只显示一组, 由页内分段标签切换 ----
    def sec_area(self, parent):
        """在 parent 中建立分区区域 (页内分段标签 + 内容), 返回外框; 分区内容以 外框.body 为父控件建立,
        再用 sec_add 登记 (不要自己 pack). 外框由调用者 pack / grid"""
        k = self.k
        holder = ttk.Frame(parent)
        seg = tk.Canvas(holder, height=int(34 * k), bg=C_CARD, highlightthickness=0, borderwidth=0)
        seg.pack(fill=tk.X)
        body = ttk.Frame(holder)
        body.pack(fill=tk.BOTH, expand=True)
        holder.body = body
        page = len(self.nb.items) - 1
        self.secs[page] = {"holder": holder, "seg": seg, "body": body, "panels": [], "cur": 0,
                           "pill": None, "hover": None}
        seg.bind("<Configure>", lambda e: self.seg_draw(page))
        seg.bind("<Button-1>", lambda e: self.seg_click(page, e.x))
        seg.bind("<Motion>", lambda e: self.seg_hover(page, e.x))
        seg.bind("<Leave>", lambda e: self.seg_hover(page, None))
        return holder

    def sec_add(self, holder, label, panel):
        page = next(p for p, s in self.secs.items() if s["holder"] is holder)
        s = self.secs[page]
        s["panels"].append((label, panel))
        if len(s["panels"]) == 1:
            panel.pack(fill=tk.BOTH, expand=True)

    def seg_boxes(self, page):
        """页内分段标签各项的 (x0, x1)"""
        s, k = self.secs[page], self.k
        f = tkfont.Font(family=UI_FONT, size=9, weight="bold")
        x, out = int(4 * k), []
        for label, _ in s["panels"]:
            w = f.measure(label) + int(30 * k)
            out.append((x, x + w))
            x += w + int(2 * k)
        return out

    def seg_draw(self, page):
        s, k = self.secs[page], self.k
        c = s["seg"]
        c.delete("all")
        boxes = self.seg_boxes(page)
        if not boxes:
            return
        h = int(34 * k)
        y0, y1 = int(3 * k), h - int(3 * k)
        self.round_rect(c, 0, 0, boxes[-1][1] + int(4 * k), h, int(9 * k), fill="#F1F3F7")
        x0, x1 = s["pill"] or boxes[s["cur"]]
        self.round_rect(c, x0 - 1, y0 - 1, x1 + 1, y1 + 1, int(7 * k), fill="#E3E7EE")     # 选中块 (细边)
        self.round_rect(c, x0, y0, x1, y1, int(7 * k), fill=C_CARD)
        for j, ((label, _), (a, b)) in enumerate(zip(s["panels"], boxes)):
            sel = j == s["cur"]
            col = C_ACCENT if sel else (C_TEXT if s["hover"] == j else C_SUB)
            c.create_text((a + b) / 2, h / 2, text=label, fill=col,
                          font=(UI_FONT, 9, "bold" if sel else "normal"))

    def seg_hit(self, page, x):
        for j, (a, b) in enumerate(self.seg_boxes(page)):
            if a <= x < b:
                return j
        return None

    def seg_hover(self, page, x):
        s = self.secs[page]
        j = None if x is None else self.seg_hit(page, x)
        if j != s["hover"]:
            s["hover"] = j
            s["seg"].configure(cursor="hand2" if j is not None else "")
            self.seg_draw(page)

    def seg_click(self, page, x):
        j = self.seg_hit(page, x)
        if j is not None:
            self.sec_show(page, j)

    def sec_show(self, page, j):
        """切换分区: 页内选中块滑过去, 新分区滑开显示"""
        s = self.secs.get(page)
        if not s:
            return
        if page != self.nav_cur:
            self.nav_select(page)
        if j == s["cur"]:
            return
        boxes = self.seg_boxes(page)
        a0, b0 = s["pill"] or boxes[s["cur"]]
        a1, b1 = boxes[j]
        s["panels"][s["cur"]][1].pack_forget()
        s["cur"] = j
        s["panels"][j][1].pack(fill=tk.BOTH, expand=True)
        # 新分区不移动, 上面盖一块白板向右滑开 (直接移动一组控件在 Windows 下偶有未重绘的残留)
        body = s["body"]
        old = s.get("cover")
        if old is not None:
            old.destroy()
        cover = s["cover"] = tk.Frame(body, bg=C_CARD)
        cover.place(x=0, y=0, relwidth=1, relheight=1)
        w = max(1, body.winfo_width())

        def step(t):
            e = ease_out(t)
            s["pill"] = (a0 + (a1 - a0) * e, b0 + (b1 - b0) * e)
            self.seg_draw(page)
            cover.place_configure(x=round(w * e))

        def done():
            s["pill"] = None
            s["cover"] = None
            self.seg_draw(page)
            cover.destroy()
        self.animate(f"sec{page}", 260, step, done)

    # ---- 输出文件夹命名 ----
    def ask_folder(self, title, root, hint=""):
        """弹窗输入本次输出的文件夹名 (默认当前日期时间), 返回 root 下的完整路径; 取消返回 None.
        名称不能含 \\ / : * ? " < > |, 不能与已有文件夹重名 (不覆盖以前的结果)"""
        k = self.k
        res = {"path": None}
        d = tk.Toplevel(self)
        d.withdraw()
        d.title(title)
        d.transient(self)
        d.resizable(False, False)
        d.configure(bg=C_CARD)
        body = ttk.Frame(d, padding=(int(20 * k), int(16 * k), int(20 * k), int(14 * k)))
        body.pack(fill=tk.BOTH, expand=True)
        ttk.Label(body, text="输出文件夹名称", font=(UI_FONT, 11, "bold")).pack(anchor=tk.W)
        ttk.Label(body, text=f"保存在 {root}" + (f"\n{hint}" if hint else ""), style="Hint.TLabel",
                  justify=tk.LEFT, wraplength=int(420 * k)).pack(anchor=tk.W, pady=(2, 8))
        name = tk.StringVar(value=time.strftime("%Y%m%d_%H%M%S"))
        ent = ttk.Entry(body, textvariable=name, width=44)
        ent.pack(fill=tk.X)
        err = tk.StringVar()
        ttk.Label(body, textvariable=err, foreground=C_ERR, font=(UI_FONT, 9)).pack(anchor=tk.W, pady=(4, 0))
        bb = ttk.Frame(body)
        bb.pack(fill=tk.X, pady=(8, 0))

        def check(*_):
            n = name.get().strip()
            if not n:
                return "名称不能为空"
            bad = sorted(set(c for c in n if c in '\\/:*?"<>|' or ord(c) < 32))
            if bad:
                return f"名称不能包含 {' '.join(bad)}"
            if n.endswith("."):
                return "名称不能以 . 结尾"
            if os.path.exists(os.path.join(root, n)):
                return "已有同名文件夹, 请换一个名称 (不会覆盖以前的结果)"
            return ""

        def ok(_e=None):
            e = check()
            if e:
                err.set(e)
                ent.focus_set()
                return
            res["path"] = os.path.join(root, name.get().strip())
            d.destroy()

        name.trace_add("write", lambda *_: err.set(check()))
        ttk.Button(bb, text="确定", style="Big.TButton", command=ok).pack(side=tk.RIGHT)
        ttk.Button(bb, text="取消", command=d.destroy).pack(side=tk.RIGHT, padx=(0, 8))
        d.bind("<Return>", ok)
        d.bind("<Escape>", lambda e: d.destroy())
        d.update_idletasks()
        x = self.winfo_rootx() + (self.winfo_width() - d.winfo_reqwidth()) // 2
        y = self.winfo_rooty() + (self.winfo_height() - d.winfo_reqheight()) // 3
        d.geometry(f"+{max(0, x)}+{max(0, y)}")
        d.deiconify()
        d.grab_set()
        ent.focus_set()
        ent.select_range(0, tk.END)
        ent.icursor(tk.END)
        self.wait_window(d)
        return res["path"]

    # ---- 日志抽屉 / 提示 ----
    def log_toggle(self):
        self.log_open = not self.log_open
        self.log_btn.configure(text="日志  ▾" if self.log_open else "日志  ▴")
        d = self.log_drawer
        if self.log_open:
            d.pack(side=tk.BOTTOM, fill=tk.X, before=self.log_btn.master)
            d.lift()
        start = d.winfo_height() if d.winfo_ismapped() else 0
        end = self.log_h if self.log_open else 0

        def step(t):
            d.configure(height=max(1, round(start + (end - start) * ease_out(t))))

        def done():
            if not self.log_open:
                d.pack_forget()
        self.animate("log", 240, step, done)

    def toast(self, text, ok=True):
        """右下角弹出提示, 淡入上滑, 2.5 秒后淡出"""
        old = getattr(self, "toast_w", None)
        if old is not None:
            try:
                old.destroy()
            except tk.TclError:
                pass
        k = self.k
        t = tk.Toplevel(self)
        self.toast_w = t
        t.overrideredirect(True)
        t.attributes("-topmost", True)
        t.attributes("-alpha", 0.0)
        t.configure(bg=C_BORDER)
        body = tk.Frame(t, bg=C_CARD, padx=int(14 * k), pady=int(10 * k))
        body.pack(padx=1, pady=1)
        col = C_OK if ok else C_ERR
        tk.Label(body, text=chr(0xE73E) if ok else chr(0xE783), fg=col, bg=C_CARD,
                 font=(ICON_FONT, 12)).pack(side=tk.LEFT, padx=(0, int(8 * k)))
        tk.Label(body, text=text, fg=C_TEXT, bg=C_CARD, font=(UI_FONT, 10)).pack(side=tk.LEFT)
        t.update_idletasks()
        x = self.winfo_rootx() + self.winfo_width() - t.winfo_reqwidth() - int(24 * k)
        y1 = self.winfo_rooty() + self.winfo_height() - t.winfo_reqheight() - int(52 * k)
        dy = int(14 * k)

        def show(p):
            e = ease_out(p)
            t.attributes("-alpha", 0.97 * e)
            t.geometry(f"+{x}+{round(y1 + dy * (1 - e))}")

        def hide(p):
            t.attributes("-alpha", 0.97 * (1 - p))

        def out():
            self.animate("toast", 300, hide, t.destroy)
        t.bind("<Button-1>", lambda e: out())
        self.animate("toast", 260, show, lambda: self.anims.__setitem__("toast", self.after(2500, out)))

    def info_link(self, parent, text):
        """"ⓘ 说明" 文字, 鼠标移上去淡入显示完整说明 (代替页面上大段的提示文字)"""
        lab = ttk.Label(parent, text="ⓘ 说明", style="Info.TLabel", cursor="hand2")
        tip = {}

        def show(_e):
            if tip.get("w"):
                return
            w = tk.Toplevel(self)
            tip["w"] = w
            w.overrideredirect(True)
            w.attributes("-alpha", 0.0)
            w.configure(bg=C_BORDER)
            tk.Label(w, text=text, justify=tk.LEFT, bg="#FFFFFF", fg="#374151", font=(UI_FONT, 9),
                     wraplength=int(460 * self.k), padx=int(12 * self.k), pady=int(9 * self.k)).pack(padx=1, pady=1)
            w.update_idletasks()
            x = min(lab.winfo_rootx(), self.winfo_rootx() + self.winfo_width() - w.winfo_reqwidth() - 8)
            y = lab.winfo_rooty() + lab.winfo_height() + 4
            if y + w.winfo_reqheight() > self.winfo_rooty() + self.winfo_height():
                y = lab.winfo_rooty() - w.winfo_reqheight() - 4
            w.geometry(f"+{x}+{y}")
            self.animate("tip", 160, lambda p: w.attributes("-alpha", 0.98 * p))

        def hide(_e):
            w = tip.pop("w", None)
            if w:
                self.stop_anim("tip")
                w.destroy()
        lab.bind("<Enter>", show)
        lab.bind("<Leave>", hide)
        return lab

    def log(self, msg):
        """可在任意线程调用"""
        self.msgq.put(("log", str(msg)))

    def poll(self):
        try:
            while True:
                kind, val = self.msgq.get_nowait()
                if kind == "log":
                    self.log_box.configure(state=tk.NORMAL)
                    self.log_box.insert(tk.END, val + "\n")
                    self.log_box.see(tk.END)
                    self.log_box.configure(state=tk.DISABLED)
                    self.last_log.set(val.splitlines()[0] if val else "")
                elif kind == "prog":
                    self.prog.configure(value=val)
                elif kind == "call":
                    val()
        except queue.Empty:
            pass
        self.after(80, self.poll)

    def run_bg(self, title, func, done=None):
        """在后台线程执行 func(); 完成后在界面线程调用 done(result)"""
        if self.busy:
            messagebox.showinfo("请稍候", "上一个任务还在进行中")
            return
        self.busy = True
        self.status.set(title + " ...")
        self.prog.configure(value=0)

        def work():
            res, err = None, None
            try:
                res = func()
            except Exception as e:  # 在日志中报告, 不让线程静默退出
                err = e
                self.log(f"[错误] {e}")
                if not isinstance(e, (ValueError, OSError)):
                    self.log(traceback.format_exc())

            def fin():
                self.busy = False
                self.status.set(f"{title}: " + ("失败" if err else "完成"))
                self.prog.configure(value=0 if err else 100)
                self.toast(f"{title}失败" if err else f"{title}完成", not err)
                if err:
                    messagebox.showerror(title, str(err))
                elif done:
                    done(res)
            self.msgq.put(("call", fin))
        threading.Thread(target=work, daemon=True).start()

    @staticmethod
    def path_row(parent, row, label, var, browse, can_open=False):
        ttk.Label(parent, text=label).grid(row=row, column=0, sticky=tk.W, padx=4, pady=3)
        ttk.Entry(parent, textvariable=var).grid(row=row, column=1, sticky=tk.EW, padx=4, pady=3)
        ttk.Button(parent, text="浏览...", command=browse).grid(row=row, column=2, padx=4, pady=3)
        if can_open:
            ttk.Button(parent, text="打开", style="Link.TButton",
                       command=lambda: open_folder(var.get())).grid(row=row, column=3, padx=(0, 2), pady=3)

    # ------------------------------------------------------------------ 图片
    # 每张图都有自己的转换参数 (self.img_over[路径], 添加时取 self.img_glob 的副本).
    # 右侧面板修改选中的图片 (可多选); 没有选中时修改 self.img_glob, 即之后新添加图片的初始设置.
    def build_image_tab(self):
        f = self.page("  图片  ", 8)
        self.img_files = []
        self.img_fit = tk.StringVar(value="crop")
        self.img_prev_tk = None
        self.img_sharp = tk.DoubleVar(value=cimg.SHARPEN_DEFAULT)
        self.img_prev_job = None
        self.img_size = tk.StringVar(value=ORIG)                # 输出分辨率
        self.img_size_note = tk.StringVar()
        self.img_res_group = tk.StringVar(value="全部")
        self.img_glob = {"size": None, "fit": "crop",            # size None = 原图分辨率
                         "sharp": cimg.SHARPEN_DEFAULT,
                         "dur": ssd.DUR_DEFAULT}
        self.img_dur = tk.StringVar(value=str(ssd.DUR_DEFAULT))
        self.img_over = {}                                   # 路径 -> {size, fit, sharp, crop}
        self.img_orig = {}                                   # 路径 -> 原始分辨率 (w, h)
        self.img_size_txt = ORIG                             # 面板装载时的分辨率文字 (判断是否被改过)
        self.img_edit = []                                   # 正在编辑的图片路径 (= 选中的图片)
        self.img_scope = tk.StringVar()
        self.img_loading = False                             # 切换选中图片时装载面板, 不回写

        left = ttk.Frame(f)
        left.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        ttk.Label(left, text="待转换图片 (列表顺序 = 播放顺序, 最多 16 张):").pack(anchor=tk.W)
        lf = ttk.Frame(left)
        lf.pack(fill=tk.BOTH, expand=True, pady=4)
        self.img_list = tk.Listbox(lf, selectmode=tk.EXTENDED, activestyle="none", font=("Microsoft YaHei UI", 9),
                                   exportselection=False)   # 否则焦点移到输入框时选中会被清掉
        sb = ttk.Scrollbar(lf, command=self.img_list.yview)
        self.img_list.configure(yscrollcommand=sb.set)
        self.img_list.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        sb.pack(side=tk.LEFT, fill=tk.Y)
        self.img_list.bind("<<ListboxSelect>>", lambda e: self.img_select())
        self.img_list.bind("<Double-Button-1>", lambda e: self.img_edit_crop())

        btns = ttk.Frame(left)
        btns.pack(fill=tk.X)
        for text, cmd in (("添加图片...", self.img_add_files), ("添加文件夹...", self.img_add_dir),
                          ("上移", lambda: self.img_move(-1)), ("下移", lambda: self.img_move(1)),
                          ("移除", self.img_remove), ("清空", self.img_clear)):
            ttk.Button(btns, text=text, command=cmd).pack(side=tk.LEFT, padx=2)

        right = ttk.Frame(f)
        right.pack(side=tk.LEFT, fill=tk.Y, padx=(10, 0))
        self.img_prev_title = tk.StringVar()
        ttk.Label(right, textvariable=self.img_prev_title).pack(anchor=tk.W)
        self.pw, self.ph = int(320 * self.k), int(200 * self.k)
        self.img_canvas = tk.Canvas(right, width=self.pw, height=self.ph, bg="#202020", highlightthickness=1,
                                    highlightbackground=C_BORDER)
        self.img_canvas.pack(pady=4)
        self.img_info = tk.StringVar(value="选择左侧图片查看效果")
        ttk.Label(right, textvariable=self.img_info, style="Hint.TLabel").pack(anchor=tk.W)

        scf = ttk.Frame(right)
        scf.pack(fill=tk.X, pady=(6, 0))
        scr = ttk.Frame(scf)
        scr.pack(fill=tk.X)
        ttk.Label(scr, textvariable=self.img_scope).pack(side=tk.LEFT)
        ttk.Button(scr, text="应用到全部图片", command=self.img_apply_all).pack(side=tk.RIGHT)
        self.img_scope2 = tk.StringVar()
        ttk.Label(scf, textvariable=self.img_scope2, style="Hint.TLabel", justify=tk.LEFT,
                  wraplength=int(330 * self.k)).pack(anchor=tk.W, pady=(4, 0))

        # 参数分区: 同一时间只显示一组 (由分段标签切换)
        sec = self.sec_area(right)
        sec.pack(fill=tk.BOTH, expand=True, pady=(10, 0))
        szf = ttk.Frame(sec.body, padding=(2, 8))
        self.sec_add(sec, "分辨率", szf)
        szr = ttk.Frame(szf)
        szr.pack(fill=tk.X)
        groups = ["全部"] + [g for g, _ in cimg.RES_GROUPS]
        gcb = ttk.Combobox(szr, textvariable=self.img_res_group, values=groups, width=11, state="readonly")
        gcb.pack(side=tk.LEFT)
        gcb.bind("<<ComboboxSelected>>", lambda e: self.img_group_changed())
        self.img_size_cb = cb = ttk.Combobox(szr, textvariable=self.img_size, values=[ORIG] + cimg.RES_PRESETS,
                                             width=24, height=20)
        cb.pack(side=tk.LEFT, padx=4)
        cb.bind("<<ComboboxSelected>>", lambda e: self.img_size_changed(force=True))
        cb.bind("<Return>", lambda e: self.img_size_changed(force=True))
        cb.bind("<FocusOut>", lambda e: self.img_size_changed())
        ttk.Button(szr, text="横竖互换", command=self.img_size_swap).pack(side=tk.LEFT)
        ttk.Label(szf, text=f"默认保持原图分辨率; 也可选常用分辨率 (640x400 为板卡原生),\n"
                  f"或直接输入 宽x高 后回车 ({cimg.SIZE_MIN}~{cimg.SIZE_MAX})", justify=tk.LEFT,
                  style="Hint.TLabel").pack(anchor=tk.W, pady=(4, 0))
        ttk.Label(szf, textvariable=self.img_size_note, style="Hint.TLabel", justify=tk.LEFT,
                  wraplength=int(330 * self.k)).pack(anchor=tk.W, pady=(4, 0))

        fitf = ttk.Frame(sec.body, padding=(2, 8))
        self.sec_add(sec, "缩放与裁剪", fitf)
        for k, v in FIT_NAMES.items():
            ttk.Radiobutton(fitf, text=v, value=k, variable=self.img_fit,
                            command=self.img_fit_changed).pack(anchor=tk.W)
        cf = ttk.Frame(fitf)
        cf.pack(fill=tk.X, pady=(4, 0))
        ttk.Button(cf, text="自定义裁剪框...", command=self.img_edit_crop).pack(side=tk.LEFT)
        ttk.Button(cf, text="恢复居中", command=self.img_reset_crop).pack(side=tk.LEFT, padx=4)
        ttk.Label(fitf, text="双击列表中的图片也可打开; 拖动裁剪框, 右侧实时预览",
                  style="Hint.TLabel").pack(anchor=tk.W)
        shp = ttk.Frame(sec.body, padding=(2, 8))
        self.sec_add(sec, "锐化", shp)
        shf = ttk.Frame(shp)
        shf.pack(fill=tk.X)
        ttk.Label(shf, text="锐化强度").pack(side=tk.LEFT)
        self.img_sharp_txt = tk.StringVar(value=f"{cimg.SHARPEN_DEFAULT}%")
        ttk.Scale(shf, from_=0, to=cimg.SHARPEN_MAX, variable=self.img_sharp, length=int(150 * self.k),
                  command=lambda v: self.img_sharp_changed()).pack(side=tk.LEFT, padx=4)
        ttk.Label(shf, textvariable=self.img_sharp_txt, width=5).pack(side=tk.LEFT)
        ttk.Label(shp, text="缩小后补回细节; 0 = 不锐化, 照片 30~60% 较合适, 文字海报可再高一些",
                  style="Hint.TLabel").pack(anchor=tk.W, pady=(6, 0))

        plp = ttk.Frame(sec.body, padding=(2, 8))
        self.sec_add(sec, "播放时长", plp)
        plf = ttk.Frame(plp)
        plf.pack(fill=tk.X)
        ttk.Label(plf, text="显示时长").pack(side=tk.LEFT)
        dsp = ttk.Spinbox(plf, from_=1, to=ssd.DUR_MAX, width=5, textvariable=self.img_dur,
                          command=self.img_dur_changed)
        dsp.pack(side=tk.LEFT, padx=4)
        dsp.bind("<Return>", lambda e: self.img_dur_changed())
        dsp.bind("<FocusOut>", lambda e: self.img_dur_changed())
        ttk.Label(plf, text="秒").pack(side=tk.LEFT)
        ttk.Label(plp, text="自动轮播时停留的时间, 写入 TF 卡播放列表 PLAY.CFG",
                  style="Hint.TLabel").pack(anchor=tk.W, pady=(6, 0))

        of = ttk.Frame(right)
        of.pack(fill=tk.X, pady=4)
        of.columnconfigure(1, weight=1)
        self.path_row(of, 0, "输出目录", self.img_out, self.img_pick_out, True)
        ttk.Button(right, text="开始转换", style="Big.TButton", command=self.img_convert).pack(pady=8)
        self.info_link(right, "每次转换输出到新的子目录, 名称在转换时输入 (默认为当前日期时间),\n"
                              "不覆盖以前的结果; 文件名为 01_原名_<宽x高>.bmp, 02_原名_<宽x高>.bmp ...\n"
                              "FPGA 加载任意分辨率时等比缩放到 640x400; 原图很大时文件大、读卡慢\n"
                              "写入 TF 卡时默认用最近一次的子目录, 按此顺序命名为 IMG01~IMG16.BMP").pack()
        self.img_size_changed(log=False)
        self.img_select()

    # ---- 参数 ----
    def img_cfg(self, p):
        """该图的转换参数 {size, fit, sharp, crop}"""
        o = self.img_over.get(p)
        return o if o else dict(self.img_glob, crop=None)

    def img_params(self, p):
        """((宽, 高), 缩放方式, 裁剪框, 锐化); 裁剪框只在 "居中裁剪" 方式下生效"""
        c = self.img_cfg(p)
        return c["size"], c["fit"], (c["crop"] if c["fit"] == "crop" else None), c["sharp"]

    def img_desc(self, c, p=None):
        if c["size"] is None:
            sz = ORIG
        else:
            sz = f"{c['size'][0]}x{c['size'][1]}" + (" (原图)" if p and c["size"] == self.img_orig.get(p) else "")
        s = f"{sz} · {FIT_SHORT[c['fit']]} · 锐化 {c['sharp']}% · {c['dur']} 秒"
        return s + (" · 自定义裁剪框" if c.get("crop") and c["fit"] == "crop" else "")

    def img_panel(self):
        """面板上当前的设置; 分辨率无效时返回 None"""
        t = self.img_target()
        if t is None:
            return None
        return {"size": t, "fit": self.img_fit.get(), "sharp": int(round(float(self.img_sharp.get()))),
                "dur": self.img_dur_val()}

    def img_dur_val(self):
        try:
            return max(1, min(ssd.DUR_MAX, int(float(self.img_dur.get()))))
        except ValueError:
            return self.img_glob["dur"]

    def img_dur_changed(self):
        self.img_dur.set(str(self.img_dur_val()))
        self.img_store(("dur",))
        self.img_preview()

    def img_size_of(self, p, size):
        """面板分辨率落到某张图上: 原图分辨率 -> 该图自己的原始尺寸"""
        return self.img_orig.get(p, (cimg.TARGET_W, cimg.TARGET_H)) if size == ORIG else size

    def img_new_cfg(self, p):
        return dict(self.img_glob, crop=None, size=self.img_size_of(p, self.img_glob["size"] or ORIG))

    def img_store(self, keys):
        """把面板上改动的那几项 (keys) 写回选中的图片, 其余设置各图保持不变; 没有选中时写入新图片的初始设置"""
        if self.img_loading:
            return
        cur = self.img_panel()
        if cur is None:
            return
        if self.img_edit:
            for p in self.img_edit:
                o = self.img_over.setdefault(p, self.img_new_cfg(p))
                for k in keys:
                    o[k] = self.img_size_of(p, cur[k]) if k == "size" else cur[k]
        else:
            for k in keys:
                self.img_glob[k] = (None if cur[k] == ORIG else cur[k]) if k == "size" else cur[k]
        self.img_refresh(keep=True)
        self.img_scope_update()

    def img_load(self, c, p=None):
        """把一份设置装进面板 (不回写); p 为该设置所属图片 (分辨率等于原图时显示为 原图分辨率)"""
        self.img_loading = True
        try:
            if c["size"] is None or (p and c["size"] == self.img_orig.get(p)):
                self.img_size.set(ORIG)
            else:
                self.img_size.set(f"{c['size'][0]}x{c['size'][1]}")
            self.img_size_changed(log=False)
            self.img_size_txt = self.img_size.get()
            self.img_fit.set(c["fit"])
            self.img_sharp.set(c["sharp"])
            self.img_sharp_txt.set(f"{c['sharp']}%")
            self.img_dur.set(str(c["dur"]))
        finally:
            self.img_loading = False

    def img_scope_update(self):
        if self.img_edit:
            who = (os.path.basename(self.img_edit[0]) if len(self.img_edit) == 1
                   else f"选中的 {len(self.img_edit)} 张图片")
            self.img_scope.set(f"正在设置: {who}")
            self.img_scope2.set("修改只作用于选中的图片; 按住 Ctrl / Shift 可多选后一起修改")
        else:
            self.img_scope.set("未选中图片")
            self.img_scope2.set("现在修改的是之后新添加图片的初始设置; 在左侧选中图片后修改该图")

    def img_select(self):
        """切换选中图片: 面板显示第一张选中图片的设置"""
        sel = self.img_sel()
        self.img_edit = [self.img_files[i] for i in sel]
        self.img_load(self.img_cfg(self.img_edit[0]), self.img_edit[0]) if sel else self.img_load(self.img_glob)
        self.img_scope_update()
        self.img_preview()

    def img_apply_all(self):
        """把面板上的设置 (分辨率 / 缩放 / 锐化 / 时长) 复制给所有图片; 自定义裁剪框只在分辨率不变时保留"""
        cur = self.img_panel()
        if cur is None or not self.img_files:
            return
        g_size = None if cur["size"] == ORIG else cur["size"]
        if not messagebox.askyesno("应用到全部图片", f"把当前设置应用到全部 {len(self.img_files)} 张图片?\n\n"
                                   f"{self.img_desc(dict(cur, crop=None, size=g_size))}"):
            return
        for p in self.img_files:
            o = self.img_over.setdefault(p, self.img_new_cfg(p))
            size = self.img_size_of(p, cur["size"])
            if o["size"] != size:
                o["crop"] = None
            o.update(cur, size=size)
        self.img_glob = dict(cur, size=g_size)
        self.img_refresh(keep=True)
        self.img_preview()
        self.log(f"已把 {self.img_desc(dict(cur, crop=None, size=g_size))} 应用到全部 {len(self.img_files)} 张图片")

    # ---- 列表 ----
    def img_refresh(self, keep=False):
        """重写列表文字; keep=True 时保留选中、滚动位置和 Shift 多选的起点 (改设置时列表不跳动)"""
        lb = self.img_list
        sel = self.img_sel() if keep else []
        top = lb.yview()[0]
        n = lb.size()
        anchor = lb.index("anchor") if n else 0
        active = lb.index("active") if n else 0
        lb.delete(0, tk.END)
        for i, p in enumerate(self.img_files):
            mark = "" if i < ssd.MAX_IMG else "   (超过 16 张, 不会写入 TF 卡)"
            lb.insert(tk.END, f"{i + 1:2d}. {os.path.basename(p)}   {self.img_desc(self.img_cfg(p), p)}{mark}")
        for i in sel:
            if i < len(self.img_files):
                lb.selection_set(i)
        if keep and self.img_files:
            last = len(self.img_files) - 1
            lb.selection_anchor(min(anchor, last))
            lb.activate(min(active, last))
            lb.yview_moveto(top)

    def img_add(self, paths):
        new = [p for p in paths if p.lower().endswith(cimg.SUPPORTED_FORMATS) and p not in self.img_files]
        self.img_files += new
        for p in new:                                # 新图片取初始设置的副本 (默认保持原图分辨率)
            try:
                self.img_orig[p] = orig_size(p)
            except Exception as e:
                self.log(f"[提示] 无法读取 {os.path.basename(p)} 的尺寸: {e}")
            self.img_over[p] = self.img_new_cfg(p)
        self.img_refresh()
        if new:
            self.img_list.selection_clear(0, tk.END)
            self.img_list.selection_set(len(self.img_files) - len(new))
        self.img_select()
        self.log(f"添加 {len(new)} 张图片, 共 {len(self.img_files)} 张")

    def img_add_files(self):
        self.img_add(list(filedialog.askopenfilenames(title="选择图片", filetypes=IMG_TYPES)))

    def img_add_dir(self):
        d = filedialog.askdirectory(title="选择图片文件夹")
        if d:
            self.img_add([os.path.join(d, n) for n in sorted(os.listdir(d))])

    def img_sel(self):
        return list(self.img_list.curselection())

    def img_move(self, step):
        sel = self.img_sel()
        if not sel:
            return
        order = sel if step < 0 else sel[::-1]
        if (step < 0 and order[0] == 0) or (step > 0 and order[0] == len(self.img_files) - 1):
            return
        for i in order:
            self.img_files[i], self.img_files[i + step] = self.img_files[i + step], self.img_files[i]
        self.img_refresh()
        for i in sel:
            self.img_list.selection_set(i + step)

    def img_remove(self):
        for i in reversed(self.img_sel()):
            self.img_over.pop(self.img_files[i], None)
            del self.img_files[i]
        self.img_refresh()
        self.img_select()

    def img_clear(self):
        self.img_files = []
        self.img_over = {}
        self.img_refresh()
        self.img_select()

    def img_pick_out(self):
        d = filedialog.askdirectory(title="选择输出目录", initialdir=self.img_out.get())
        if d:
            self.img_out.set(os.path.normpath(d))

    # ---- 面板控件 ----
    def img_target(self):
        """面板上的输出分辨率 (w, h), 或 ORIG (每张图保持原图分辨率); 输入无效时返回 None"""
        if self.img_size.get().strip().startswith(ORIG):
            return ORIG
        try:
            return cimg.parse_size(self.img_size.get())
        except ValueError:
            return None

    def img_group_changed(self):
        g = self.img_res_group.get()
        rs = [r for gn, lst in cimg.RES_GROUPS if g in ("全部", gn) for r in lst]
        self.img_size_cb.configure(values=([ORIG] if g == "全部" else []) + [cimg.res_label(*r) for r in rs])
        if rs and g != "全部":
            self.img_size.set(cimg.res_label(*rs[0]))
            self.img_size_changed()

    def img_size_swap(self):
        t = self.img_target()
        if t == ORIG:
            t = self.img_orig.get(self.img_edit[0]) if self.img_edit else None
        if t:
            self.img_size.set(f"{t[1]}x{t[0]}")
            self.img_size_changed(force=True)

    def img_size_changed(self, log=True, force=False):
        """force: 明确选择 / 回车 (即使文字没变也应用到所有选中图片); 失去焦点时只有文字改过才应用"""
        t = self.img_target()
        if t == ORIG:
            ps = self.img_edit or []
            if len(ps) == 1 and ps[0] in self.img_orig:
                w, h = self.img_orig[ps[0]]
                self.img_size_note.set(f"原图 {w}x{h}, 宽高比 {cimg.aspect_text(w, h)}, "
                                       f"24 位 BMP 约 {((w * 3 + 3) // 4 * 4 * h + 54) / 1048576:.2f} MB")
            else:
                self.img_size_note.set("每张图片保持自己的原始分辨率 (宽或高超过板卡上限 4096 时等比缩小)")
            self.img_prev_title.set("转换效果预览 (原图分辨率 缩小显示):")
            self.img_size_commit(log, force)
            return
        try:
            w, h = cimg.parse_size(self.img_size.get())
        except ValueError as e:
            self.img_size_note.set(f"[无效] {e}")
            self.img_prev_title.set("转换效果预览:")
            return
        # 手动输入的尺寸如果在常用列表里, 补上名称
        if self.img_size.get().strip() == f"{w}x{h}":
            for _, lst in cimg.RES_GROUPS:
                hit = [r for r in lst if r[:2] == (w, h)]
                if hit:
                    self.img_size.set(cimg.res_label(*hit[0]))
                    break
        self.img_prev_title.set(f"转换效果预览 ({w}x{h} 缩小显示):")
        mb = ((w * 3 + 3) // 4 * 4 * h + 54) / 1048576
        self.img_size_note.set(f"{w}x{h}, 宽高比 {cimg.aspect_text(w, h)}, {'横屏' if w >= h else '竖屏'}, "
                               f"24 位 BMP 每张约 {mb:.2f} MB")
        self.img_size_commit(log, force)

    def img_size_commit(self, log, force):
        if not log or self.img_loading:
            return
        if not force and self.img_size.get() == self.img_size_txt:
            return                                   # 只是焦点离开, 没有改分辨率
        old = [self.img_cfg(p)["size"] for p in self.img_edit] if self.img_edit else [self.img_glob["size"]]
        self.img_store(("size",))
        self.img_size_txt = self.img_size.get()
        new = [self.img_cfg(p)["size"] for p in self.img_edit] if self.img_edit else [self.img_glob["size"]]
        if old != new:
            who = f"{len(self.img_edit)} 张选中图片" if self.img_edit else "新图片初始设置"
            t = self.img_target()
            self.log(f"图片输出分辨率 ({who}): " + (ORIG if t == ORIG else f"{t[0]}x{t[1]} ({cimg.aspect_text(*t)})"))
        self.img_preview()

    def img_fit_changed(self):
        self.img_store(("fit",))
        self.img_preview()

    def img_sharp_changed(self):
        self.img_sharp_txt.set(f"{int(round(float(self.img_sharp.get())))}%")
        self.img_store(("sharp",))
        if self.img_prev_job:
            self.after_cancel(self.img_prev_job)
        self.img_prev_job = self.after(200, self.img_preview)

    def img_edit_crop(self):
        sel = self.img_sel()
        if not sel:
            messagebox.showinfo("自定义裁剪", "请先在左侧选中一张图片")
            return
        i = sel[0]
        p = self.img_files[i]
        c = self.img_cfg(p)
        try:
            with Image.open(p) as im:
                src = cimg.prepare(im)
        except Exception as e:
            messagebox.showerror("自定义裁剪", f"无法打开: {e}")
            return
        res = cimg.CropDialog(self, src, c.get("crop"), c["sharp"], f"自定义裁剪 - {os.path.basename(p)}",
                              *c["size"]).result
        if res is None:
            return
        o = self.img_over.setdefault(p, dict(c))
        o.update(fit="crop", crop=res[0], sharp=res[1])
        self.img_refresh()
        self.img_list.selection_set(i)
        self.img_select()
        self.log(f"{os.path.basename(p)}: 自定义裁剪 {cimg.crop_text(*res)} ")

    def img_reset_crop(self):
        sel = self.img_sel()
        for i in sel:
            o = self.img_over.get(self.img_files[i])
            if o:
                o["crop"] = None
        self.img_refresh(keep=True)
        self.img_preview()

    def img_preview(self):
        self.img_prev_job = None
        self.img_canvas.delete("all")
        sel = self.img_sel()
        if not sel:
            self.img_info.set("选择左侧图片查看效果")
            return
        p = self.img_files[sel[0]]
        if self.img_target() is None:
            self.img_info.set("输出分辨率无效")
            return
        (tw, th), mode, crop, sharp = self.img_params(p)
        try:
            with Image.open(p) as im:
                size = im.size
                out = cimg.fit_image(im, tw, th, mode, crop=crop, sharpen=sharp)
        except Exception as e:
            self.img_info.set(f"无法打开: {e}")
            return
        # 按输出比例放进预览框 (比例不是 16:10 时上下或左右留空)
        s = min(self.pw / tw, self.ph / th)
        dw, dh = max(1, round(tw * s)), max(1, round(th * s))
        self.img_prev_tk = ImageTk.PhotoImage(out.resize((dw, dh), Image.Resampling.BILINEAR))
        self.img_canvas.create_image((self.pw - dw) // 2, (self.ph - dh) // 2, anchor=tk.NW, image=self.img_prev_tk)
        self.img_prev_title.set(f"转换效果预览 ({tw}x{th} 缩小显示):")
        cut = "  自定义裁剪" if crop else ""
        self.img_info.set(f"{os.path.basename(p)}  原始 {size[0]}x{size[1]} -> {tw}x{th}  "
                          f"{FIT_SHORT[mode]}{cut}  锐化 {sharp}%  {self.img_cfg(p)['dur']} 秒")

    def img_convert(self):
        files = list(self.img_files)
        if self.busy:
            messagebox.showinfo("请稍候", "上一个任务还在进行中")
            return
        if not files:
            messagebox.showinfo("图片", "请先添加图片")
            return
        if self.img_target() is None:
            messagebox.showerror("图片", "输出分辨率无效, 请先改正 (格式 宽x高, 例如 1280x800)")
            return
        self.img_size_changed()
        if self.img_edit and any(self.img_cfg(p)["dur"] != self.img_dur_val() for p in self.img_edit[:1]):
            self.img_dur_changed()
        params = {p: self.img_params(p) for p in files}
        durs = {p: self.img_cfg(p)["dur"] for p in files}
        sizes = sorted({v[0] for v in params.values()})
        out = self.ask_folder("图片转换", self.img_out.get(),
                              f"本次 {len(files)} 张图片, 输出 {', '.join(f'{w}x{h}' for w, h in sizes)}")
        if not out:
            return
        self.log(f"开始转换 {len(files)} 张图片, 输出 {', '.join(f'{w}x{h}' for w, h in sizes)}")
        if len(files) > ssd.MAX_IMG:
            self.log(f"[提示] 共 {len(files)} 张, FPGA 只读取前 {ssd.MAX_IMG} 张")

        def work():
            os.makedirs(out, exist_ok=True)
            ok = 0
            items = []
            for i, p in enumerate(files):
                (tw, th), mode, crop, sharp = params[p]
                base = os.path.splitext(os.path.basename(p))[0]
                dst = os.path.join(out, f"{i + 1:02d}_{base}_{tw}x{th}.bmp")
                try:
                    with Image.open(p) as im:
                        cimg.fit_image(im, tw, th, mode, crop=crop, sharpen=sharp).save(dst, "BMP")
                    ok += 1
                    items.append((ok, durs[p], os.path.basename(dst)))
                    self.log(f"[成功] {os.path.basename(p)} -> {os.path.basename(dst)}  ({FIT_SHORT[mode]}, 锐化 {sharp}%)")
                except Exception as e:
                    self.log(f"[失败] {os.path.basename(p)}: {e}")
                self.msgq.put(("prog", (i + 1) * 100 / len(files)))
            if items:                           # 播放顺序 / 时长, 写入 TF 卡页面默认沿用
                with open(os.path.join(out, ssd.CFG_NAME), "w", encoding="utf-8", newline="") as f:
                    f.write(ssd.cfg_text(items))
            self.log(f"图片转换完成: {ok}/{len(files)} 张, 输出到 {out}")
            return ok

        def done(ok):
            if ok:
                self.sd_img.set(out)            # 写入 TF 卡页面改用这一次的结果
        self.run_bg("图片转换", work, done)

    # ------------------------------------------------------------------ 音乐
    def build_music_tab(self):
        f = self.page("  音乐  ", 10)
        f.columnconfigure(1, weight=1)
        self.wav_in = tk.StringVar()
        self.wav_rate = tk.StringVar(value=RATES[0])
        self.wav_mono = tk.BooleanVar(value=True)
        self.wav_secs = tk.StringVar()
        self.wav_gain = tk.DoubleVar(value=1.0)
        self.wav_norm = tk.BooleanVar(value=False)
        self.wav_src = None             # 输入文件的 wav_info

        self.path_row(f, 0, "输入音频", self.wav_in, self.wav_pick_in)
        self.wav_info_s = tk.StringVar(value="支持 WAV (8/16/24/32 bit 整数, 32/64 bit 浮点); 装有 ffmpeg 时也支持 mp3/flac 等")
        ttk.Label(f, textvariable=self.wav_info_s, style="Hint.TLabel").grid(row=1, column=1, columnspan=2,
                                                                             sticky=tk.W, padx=4)

        sec = self.sec_area(f)
        sec.grid(row=2, column=0, columnspan=3, sticky=tk.EW, pady=(12, 8))
        opt = ttk.Frame(sec.body, padding=(2, 8))
        self.sec_add(sec, "格式", opt)
        vol = ttk.Frame(sec.body, padding=(2, 8))
        self.sec_add(sec, "音量", vol)
        ttk.Label(opt, text="采样率").grid(row=0, column=0, sticky=tk.W)
        ttk.Combobox(opt, textvariable=self.wav_rate, values=RATES, width=14, state="readonly").grid(
            row=0, column=1, sticky=tk.W, padx=6)
        ttk.Label(opt, text="推荐 48000: 电脑端高质量重采样, FPGA 按 48k 原样输出;\n"
                  "其他采样率由 FPGA 线性插值到 48k (保持原采样率时, 超出 8k~48k 的转为 48000)", style="Hint.TLabel").grid(
            row=0, column=2, columnspan=3, sticky=tk.W)
        ttk.Checkbutton(opt, text="混成单声道 (推荐: TF 卡带宽减半, 不易断音, 图片加载更快)", variable=self.wav_mono).grid(
            row=1, column=0, columnspan=3, sticky=tk.W, pady=4)
        ttk.Label(opt, text="只保留前").grid(row=2, column=0, sticky=tk.W)
        ttk.Entry(opt, textvariable=self.wav_secs, width=8).grid(row=2, column=1, sticky=tk.W, padx=6)
        ttk.Label(opt, text="秒 (留空 = 全部)").grid(row=2, column=2, sticky=tk.W)
        ttk.Label(vol, text="音量倍数").grid(row=3, column=0, sticky=tk.W, pady=4)
        ttk.Scale(vol, from_=0.1, to=4.0, variable=self.wav_gain, length=int(240 * self.k),
                  command=lambda v: self.wav_gain_s.set(f"x {float(v):.2f}")).grid(row=3, column=1, columnspan=2,
                                                                                   sticky=tk.W, padx=6)
        self.wav_gain_s = tk.StringVar(value="x 1.00")
        ttk.Label(vol, textvariable=self.wav_gain_s, width=7).grid(row=3, column=3, sticky=tk.W)
        ttk.Button(vol, text="复位", width=5, command=lambda: (self.wav_gain.set(1.0), self.wav_gain_s.set("x 1.00"))
                   ).grid(row=3, column=4, sticky=tk.W)
        ttk.Checkbutton(vol, text="响度归一化 (峰值调到 98% 后再乘音量倍数)", variable=self.wav_norm).grid(
            row=4, column=0, columnspan=4, sticky=tk.W)

        self.path_row(f, 3, "输出目录", self.wav_dir, self.wav_pick_out, True)
        self.wav_est = tk.StringVar()
        ttk.Label(f, textvariable=self.wav_est, style="Hint.TLabel").grid(row=4, column=1, columnspan=2,
                                                                          sticky=tk.W, padx=4)
        for v in (self.wav_rate, self.wav_mono, self.wav_secs):
            v.trace_add("write", lambda *a: self.wav_estimate())

        bf = ttk.Frame(f)
        bf.grid(row=5, column=0, columnspan=3, pady=12)
        ttk.Button(bf, text="开始转换", style="Big.TButton", command=self.wav_convert).pack(side=tk.LEFT, padx=6)
        state = tk.NORMAL if winsound else tk.DISABLED
        ttk.Button(bf, text="试听原文件", state=state, command=lambda: self.wav_play(self.wav_in.get())).pack(
            side=tk.LEFT, padx=6)
        ttk.Button(bf, text="试听输出", state=state, command=lambda: self.wav_play(self.sd_wav.get())).pack(
            side=tk.LEFT, padx=6)
        ttk.Button(bf, text="停止", state=state, command=self.wav_stop).pack(side=tk.LEFT, padx=6)

        self.info_link(f, (
            "FPGA 播放 TF 卡根目录中的第一个 WAV (PCM 8/16 bit, 单/双声道, 8000~48000 Hz), 播完自动循环.\n"
            "声音经 HDMI 以 48 kHz 输出. 推荐 48000 Hz 单声道 (96 KB/s, 与第十一讲相同).\n"
            "双声道 48 kHz 需 192 KB/s 的 TF 卡带宽, 音频与图片共享 SPI 读卡带宽, 卡慢时可能欠载断音.")).grid(
            row=6, column=0, columnspan=3, sticky=tk.W, pady=6)

    def wav_pick_in(self):
        p = filedialog.askopenfilename(title="选择音频", filetypes=[
            ("音频", "*.wav *.mp3 *.flac *.ogg *.m4a *.aac *.wma"), ("所有文件", "*.*")])
        if not p:
            return
        self.wav_in.set(os.path.normpath(p))
        try:
            i = cwav.wav_info(p)
            self.wav_src = i
            self.wav_info_s.set(f"{i['tag_name']}, {i['bits']} bit, {i['chans']} 声道, {i['rate']} Hz, "
                                f"{i['seconds']:.1f} 秒, {human(os.path.getsize(p))}"
                                + ("  (FPGA 可直接播放)" if i["fpga_ok"] else "  (需要转换)"))
        except Exception as e:
            self.wav_src = None
            self.wav_info_s.set(f"不是可直接解析的 WAV ({e}), 转换时将尝试调用 ffmpeg")
        self.wav_estimate()

    def wav_pick_out(self):
        d = filedialog.askdirectory(title="选择输出目录", initialdir=self.wav_dir.get())
        if d:
            self.wav_dir.set(os.path.normpath(d))

    def wav_params(self):
        r = self.wav_rate.get()
        force = None if r == KEEP_RATE else int(r)
        secs = self.wav_secs.get().strip()
        secs = float(secs) if secs else None
        if secs is not None and secs <= 0:
            raise ValueError("秒数需大于 0")
        return force, secs

    def wav_estimate(self):
        i = self.wav_src
        if not i:
            self.wav_est.set("")
            return
        try:
            force, secs = self.wav_params()
        except ValueError:
            self.wav_est.set("秒数格式不对")
            return
        rate = force or (i["rate"] if cwav.RATE_MIN <= i["rate"] <= cwav.RATE_MAX else 48000)
        ch = 1 if self.wav_mono.get() else 2
        dur = min(secs, i["seconds"]) if secs else i["seconds"]
        note = "" if rate == 48000 else ", FPGA 线性插值到 48k"
        self.wav_est.set(f"预计输出: {rate} Hz, {ch} 声道, 16 bit, {dur:.1f} 秒, 约 {human(44 + dur * rate * ch * 2)}, "
                         f"读卡带宽 {rate * ch * 2 / 1024:.0f} KB/s{note}")

    def wav_play(self, p):
        if not p or not os.path.isfile(p):
            messagebox.showinfo("试听", "文件不存在")
            return
        try:
            winsound.PlaySound(p, winsound.SND_FILENAME | winsound.SND_ASYNC | winsound.SND_NODEFAULT)
            self.log(f"试听 {p}")
        except RuntimeError as e:
            self.log(f"[提示] 无法播放 {os.path.basename(p)} ({e}), 系统只能播放标准 WAV")

    def wav_stop(self):
        if winsound:
            winsound.PlaySound(None, 0)

    def wav_convert(self):
        src, d = self.wav_in.get(), self.wav_dir.get()
        if not src or not os.path.isfile(src):
            messagebox.showinfo("音乐", "请先选择输入音频")
            return
        try:
            force, secs = self.wav_params()
        except ValueError as e:
            messagebox.showerror("音乐", f"参数错误: {e}")
            return
        self.wav_stop()
        mono, gain, norm = self.wav_mono.get(), self.wav_gain.get(), self.wav_norm.get()

        def work():
            # 采样率 / 声道数要转换后才确定 (保持原采样率, ffmpeg 解码): 先写临时文件, 再按结果命名
            os.makedirs(d, exist_ok=True)
            tmp = os.path.join(d, "~converting.wav")
            try:
                info = cwav.convert(src, tmp, 48000, force, mono, secs, gain, norm, log=self.log,
                                    keep_rate=force is None)
            except Exception:
                if os.path.exists(tmp):
                    os.remove(tmp)
                raise
            base = os.path.splitext(os.path.basename(src))[0]
            ch = "单声道" if info["chans"] == 1 else "立体声"
            out = unique_path(os.path.join(d, f"{base}_{info['rate']}Hz_{ch}.wav"))
            os.replace(tmp, out)
            self.log(f"[成功] 输出 {out} (写入 TF 卡时命名为 MUSIC.WAV)")
            return out

        def done(out):
            self.sd_wav.set(out)                # 试听输出 / 写入 TF 卡改用这一次的结果
        self.run_bg("音乐转换", work, done)

    # ------------------------------------------------------------------ 字幕
    def build_sub_tab(self):
        f = self.page("  字幕  ", 8)
        self.ascii_rom = load_ascii_rom(self.log)
        fonts = [p for p in msub.DEFAULT_FONTS + [os.path.join(msub.WIN_FONTS, n) for n in EXTRA_FONTS]
                 if os.path.exists(p)]
        self.sub_font = tk.StringVar(value=fonts[0] if fonts else "")
        self.sub_size = tk.IntVar(value=16)
        self.sub_thr = tk.IntVar(value=110)
        self.sub_result = None
        self.sub_job = None
        self.sub_prev_tk = None

        top = ttk.Frame(f)
        top.pack(fill=tk.X)
        ttk.Label(top, text="字幕内容 (换行会变成空格; 英文数字用内置字库, 汉字用下方字体生成点阵):").pack(side=tk.LEFT)
        for text, cmd in (("示例", self.sub_sample), ("清空", lambda: self.sub_text.delete("1.0", tk.END)),
                          ("打开文本...", self.sub_open)):
            ttk.Button(top, text=text, command=cmd).pack(side=tk.RIGHT, padx=2)
        self.sub_text = tk.Text(f, height=5, wrap=tk.WORD, font=("Microsoft YaHei UI", 11), undo=True)
        self.sub_text.pack(fill=tk.X, pady=4)
        self.sub_text.bind("<<Modified>>", self.sub_modified)

        opt = ttk.Frame(f)
        opt.pack(fill=tk.X, pady=2)
        opt.columnconfigure(1, weight=1)
        ttk.Label(opt, text="字体").grid(row=0, column=0, sticky=tk.W)
        cb = ttk.Combobox(opt, textvariable=self.sub_font, values=fonts)
        cb.grid(row=0, column=1, sticky=tk.EW, padx=4)
        cb.bind("<<ComboboxSelected>>", lambda e: self.sub_schedule())
        ttk.Button(opt, text="浏览...", command=self.sub_pick_font).grid(row=0, column=2, padx=4)
        ttk.Label(opt, text="字号").grid(row=0, column=3, padx=(10, 0))
        ttk.Spinbox(opt, from_=10, to=20, width=4, textvariable=self.sub_size,
                    command=self.sub_schedule).grid(row=0, column=4, padx=4)
        ttk.Label(opt, text="笔画粗细 (阈值)").grid(row=0, column=5, padx=(10, 0))
        ttk.Scale(opt, from_=220, to=30, variable=self.sub_thr, length=int(140 * self.k),
                  command=lambda v: self.sub_schedule()).grid(row=0, column=6, padx=4)

        self.sub_stat = tk.StringVar()
        self.sub_stat_l = ttk.Label(f, textvariable=self.sub_stat)
        self.sub_stat_l.pack(anchor=tk.W, pady=(6, 0))

        sec = self.sec_area(f)
        sec.pack(fill=tk.BOTH, expand=True, pady=(10, 6))
        pf = ttk.Frame(sec.body, padding=(0, 6))
        self.sec_add(sec, "滚动效果", pf)
        self.sz = max(2, round(2 * self.k))            # 整条预览放大倍数
        self.zc = max(6, round(6 * self.k))            # 点阵放大图每点像素
        self.sub_canvas = tk.Canvas(pf, height=self.sz * 16 + 16, bg="#101018", highlightthickness=0)
        hs = ttk.Scrollbar(pf, orient=tk.HORIZONTAL, command=self.sub_canvas.xview)
        self.sub_canvas.configure(xscrollcommand=hs.set)
        self.sub_canvas.pack(fill=tk.X, padx=4, pady=4)
        hs.pack(fill=tk.X, padx=4)
        ttk.Label(pf, text="FPGA 显示效果, 红线为一屏宽度 640 像素, 可左右拖动滚动条",
                  style="Hint.TLabel").pack(anchor=tk.W, padx=4)
        zf = ttk.Frame(sec.body, padding=(0, 6))
        self.sec_add(sec, "点阵放大", zf)
        ttk.Label(zf, text="汉字的 16x16 点阵放大图, 笔画粘连或缺笔时可调整字体 / 字号 / 笔画粗细",
                  style="Hint.TLabel").pack(anchor=tk.W, padx=4)
        self.sub_zoom = tk.Canvas(zf, height=self.zc * 16 + 8, bg="#101018", highlightthickness=0)
        self.sub_zoom.pack(fill=tk.BOTH, expand=True, padx=4, pady=4)
        self.sub_zoom.bind("<Configure>", lambda e: self.sub_draw_zoom())

        of = ttk.Frame(f)
        of.pack(fill=tk.X)
        of.columnconfigure(1, weight=1)
        self.path_row(of, 0, "输出目录", self.sub_out, self.sub_pick_out, True)
        ttk.Button(f, text="生成 SUB.TXT / SUB.FNT", style="Big.TButton", command=self.sub_save).pack(pady=6)
        self.sub_sample()

    def sub_sample(self):
        self.sub_text.delete("1.0", tk.END)
        self.sub_text.insert("1.0", "欢迎使用安路 FPGA 多媒体播放器 -- HX4S20C 开发板, HDMI 1280x800, "
                                    "支持图片轮播、转场特效、OSD 字幕与 WAV 音乐播放!")

    def sub_open(self):
        p = filedialog.askopenfilename(title="打开字幕文本", filetypes=[("文本", "*.txt"), ("所有文件", "*.*")])
        if not p:
            return
        raw = open(p, "rb").read()
        for enc in ("utf-8-sig", "gbk"):
            try:
                text = raw.decode(enc)
                break
            except UnicodeDecodeError:
                continue
        else:
            messagebox.showerror("字幕", "无法识别文本编码 (支持 UTF-8 / GBK)")
            return
        self.sub_text.delete("1.0", tk.END)
        self.sub_text.insert("1.0", text.strip())

    def sub_pick_font(self):
        p = filedialog.askopenfilename(title="选择字体", initialdir=msub.WIN_FONTS,
                                       filetypes=[("字体", "*.ttf *.ttc *.otf"), ("所有文件", "*.*")])
        if p:
            self.sub_font.set(os.path.normpath(p))
            self.sub_schedule()

    def sub_pick_out(self):
        d = filedialog.askdirectory(title="选择输出目录 (可直接选 TF 卡根目录)", initialdir=self.sub_out.get())
        if d:
            self.sub_out.set(os.path.normpath(d))

    def sub_modified(self, _e=None):
        if self.sub_text.edit_modified():
            self.sub_text.edit_modified(False)
            self.sub_schedule()

    def sub_schedule(self):
        if self.sub_job:
            self.after_cancel(self.sub_job)
        self.sub_job = self.after(250, self.sub_update)

    def sub_build(self):
        text = self.sub_text.get("1.0", tk.END).strip()
        notes = []
        try:
            size = int(self.sub_size.get())
        except (tk.TclError, ValueError):
            size = 16
        font = self.sub_font.get().strip() or None
        if font and not os.path.exists(font):
            font = None
        codes, fnt, wide = msub.build(text, font, size, int(self.sub_thr.get()), log=notes.append)
        return text, codes, fnt, wide, notes

    def sub_update(self):
        self.sub_job = None
        try:
            text, codes, fnt, wide, notes = self.sub_build()
        except Exception as e:
            self.sub_result = None
            self.sub_stat.set(f"无法生成: {e}")
            self.sub_stat_l.configure(foreground=C_ERR)
            self.sub_canvas.delete("all")
            self.sub_zoom.delete("all")
            return
        self.sub_result = (codes, fnt, wide)
        loop = (len(codes) * 8 + 640) / 60.0
        s = (f"{len(codes)}/{msub.TXT_MAX} 字节    汉字 {len(wide)}/{msub.MAX_WIDE} 个    "
             f"滚动一遍约 {loop:.0f} 秒")
        if notes:
            s += "    " + "  ".join(n.replace("[提示] ", "") for n in notes)
        self.sub_stat.set(s)
        self.sub_stat_l.configure(foreground=C_ERR if notes else C_OK)

        # 整条字幕: 与 video_compositor 相同的 8x16 字符格, 颜色 FFE060
        w = max(len(codes) * 8, 640)
        im = Image.new("RGB", (w, 16), (16, 16, 24))
        px = im.load()
        for i, c in enumerate(codes):
            rows = glyph_rows(c, fnt, self.ascii_rom)
            for r in range(16):
                v = rows[r]
                for b in range(8):
                    if v & (0x80 >> b):
                        px[i * 8 + b, r] = (255, 224, 96)
        z = self.sz
        big = im.resize((w * z, 16 * z), Image.Resampling.NEAREST)
        self.sub_prev_tk = ImageTk.PhotoImage(big)
        cv = self.sub_canvas
        cv.delete("all")
        cv.create_image(0, 8, anchor=tk.NW, image=self.sub_prev_tk)
        for x in range(640 * z, w * z + 1, 640 * z):
            cv.create_line(x, 0, x, 16 * z + 16, fill="#f33", dash=(4, 3))
        cv.configure(scrollregion=(0, 0, w * z, 16 * z + 16))
        self.sub_draw_zoom()

    def sub_draw_zoom(self):
        """汉字 16x16 点阵放大图, 按画布大小自动换行"""
        zc = self.sub_zoom
        zc.delete("all")
        if not self.sub_result:
            return
        _, fnt, wide = self.sub_result
        d = self.zc
        cw, ch = zc.winfo_width(), zc.winfo_height()
        x0, y0 = 4, 4
        for _, k in sorted(wide.items(), key=lambda t: t[1]):
            if x0 + 16 * d > cw:
                x0, y0 = 4, y0 + 16 * d + 8
            if y0 + 16 * d > ch:
                break
            for half in (0, 1):
                base = (2 * k + half) * 16
                for r in range(16):
                    v = fnt[base + r]
                    for b in range(8):
                        if v & (0x80 >> b):
                            x = x0 + (half * 8 + b) * d
                            zc.create_rectangle(x, y0 + r * d, x + d - 1, y0 + r * d + d - 1,
                                                fill="#ffe060", outline="")
            x0 += 16 * d + 10

    def sub_save(self):
        if self.sub_job:
            self.after_cancel(self.sub_job)
        self.sub_update()
        if not self.sub_result:
            messagebox.showerror("字幕", self.sub_stat.get())
            return
        codes, fnt, wide = self.sub_result
        if not codes:
            messagebox.showinfo("字幕", "字幕内容为空")
            return
        out = self.sub_out.get()
        if os.path.normcase(os.path.abspath(out)) == os.path.normcase(SUB_ROOT):
            out = self.ask_folder("生成字幕", SUB_ROOT, "文件夹内为 SUB.TXT 与 SUB.FNT")
            if not out:
                return
        try:
            os.makedirs(out, exist_ok=True)
            with open(os.path.join(out, "SUB.TXT"), "wb") as fp:
                fp.write(codes)
            self.log(f"SUB.TXT : {len(codes)} 字节 -> {out}")
            fpath = os.path.join(out, "SUB.FNT")
            if wide:
                with open(fpath, "wb") as fp:
                    fp.write(fnt)
                self.log(f"SUB.FNT : 2048 字节, {len(wide)} 个汉字")
            elif os.path.exists(fpath):
                os.remove(fpath)        # 旧字库已无用, 避免写入 TF 卡时混淆
                self.log("纯 ASCII 字幕, 已删除旧的 SUB.FNT")
            else:
                self.log("纯 ASCII 字幕, 不需要 SUB.FNT")
        except OSError as e:
            messagebox.showerror("字幕", str(e))
            return
        self.sd_txt.set(os.path.join(out, "SUB.TXT"))      # 写入 TF 卡页面改用这一次的结果
        self.sd_fnt.set(os.path.join(out, "SUB.FNT"))
        self.status.set("字幕已生成")
        self.toast("字幕已生成")

    # ------------------------------------------------------------------ 写入 TF 卡
    def build_sync_tab(self):
        f = self.page("  写入TF卡  ", 10)
        f.columnconfigure(1, weight=1)
        self.sd_drive = tk.StringVar()
        self.sd_keep = tk.BooleanVar(value=False)
        self.sd_folder = tk.BooleanVar(value=True)
        self.sd_reset = tk.BooleanVar(value=False)            # 板卡设置 SETTINGS.BIN 恢复出厂默认
        self.sd_list, self.sd_list_dir = [], None            # 播放列表 [[BMP 路径, 秒数]], 来自哪个图片目录
        self.sd_dur = tk.StringVar(value=str(ssd.DUR_DEFAULT))
        self.sd_use = {k: tk.BooleanVar(value=True) for k in ("img", "wav", "txt", "fnt")}
        sub = latest_sub(SUB_ROOT)
        self.sd_txt = tk.StringVar(value=os.path.join(sub, "SUB.TXT"))
        self.sd_fnt = tk.StringVar(value=os.path.join(sub, "SUB.FNT"))

        ttk.Label(f, text="TF 卡").grid(row=0, column=0, sticky=tk.W, padx=4)
        self.sd_combo = ttk.Combobox(f, textvariable=self.sd_drive)
        self.sd_combo.grid(row=0, column=1, sticky=tk.EW, padx=4)
        self.sd_combo.bind("<<ComboboxSelected>>", lambda e: self.sd_check())
        bf = ttk.Frame(f)
        bf.grid(row=0, column=2, sticky=tk.W)
        ttk.Button(bf, text="刷新", command=self.sd_refresh).pack(side=tk.LEFT, padx=2)
        ttk.Button(bf, text="浏览...", command=self.sd_pick).pack(side=tk.LEFT, padx=2)
        self.sd_drv_info = tk.StringVar()
        self.sd_drv_l = ttk.Label(f, textvariable=self.sd_drv_info, wraplength=int(700 * self.k))
        self.sd_drv_l.grid(row=1, column=1, columnspan=2, sticky=tk.W, padx=4)

        sec = self.sec_area(f)
        sec.grid(row=2, column=0, columnspan=3, sticky=tk.NSEW, pady=(12, 4))
        f.rowconfigure(2, weight=1)
        srcp = ttk.Frame(sec.body, padding=(2, 8))
        self.sec_add(sec, "写入内容", srcp)
        ttk.Label(srcp, text="默认取前面几页最近一次的输出 (都在 输出/ 目录下), 可点“浏览...”换成以前的结果",
                  style="Hint.TLabel").pack(anchor=tk.W, pady=(0, 4))
        src = ttk.Frame(srcp)
        src.pack(fill=tk.X)
        src.columnconfigure(2, weight=1)
        rows = (("img", "图片目录", self.sd_img, lambda: self.sd_pick_path(self.sd_img, True)),
                ("wav", "背景音乐", self.sd_wav, lambda: self.sd_pick_path(self.sd_wav, False)),
                ("txt", "字幕 SUB.TXT", self.sd_txt, lambda: self.sd_pick_path(self.sd_txt, False)),
                ("fnt", "字库 SUB.FNT", self.sd_fnt, lambda: self.sd_pick_path(self.sd_fnt, False)))
        for r, (k, label, var, cmd) in enumerate(rows):
            ttk.Checkbutton(src, variable=self.sd_use[k], command=self.sd_check).grid(row=r, column=0)
            ttk.Label(src, text=label).grid(row=r, column=1, sticky=tk.W, padx=4, pady=2)
            ttk.Entry(src, textvariable=var).grid(row=r, column=2, sticky=tk.EW, padx=4, pady=2)
            ttk.Button(src, text="浏览...", command=cmd).grid(row=r, column=3, padx=4, pady=2)

        opt = ttk.Frame(srcp)
        opt.pack(fill=tk.X, pady=(10, 0))
        ttk.Checkbutton(opt, text="按文件夹分类写入: IMG\\ 图片, MUSIC\\ 音乐, SUB\\ 字幕, 根目录 PLAY.CFG 播放列表 (推荐)",
                        variable=self.sd_folder, command=self.sd_check).pack(anchor=tk.W)
        ttk.Checkbutton(opt, text="保留 TF 卡上原有文件 (不勾选则先清空根目录, System Volume Information 和板卡设置除外)",
                        variable=self.sd_keep).pack(anchor=tk.W)
        ttk.Checkbutton(opt, text="板卡设置恢复出厂默认 (重写 SETTINGS.BIN: 亮度 / 音量 / 画面模式 / 休眠等)",
                        variable=self.sd_reset, command=self.sd_check).pack(anchor=tk.W)

        plf = ttk.Frame(sec.body, padding=(2, 8))
        self.sec_add(sec, "播放列表", plf)
        ttk.Label(plf, text="列表顺序 = 播放顺序; 时长 = 自动轮播时每张停留的秒数",
                  style="Hint.TLabel").grid(row=2, column=0, columnspan=2, sticky=tk.W, pady=(4, 0))
        plf.rowconfigure(0, weight=1)
        plf.columnconfigure(0, weight=1)
        ptv = ttk.Treeview(plf, columns=("no", "name", "res", "dur"), show="headings", height=6, selectmode="extended")
        for c, t, w in (("no", "顺序", 50), ("name", "图片", 420), ("res", "分辨率", 100), ("dur", "时长 (秒)", 80)):
            ptv.heading(c, text=t)
            ptv.column(c, width=int(w * self.k), stretch=(c == "name"), anchor=tk.W if c == "name" else tk.CENTER)
        ptv.grid(row=0, column=0, sticky=tk.NSEW)
        psb = ttk.Scrollbar(plf, command=ptv.yview)
        ptv.configure(yscrollcommand=psb.set)
        psb.grid(row=0, column=1, sticky=tk.NS)
        self.sd_ptree = ptv
        pb = ttk.Frame(plf)
        pb.grid(row=1, column=0, columnspan=2, sticky=tk.W, pady=(4, 0))
        ttk.Button(pb, text="上移", command=lambda: self.sd_move(-1)).pack(side=tk.LEFT, padx=2)
        ttk.Button(pb, text="下移", command=lambda: self.sd_move(1)).pack(side=tk.LEFT, padx=2)
        ttk.Label(pb, text="   时长").pack(side=tk.LEFT)
        ttk.Spinbox(pb, from_=1, to=ssd.DUR_MAX, width=5, textvariable=self.sd_dur).pack(side=tk.LEFT, padx=4)
        ttk.Label(pb, text="秒").pack(side=tk.LEFT)
        ttk.Button(pb, text="设给选中", command=lambda: self.sd_set_dur(False)).pack(side=tk.LEFT, padx=(8, 2))
        ttk.Button(pb, text="设给全部", command=lambda: self.sd_set_dur(True)).pack(side=tk.LEFT, padx=2)
        ttk.Button(pb, text="恢复 (按图片页转换结果)", command=lambda: self.sd_load_list(True)).pack(side=tk.LEFT, padx=(8, 2))

        lsf = ttk.Frame(sec.body, padding=(2, 8))
        self.sec_add(sec, "文件清单", lsf)
        tv = ttk.Treeview(lsf, columns=("dst", "src", "size", "st"), show="headings", height=7)
        for c, t, w in (("dst", "TF 卡文件", 110), ("src", "来源", 420), ("size", "大小", 80), ("st", "状态", 200)):
            tv.heading(c, text=t)
            tv.column(c, width=int(w * self.k), stretch=(c == "src"))
        tv.pack(fill=tk.BOTH, expand=True)
        self.sd_tree = tv
        self.sd_sum = tk.StringVar()
        ttk.Label(lsf, textvariable=self.sd_sum).pack(anchor=tk.W, pady=(6, 0))

        bb = ttk.Frame(f)
        bb.grid(row=7, column=0, columnspan=3, pady=8)
        ttk.Button(bb, text="检查", command=self.sd_check).pack(side=tk.LEFT, padx=6)
        ttk.Button(bb, text="写入 TF 卡", style="Big.TButton", command=self.sd_write).pack(side=tk.LEFT, padx=6)
        ttk.Button(bb, text="打开 TF 卡", command=self.sd_open).pack(side=tk.LEFT, padx=6)
        self.info_link(f, (
            "TF 卡需为 FAT32 (32 GB 及以下默认即是), 最多 16 张图片. 分类写入时 FPGA 读 IMG / MUSIC / SUB 文件夹, "
            "按 PLAY.CFG 的顺序和秒数播放 (PLAY.CFG 可以用记事本直接改: 调换行的顺序 = 改播放顺序); "
            "不分类时全部放根目录, 按目录顺序每张 4 秒, 保留原文件时卡上已有的其他 WAV/TXT/FNT 可能被优先使用. "
            "写完请先安全弹出再拔卡.")).grid(row=7, column=2, sticky=tk.E, padx=4)
        self.nb.bind("<<NotebookTabChanged>>", lambda e: self.sd_on_tab())
        self.sd_refresh()

    def sd_on_tab(self):
        if self.nb.index("current") == 3:
            self.sd_check()

    def sd_refresh(self):
        drives = list_drives()
        old = getattr(self, "sd_drives", {})
        self.sd_combo.configure(values=[d[1] for d in drives])
        self.sd_drives = {d[1]: d[0] for d in drives}
        cur = self.sd_drive.get().strip()
        # 没选过, 或原来选的可移动磁盘已拔出时, 默认选第一个; 手动浏览的目录保持不变
        if drives and (not cur or (cur in old and cur not in self.sd_drives)):
            self.sd_drive.set(drives[0][1])
        if not drives:
            self.sd_drv_info.set("未发现可移动磁盘, 请插入读卡器, 或点“浏览...”手动选择")
        self.sd_check()

    def sd_target(self):
        v = self.sd_drive.get().strip()
        v = getattr(self, "sd_drives", {}).get(v, v)
        if len(v) == 2 and v[1] == ":":
            v += os.sep
        return v

    def sd_pick(self):
        d = filedialog.askdirectory(title="选择 TF 卡根目录")
        if d:
            self.sd_drive.set(os.path.normpath(d))
            self.sd_check()

    def sd_pick_path(self, var, is_dir):
        if is_dir:
            p = filedialog.askdirectory(initialdir=var.get())
        else:
            p = filedialog.askopenfilename(initialdir=os.path.dirname(var.get()))
        if p:
            var.set(os.path.normpath(p))
            self.sd_check()

    def sd_open(self):
        t = self.sd_target()
        if t and os.path.isdir(t) and hasattr(os, "startfile"):
            os.startfile(t)

    def sd_load_list(self, force=False):
        """图片目录变了 (或点 "恢复") 时重新生成播放列表: 可用的 BMP 按文件名排序,
        秒数取该目录中 PLAY.CFG (图片页转换时写入) 的设置, 没有则为默认"""
        d = self.sd_img.get()
        if d == self.sd_list_dir and not force:
            return
        self.sd_list_dir = d
        names = sorted(n for n in os.listdir(d) if n.lower().endswith(".bmp")) if os.path.isdir(d) else []
        good = [os.path.join(d, n) for n in names if ssd.bmp_ok(os.path.join(d, n))][:ssd.MAX_IMG]
        durs = {}
        cfg = ssd.read_cfg(os.path.join(d, ssd.CFG_NAME)) if os.path.isdir(d) else []
        base = [os.path.basename(p) for p in good]
        order = []
        for n, dsec, note in cfg:
            p = good[base.index(note)] if note in base else (good[n - 1] if n <= len(good) else None)
            if p and p not in durs:
                durs[p] = dsec or ssd.DUR_DEFAULT
                order.append(p)
        order += [p for p in good if p not in durs]
        self.sd_list = [[p, durs.get(p, ssd.DUR_DEFAULT)] for p in order]
        self.sd_ptree_fill()

    def sd_ptree_fill(self, sel=()):
        tv = self.sd_ptree
        top = tv.yview()[0]
        tv.delete(*tv.get_children())
        for i, (p, dsec) in enumerate(self.sd_list):
            try:
                with Image.open(p) as im:
                    res = f"{im.size[0]}x{im.size[1]}"
            except Exception:
                res = "?"
            iid = tv.insert("", tk.END, values=(f"{i + 1:02d}", os.path.basename(p), res, dsec))
            if i in sel:
                tv.selection_add(iid)
                tv.focus(iid)
        if sel:
            tv.update_idletasks()
            tv.yview_moveto(top)                    # 上移 / 下移 / 设时长后不跳回顶部
            tv.see(tv.get_children()[sel[0]])

    def sd_psel(self):
        kids = self.sd_ptree.get_children()
        return sorted(kids.index(i) for i in self.sd_ptree.selection())

    def sd_move(self, step):
        sel = self.sd_psel()
        if not sel or (step < 0 and sel[0] == 0) or (step > 0 and sel[-1] == len(self.sd_list) - 1):
            return
        for i in (sel if step < 0 else sel[::-1]):
            self.sd_list[i], self.sd_list[i + step] = self.sd_list[i + step], self.sd_list[i]
        self.sd_ptree_fill([i + step for i in sel])
        self.sd_check()

    def sd_set_dur(self, all_):
        try:
            v = max(1, min(ssd.DUR_MAX, int(float(self.sd_dur.get()))))
        except ValueError:
            messagebox.showerror("时长", f"请输入 1~{ssd.DUR_MAX} 的秒数")
            return
        self.sd_dur.set(str(v))
        sel = range(len(self.sd_list)) if all_ else self.sd_psel()
        if not sel:
            messagebox.showinfo("时长", "请先在播放列表中选中图片 (可按住 Ctrl / Shift 多选)")
            return
        for i in sel:
            self.sd_list[i][1] = v
        self.sd_ptree_fill([] if all_ else list(sel))
        self.sd_check()

    def sd_plan(self):
        """返回 (写入计划 [(目标名, 来源, 大小, 状态, 可用)], 选中的 bmp 列表)"""
        plan, bmps = [], []
        fd = self.sd_folder.get()
        pre = {"img": "IMG\\" if fd else "", "wav": "MUSIC\\" if fd else "", "sub": "SUB\\" if fd else ""}
        if self.sd_use["img"].get():
            d = self.sd_img.get()
            self.sd_load_list()
            if os.path.isdir(d):
                allb = sorted(set(n for n in os.listdir(d) if n.lower().endswith(".bmp")))
                for n in allb:
                    p = os.path.join(d, n)
                    if not ssd.bmp_ok(p):
                        plan.append(("-", p, os.path.getsize(p), "跳过: 不支持的 BMP (宽高 16~4096, 24/32bit 非压缩)", False))
                    elif p not in [q for q, _ in self.sd_list]:
                        plan.append(("-", p, os.path.getsize(p), "跳过: 超过 16 张", False))
            for p, dsec in self.sd_list:
                bmps.append(p)
                st = f"OK  第 {len(bmps)} 张, {dsec} 秒" if fd else "OK"
                plan.append((f"{pre['img']}IMG{len(bmps):02d}.BMP", p, os.path.getsize(p), st, True))
            if not bmps:
                plan.append(("IMG??.BMP", d, 0, "没有可用图片, 请先在“图片”页转换", False))
            elif fd:
                plan.append((ssd.CFG_NAME, "播放列表 (顺序与时长见上方)", 0, f"OK  {len(bmps)} 行", True))
        for k, name, var in (("wav", f"{pre['wav']}MUSIC.WAV", self.sd_wav), ("txt", f"{pre['sub']}SUB.TXT", self.sd_txt),
                             ("fnt", f"{pre['sub']}SUB.FNT", self.sd_fnt)):
            if not self.sd_use[k].get():
                continue
            p = var.get()
            if not os.path.isfile(p):
                st = "不存在, 将跳过" if k == "fnt" else "不存在, 将跳过 (请先生成)"
                plan.append((name, p, 0, st, False))
                continue
            size, st, ok = os.path.getsize(p), "OK", True
            if k == "wav":
                try:
                    i = cwav.wav_info(p)
                    st = f"OK  {i['rate']} Hz {i['chans']} 声道 {i['seconds']:.{0 if i['seconds'] >= 10 else 1}f} 秒"
                    if not i["fpga_ok"]:
                        st, ok = "格式不支持, 请先在“音乐”页转换", False
                except Exception as e:
                    st, ok = f"无法解析: {e}", False
            elif k == "fnt" and size != 2048:
                st, ok = "大小应为 2048 字节", False
            elif k == "txt" and size > msub.TXT_MAX:
                st = f"OK (只显示前 {msub.TXT_MAX} 字节)"
            plan.append((name, p, size, st, ok))
        # 板卡设置 (掉电记忆): 卡上已有合法的就保留
        t = self.sd_target()
        old = ssd.settings_read(os.path.join(t, ssd.SET_NAME)) if t and os.path.isdir(t) else None
        if self.sd_reset.get():
            st = "恢复出厂默认"
        elif old is not None:
            st = "保留卡上的设置: " + ssd.settings_text(old)
        else:
            st = "新建 (出厂默认)"
        plan.append((ssd.SET_NAME, "板卡设置 (掉电记忆, FPGA 会写回)", 512, st, True))
        return plan, bmps

    def sd_check(self):
        t = self.sd_target()
        info = drive_info(t) if t else None
        warn = False
        if not t:
            msg = "请选择 TF 卡"
        elif not os.path.isdir(t):
            msg, warn = f"找不到 {t}", True
        elif info:
            label, fs, total, free = info
            msg = f"卷标 [{label or '无'}]  {fs}  容量 {human(total)}  可用 {human(free)}"
            if fs.upper() != "FAT32":
                msg += "\n⚠ 不是 FAT32, FPGA 无法读取, 请先格式化为 FAT32"
                warn = True
            if ssd.is_system_root(t):
                msg += "\n⚠ 这是系统盘!"
                warn = True
        else:
            msg = t
        self.sd_drv_info.set(msg)
        self.sd_drv_l.configure(foreground=C_ERR if warn else C_OK)

        plan, _ = self.sd_plan()
        self.sd_tree.delete(*self.sd_tree.get_children())
        total = 0
        for dst, src, size, st, ok in plan:
            self.sd_tree.insert("", tk.END, values=(dst, src, human(size) if size else "", st))
            total += size if ok else 0
        n_ok = sum(1 for p in plan if p[4])
        s = f"将写入 {n_ok} 个文件, 共 {human(total)}"
        if info and total > info[3] and self.sd_keep.get():
            s += "    ⚠ TF 卡剩余空间不足"
        self.sd_sum.set(s)
        return plan

    def sd_write(self):
        t = self.sd_target()
        if not t or not os.path.isdir(t):
            messagebox.showerror("写入 TF 卡", "请先选择 TF 卡 (盘符或根目录)")
            return
        plan = self.sd_check()
        _, bmps = self.sd_plan()
        files = {name.split("\\")[-1]: src for name, src, _, _, ok in plan if ok}
        if not [k for k in files if k != ssd.SET_NAME]:
            messagebox.showerror("写入 TF 卡", "没有可写入的文件")
            return
        info = drive_info(t)
        if ssd.is_system_root(t) and not messagebox.askyesno(
                "危险", f"{t} 是系统盘根目录!\n确定要继续吗?", icon="warning", default="no"):
            return
        if info and info[1].upper() != "FAT32" and not messagebox.askyesno(
                "文件系统", f"{t} 的文件系统是 {info[1]}, 不是 FAT32, FPGA 读不到.\n仍然写入?", icon="warning"):
            return
        keep = self.sd_keep.get()
        fd = self.sd_folder.get()
        reset = self.sd_reset.get()
        durs = [d for _, d in self.sd_list][:len(bmps)]
        q = f"写入 {t}:\n\n  图片 {len(bmps)} 张" + (" (IMG 文件夹, 播放列表 PLAY.CFG)\n" if fd else " (根目录)\n")
        q += "".join(f"  {n}\n" for n in ("MUSIC.WAV", "SUB.TXT", "SUB.FNT") if n in files)
        q += ("\n保留卡上原有文件" + (" (IMG / MUSIC / SUB 文件夹会先清空)." if fd else ".")) if keep \
            else f"\n⚠ 将先删除 {t} 根目录下的所有文件和文件夹 (板卡设置 SETTINGS.BIN 除外)!"
        if self.sd_reset.get():
            q += "\n板卡设置将恢复出厂默认."
        if not messagebox.askyesno("确认写入", q, icon="warning" if not keep else "question"):
            return
        n_total = len(bmps) + sum(1 for n in ("MUSIC.WAV", "SUB.TXT", "SUB.FNT") if n in files)
        count = [0]

        def log(m):
            self.log(m)
            if "->" in m:
                count[0] += 1
                self.msgq.put(("prog", count[0] * 100 / n_total))

        def work():
            ssd.sync(t, bmps, files.get("MUSIC.WAV"), files.get("SUB.TXT"), files.get("SUB.FNT"), keep, log,
                     folder=fd, durs=durs, reset_settings=reset)
        self.run_bg("写入 TF 卡", work, done=lambda r: (self.sd_check(), messagebox.showinfo(
            "写入 TF 卡", "写入完成.\n请在系统托盘中“安全弹出”后再拔卡, 插入开发板上电即可.")))


# ---------------------------------------------------------------------- 磁盘信息
def list_drives():
    """返回 [(根目录, 显示文字)], 仅列出可移动磁盘 (Windows)"""
    if os.name != "nt":
        return []
    import ctypes
    k32 = ctypes.windll.kernel32
    mask = k32.GetLogicalDrives()
    out = []
    for i, letter in enumerate(string.ascii_uppercase):
        if not mask & (1 << i):
            continue
        root = f"{letter}:\\"
        if k32.GetDriveTypeW(root) != 2:        # DRIVE_REMOVABLE
            continue
        info = drive_info(root)
        if info:
            label, fs, total, _ = info
            out.append((root, f"{letter}:  [{label or '可移动磁盘'}]  {fs}  {human(total)}"))
        else:
            out.append((root, f"{letter}:  (未插卡)"))
    return out


def drive_info(root):
    """返回 (卷标, 文件系统, 总容量, 可用空间) 或 None"""
    if os.name != "nt" or not os.path.isdir(root):
        return None
    import ctypes
    k32 = ctypes.windll.kernel32
    drv = os.path.splitdrive(os.path.abspath(root))[0] + "\\"
    label = ctypes.create_unicode_buffer(261)
    fs = ctypes.create_unicode_buffer(261)
    old = k32.SetErrorMode(1)                   # 读卡器无卡时不弹系统对话框
    try:
        if not k32.GetVolumeInformationW(drv, label, 261, None, None, None, fs, 261):
            return None
        free, total = ctypes.c_ulonglong(0), ctypes.c_ulonglong(0)
        k32.GetDiskFreeSpaceExW(drv, ctypes.byref(free), ctypes.byref(total), None)
        return label.value, fs.value, total.value, free.value
    finally:
        k32.SetErrorMode(old)


def main():
    if os.name == "nt":
        try:                                    # 高分屏下字体清晰
            import ctypes
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except Exception:
            pass
    app = App()
    app.mainloop()


if __name__ == "__main__":
    main()

