"""生成报告用架构图与确认时序图（Pillow，纯本地）。"""
from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
FONT = r"C:\Windows\Fonts\msyh.ttc"
FONT_B = r"C:\Windows\Fonts\msyhbd.ttc"
OUT = ROOT / "docs"

INK = "#15211c"
SOFT = "#40534a"
MUTED = "#7a887f"
PAPER = "#f6f3ea"
FOREST = "#14251e"
FOREST2 = "#1c3329"
LIME = "#d9f7a8"
LIME2 = "#eef9d8"
LINE = "#cfd8c1"
WHITE = "#fffdf8"
AMBER = "#f4e4bd"


def font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(FONT_B if bold else FONT, size)


def wrap(draw: ImageDraw.ImageDraw, text: str, fnt, width: int) -> list[str]:
    lines = []
    for raw in text.split("\n"):
        if not raw:
            lines.append("")
            continue
        current = ""
        for ch in raw:
            if draw.textlength(current + ch, font=fnt) <= width:
                current += ch
            else:
                lines.append(current)
                current = ch
        lines.append(current)
    return lines


def text_block(draw, xy, text, fnt, fill, width, line_gap=8):
    x, y = xy
    for line in wrap(draw, text, fnt, width):
        draw.text((x, y), line, font=fnt, fill=fill)
        y += fnt.size + line_gap
    return y


def box(draw, xy, fill, outline, radius=22, width=2):
    draw.rounded_rectangle(xy, radius=radius, fill=fill, outline=outline, width=width)


def arrow(draw, start, end, fill="#6f8377", width=3, label=None, label_offset=(0, 0)):
    draw.line([start, end], fill=fill, width=width)
    x1, y1 = start
    x2, y2 = end
    # 箭头
    if abs(x2 - x1) >= abs(y2 - y1):
        direction = 1 if x2 > x1 else -1
        points = [(x2, y2), (x2 - 12 * direction, y2 - 7), (x2 - 12 * direction, y2 + 7)]
    else:
        direction = 1 if y2 > y1 else -1
        points = [(x2, y2), (x2 - 7, y2 - 12 * direction), (x2 + 7, y2 - 12 * direction)]
    draw.polygon(points, fill=fill)
    if label:
        lx = (x1 + x2) / 2 + label_offset[0]
        ly = (y1 + y2) / 2 + label_offset[1]
        f = font(16)
        tw = draw.textlength(label, font=f)
        draw.rounded_rectangle((lx - tw / 2 - 7, ly - 12, lx + tw / 2 + 7, ly + 12), radius=6, fill=PAPER)
        draw.text((lx - tw / 2, ly - 10), label, font=f, fill=SOFT)


