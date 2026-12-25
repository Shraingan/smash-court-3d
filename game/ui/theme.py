"""UI theme: broadcast + poster palette, option lists, texts, easing and colour helpers."""
import colorsys


# --------------------------------------------------------------------------------------------
# palette  (bright poster: paper white, team red / computer blue, ink, a volt-yellow pop)
# --------------------------------------------------------------------------------------------
RED = (0.90, 0.09, 0.17, 1.0)
RED_D = (0.64, 0.03, 0.10, 1.0)
RED_L = (1.00, 0.30, 0.34, 1.0)
BLUE = (0.07, 0.36, 0.88, 1.0)
BLUE_L = (0.36, 0.62, 1.00, 1.0)
ORANGE = (0.98, 0.50, 0.06, 1.0)
VOLT = (1.00, 0.84, 0.05, 1.0)
INK = (0.050, 0.058, 0.130, 1.0)
INK2 = (0.27, 0.30, 0.35, 1.0)
INK3 = (0.52, 0.55, 0.60, 1.0)
INK4 = (0.70, 0.72, 0.76, 1.0)
WHITE = (1.0, 1.0, 1.0, 1.0)
PAPER = (0.985, 0.985, 0.980, 1.0)
LIGHT = (0.925, 0.930, 0.940, 1.0)
LIGHT2 = (0.88, 0.89, 0.905, 1.0)
LINE = (0.82, 0.83, 0.855, 1.0)
# in-match broadcast package: deep navy panels, white data cells, team accents, one gold highlight
NAVY = (0.060, 0.072, 0.185, 1.0)
NAVY_T = (0.082, 0.098, 0.240, 1.0)  # lit top edge of a panel
NAVY_D = (0.030, 0.036, 0.100, 1.0)
NAVY_L = (0.150, 0.180, 0.360, 1.0)
HAIR = (1.0, 1.0, 1.0, 0.13)
MIST = (0.660, 0.700, 0.840, 1.0)    # secondary text on navy
GOLD = (0.985, 0.780, 0.290, 1.0)
TEAM = {'P': (0.890, 0.140, 0.220, 1.0), 'A': (0.120, 0.420, 0.950, 1.0)}
TEAM_D = {'P': (0.660, 0.050, 0.130, 1.0), 'A': (0.050, 0.250, 0.700, 1.0)}
PX = 1 / 540.0      # one design pixel (1080p) in aspect2d units

SK = 0.21       # house slant: x shift per unit of height (~12 deg)
VC = 0.34       # baseline offset (fraction of text scale) that visually centres CJK text on a line

VIEWS = ['第三人称', '第一人称']
MODES = ['单打', '双打']
CONTROL_ROWS = [
    (['W', 'A', 'S', 'D'], '移动'),
    (['Shift'], '冲刺（消耗耐力）'),
    (['空格'], '起跳：空中再选 K / J / I / L 出球'),
    (['Ctrl'], '鱼跃（低球扑救，消耗耐力）'),
    (['J'], '高远 / 挑球'),
    (['K'], '杀球（按住蓄力）；空中按 = 跳杀'),
    (['L'], '吊球 / 放网'),
    (['I'], '平高（高点）/ 平抽（中路）'),
    (['A', 'D'], '挥拍时点按：落点打左 / 右'),
    (['W', 'S'], '挥拍时点按：落点打深 / 短'),
    (['H'], '落点提示 开 / 关'),
    (['V'], '切换 第一 / 第三人称视角'),
    (['M'], '菜单中切换 单打 / 双打'),
    (['F1'], '显示 / 隐藏操作说明'),
    (['Esc'], '暂停'),
]
CONTROL_NOTE = '挥拍前可随时改键换球路，正手 / 反手自动选择'
# in-match panel: two short columns and two footer lines
CONTROL_COLS = (
    (('WASD', '移动'), ('Shift', '冲刺'), ('空格', '起跳'), ('Ctrl', '鱼跃')),
    (('J', '高远 / 挑球'), ('K', '杀球（按住蓄力）'), ('L', '吊球 / 放网'), ('I', '平高 / 平抽')),
)
CONTROL_TIPS = ('挥拍前可随时改键 · 挥拍时点按 WASD 选落点', 'H 落点提示 · V 视角 · Esc 暂停')