def architecture():
    scale = 2
    W, H = 1800, 1120
    img = Image.new("RGB", (W * scale, H * scale), PAPER)
    d = ImageDraw.Draw(img)
    d.scale = scale

    def sc(v):
        return int(v * scale)

    # 为了避免 2x 坐标换算，另建一个逻辑图层
    img_small = Image.new("RGB", (W, H), PAPER)
    d = ImageDraw.Draw(img_small)

    d.text((80, 48), "StudyAgent 单 Agent 架构", font=font(40, True), fill=INK)
    d.text((82, 100), "LLM 决定工具选择 · 后端执行真实函数 · 用户确认后才写库", font=font(19), fill=MUTED)

    # 浏览器
    box(d, (80, 160, 1720, 270), WHITE, LINE)
    d.text((112, 182), "浏览器聊天界面", font=font(23, True), fill=INK)
    d.text((112, 218), "自然语言输入 · 待确认卡片 · 执行轨迹侧栏 · 状态与错误提示", font=font(18), fill=SOFT)
    d.rounded_rectangle((1390, 188, 1688, 242), radius=13, fill=LIME2, outline="#c4dca0")
    d.text((1410, 202), "不直接接触 API Key", font=font(17, True), fill="#456331")

    # Flask
    box(d, (80, 320, 1720, 430), "#fbfaf5", LINE)
    d.text((112, 342), "Flask API 层", font=font(23, True), fill=INK)
    d.text((112, 378), "POST /api/chat · POST /api/confirm · GET /api/trace · 会话 Cookie · 输入与响应安全头", font=font(17), fill=SOFT)

    arrow(d, (900, 270), (900, 318), label="HTTP / JSON", label_offset=(0, 0))

    # Agent 大框
    box(d, (80, 490, 1720, 870), "#eef3e8", "#b9c9a8", radius=26)
    d.text((112, 512), "单 Agent 运行时", font=font(21, True), fill=FOREST)

    # LLM 框
    box(d, (112, 560, 610, 830), FOREST, FOREST)
    d.text((142, 585), "LLM 适配层", font=font(21, True), fill=LIME)
    text_block(
        d,
        (142, 630),
        "DeepSeek / OpenAI 兼容\n或 Anthropic Messages 协议\n\n只负责：选择工具、组织回答\n不直接访问数据库\n不持有用户确认权限",
        font(17),
        "#dcebe0",
        430,
        line_gap=7,
    )

    # Agent 循环
    box(d, (670, 550, 1225, 840), WHITE, "#b9c9a8")
    d.text((700, 575), "Agent 主循环", font=font(21, True), fill=INK)
    steps = [
        "1 载入会话 + 系统提示",
        "2 LLM 返回 tool_calls",
        "3 参数校验 / 工具执行",
        "4 结果以 tool 消息回灌",
        "5 最多 6 轮，生成最终回答",
    ]
    y = 620
    for step in steps:
        d.ellipse((702, y + 6, 712, y + 16), fill="#7f9a5e")
        d.text((726, y), step, font=font(17), fill=SOFT)
        y += 37
    d.rounded_rectangle((700, 800, 1195, 830), radius=8, fill="#f7f1df")
    d.text((716, 805), "写入不由模型直接完成", font=font(15, True), fill="#7b5b1e")

    # 工具注册表
    box(d, (1285, 550, 1688, 840), WHITE, "#b9c9a8")
    d.text((1315, 575), "工具注册表", font=font(21, True), fill=INK)
    tools = [
        ("get_assignments", "只读 · 查询作业"),
        ("get_tasks", "只读 · 查询待办"),
        ("create_task", "仅写待确认草稿"),
    ]
    y = 625
    for name, desc in tools:
        d.rounded_rectangle((1310, y, 1660, y + 57), radius=10, fill="#f8faf3", outline="#dbe5cc")
        d.text((1328, y + 8), name, font=font(16, True), fill=FOREST)
        d.text((1328, y + 31), desc, font=font(14), fill=MUTED)
        y += 66

    arrow(d, (610, 695), (668, 695))
    arrow(d, (1225, 695), (1283, 695))

    # SQLite
    box(d, (610, 930, 1190, 1060), "#fdf9ee", "#d8c99f")
    d.text((640, 952), "SQLite（本地真实数据）", font=font(21, True), fill=INK)
    d.text((640, 992), "assignments 作业 · tasks 待办 · pending_actions 待确认", font=font(16), fill=SOFT)
    d.text((640, 1018), "sessions 会话 · tool_call_logs 执行轨迹 · model_call_logs", font=font(15), fill=MUTED)

    arrow(d, (1480, 842), (1480, 930), fill="#7c915e", width=3)
    arrow(d, (1480, 930), (1192, 995), fill="#7c915e", width=3)
    d.rounded_rectangle((1230, 906, 1428, 938), radius=7, fill="#eef6df")
    d.text((1245, 911), "用户确认后写入", font=font(14, True), fill="#57772f")

    # 确认控制
    box(d, (80, 930, 560, 1060), "#f4f8e9", "#c4d5aa")
    d.text((105, 952), "用户确认控制", font=font(19, True), fill=FOREST)
    text_block(
        d,
        (105, 988),
        "POST /api/confirm 只接受当前会话的待确认记录；服务端重新校验后逐项 INSERT。",
        font(14),
        SOFT,
        420,
        line_gap=5,
    )
    arrow(d, (560, 995), (608, 995), fill="#7c915e", width=3)

    # 侧注
    d.text((80, 1082), "关键不变量：模型调用 create_task 只产生 pending；没有用户确认，tasks 表新增数恒为 0。", font=font(15, True), fill="#6b5a2c")

    img = img_small.resize((W * scale, H * scale), Image.LANCZOS)
    img.save(OUT / "architecture.png", quality=95)
    print("wrote", OUT / "architecture.png")


def sequence():
    W, H = 1800, 1120
    img = Image.new("RGB", (W, H), PAPER)
    d = ImageDraw.Draw(img)
    d.text((80, 46), "多步任务与写入确认时序", font=font(40, True), fill=INK)
    d.text((82, 98), "查作业 → 查待办 → 计划 → 暂存 → 用户确认 → 逐项写入", font=font(19), fill=MUTED)

    lanes = [
        ("用户", 220, "#14251e"),
        ("聊天界面", 480, "#2c4a3a"),
        ("Flask / Agent", 790, "#456331"),
        ("LLM", 1100, "#6f7f3c"),
        ("工具 + SQLite", 1460, "#7b5b1e"),
    ]
    top = 180
    for name, x, color in lanes:
        d.rounded_rectangle((x - 92, top, x + 92, top + 54), radius=12, fill=color)
        tw = d.textlength(name, font=font(18, True))
        d.text((x - tw / 2, top + 14), name, font=font(18, True), fill="white")
        d.line((x, top + 54, x, 1035), fill="#d9d4c7", width=2)

    steps = [
        ("1", 220, 480, "输入：查下周作业并排计划", 285),
        ("2", 480, 790, "POST /api/chat", 335),
        ("3", 790, 1100, "messages + 3 个工具 Schema", 390),
        ("4", 1100, 790, "tool_calls: get_assignments / get_tasks", 445),
        ("5", 790, 1460, "执行真实 SQLite 查询", 500),
        ("6", 1460, 790, "真实作业 + 已有待办（JSON）", 555),
        ("7", 790, 1100, "tool 结果回灌，生成计划", 610),
        ("8", 1100, 790, "create_task × 3（只暂存）", 665),
        ("9", 790, 1460, "INSERT pending_actions（不碰 tasks）", 720),
        ("10", 790, 480, "待确认卡片：尚未写入", 775),
        ("11", 220, 480, "点击「确认创建」", 830),
        ("12", 480, 790, "POST /api/confirm", 885),
        ("13", 790, 1460, "重新校验 → 逐项 INSERT tasks", 940),
        ("14", 1460, 790, "真实 task_id（6/7/8）", 995),
    ]
    for num, x1, x2, label, y in steps:
        color = "#7c915e" if x2 > x1 else "#8b6b3c"
        d.line((x1, y, x2, y), fill=color, width=2)
        direction = 1 if x2 > x1 else -1
        d.polygon([(x2, y), (x2 - 11 * direction, y - 6), (x2 - 11 * direction, y + 6)], fill=color)
        f = font(15)
        tw = d.textlength(label, font=f)
        mid = (x1 + x2) / 2
        d.rounded_rectangle((mid - tw / 2 - 8, y - 16, mid + tw / 2 + 8, y + 9), radius=5, fill=PAPER)
        d.text((mid - tw / 2, y - 14), label, font=f, fill=SOFT)
        d.text((x1 + 7 * (1 if x2 > x1 else -1) - 5, y - 32), num, font=font(12, True), fill=MUTED)

    d.rounded_rectangle((980, 1028, 1740, 1076), radius=10, fill="#eef6df", outline="#c4d5aa")
    d.text(
        (1000, 1044),
        "未确认写入 = 0：第 8 步只写 pending_actions，第 13 步才写 tasks。",
        font=font(15, True),
        fill="#57772f",
    )
    img.save(OUT / "confirmation_sequence.png", quality=95)
    print("wrote", OUT / "confirmation_sequence.png")


if __name__ == "__main__":
    OUT.mkdir(exist_ok=True)
    architecture()
    sequence()