DIFF_DESC = {
    '简单': 'AI 反应较慢，回球以稳为主',
    '普通': 'AI 攻守均衡，适合大多数玩家',
    '困难': 'AI 反应迅速，进攻凶狠',
    '自适应': 'AI 会根据比分动态调整，保持势均力敌',
}
DIFFS = ['简单', '普通', '困难', '自适应']
FORMATS = ['11分 · 一局', '21分 · 一局', '21分 · 三局两胜']

EVENT_NAME = 'FEATHER CUP 2026'
EVENT_SUB = '男子单打'
EVENT_ROUND = '决赛'


# --------------------------------------------------------------------------------------------
# small math helpers
# --------------------------------------------------------------------------------------------
def _clamp(v, a=0.0, b=1.0):
    return a if v < a else (b if v > b else v)


def _lerp(a, b, t):
    return a + (b - a) * t


def _lerpc(c1, c2, t):
    return tuple(c1[i] + (c2[i] - c1[i]) * t for i in range(4))


def _alpha(c, a):
    return (c[0], c[1], c[2], c[3] * a)


def _bright(c, k):
    return (min(1.0, c[0] * k), min(1.0, c[1] * k), min(1.0, c[2] * k), c[3])


def _c4(c):
    c = tuple(c)
    return c + (1.0,) * (4 - len(c))


def _lum(c):
    return 0.299 * c[0] + 0.587 * c[1] + 0.114 * c[2]


def ease_out_cubic(t):
    t = _clamp(t)
    return 1 - (1 - t) ** 3


def ease_in_cubic(t):
    t = _clamp(t)
    return t * t * t


def ease_in_out(t):
    t = _clamp(t)
    return t * t * (3 - 2 * t)


def ease_out_back(t, s=1.9):
    t = _clamp(t) - 1
    return t * t * ((s + 1) * t + s) + 1


def _approach(v, target, rate, dt):
    return v + (target - v) * min(1.0, rate * dt)


def _team(color):
    """Map an arbitrary (dark-UI era) colour onto the team palette: 'P' red / 'A' blue / 'N' ink."""
    c = _c4(color)
    h, s, v = colorsys.rgb_to_hsv(c[0], c[1], c[2])
    if s < 0.22:
        return 'N'
    if 0.45 <= h <= 0.75:
        return 'A'
    return 'P'


def _vivid(color, heavy=False):
    """A saturated, mid-value version of `color` that reads on white paper (or carries white text)."""
    c = _c4(color)
    h, s, v = colorsys.rgb_to_hsv(c[0], c[1], c[2])
    if s < 0.22:
        return NAVY_L
    if heavy and (h < 0.075 or h > 0.93):
        return TEAM['P']
    if 0.52 <= h <= 0.70:
        return TEAM['A']
    if 0.40 <= h < 0.52:            # teal / cyan family -> deep teal
        r, g, b = colorsys.hsv_to_rgb(h, max(s, 0.85), 0.72)
        return (r, g, b, 1.0)
    if 0.10 <= h < 0.18:            # yellow / amber -> volt
        return (0.99, 0.74, 0.02, 1.0)
    r, g, b = colorsys.hsv_to_rgb(h, max(s, 0.86), _clamp(v, 0.80, 0.95))
    return (r, g, b, 1.0)


def _on(col):
    """Readable text colour on a filled block of colour `col`."""
    return INK if _lum(col) > 0.62 else WHITE


# --------------------------------------------------------------------------------------------
# layers / animation plumbing
# --------------------------------------------------------------------------------------------
_ANCHORS = ('tl', 'tc', 'tr', 'l', 'c', 'r', 'bl', 'bc', 'br')
