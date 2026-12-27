# AGENTS.md — 给接手开发的 AI Agent / 开发者

极速羽球 3D（Smash Court）：Python 3.12 + Panda3D 1.10 的单机 3D 羽毛球游戏，所有模型、贴图都由代码程序化生成；音效大部分也是，只有击球和挥拍用真实录音（CC0，写在 `audio/samples.py` 里）。没有单独的素材文件。

## 运行与打包（Windows）
- 环境：`.venv`（`py -3.12 -m venv .venv`，`pip install panda3d pyinstaller`）
- 运行：`.venv\Scripts\python.exe main.py`（或双击 `run_game.bat`）
- 打包：`build_exe.bat` → `dist\极速羽球3D\极速羽球3D.exe`
- 自检：`python main.py --selftest <输出目录>`：自动开局、截 3 张图（菜单 / 发球 / 发球后）并退出，控制台打印 `SELFTEST OK fps=...`。每次改动后至少跑一次。

## 代码结构（game/）
`app.py` 的 `Game` 是主循环 + 状态机（menu → serve → rally → point → end），同时也是各系统共享的「世界」对象。每个系统只做一件事，通过 `self.g` 访问世界。

| 目录 / 文件 | 内容 |
|---|---|
| `app.py` | 组装各系统、状态机、比赛流程、每帧顺序 |
| `config.py` | 所有可调数值：耐力、球速、落点深度、移动、起跳、鱼跃、击球范围、步法辅助（**调手感先看这里**） |
| `controls.py` | 键位、方向键点按选落点 |
| `sim/` | **纯规则与物理**：`physics.py` 飞行与球路求解、`flight.py` 出球 / 擦网 / 预测 / 落地、`shots.py` 按键 + 击球高度 + 是否腾空 → 实际球路与动作、`rules.py` 计分 / 发球轮换 / 界内判定、`intercept.py` 最佳击球点与站位 |
| `actors/` | **球员行为**：`athlete.py` 状态、`movement.py` 跑动 / 起跳 / 步法辅助、`hitting.py` 挥拍 / 蓄力 / 击球 / 发球、`diving.py` 鱼跃、`anticipation.py` 准备姿态 |
| `ai/` | `controller.py` 电脑球员（每人一个）、`doubles.py` 双打阵型与分工 |
| `anim/` | **动作**：`skeleton.py` 骨长与 IK、`poses.py` 关键姿势、`clips.py` 关键帧动作、`stances.py` 持拍 / 架拍、`footwork.py` 步法引擎、`character.py` 每帧分层合成 |
| `models/` | **模型**：`primitives.py` 基础网格（朝向镜头的面片用 `sprite`，贴地的用 `quad`）、`surface.py` 光滑曲面、`player.py` 人物骨架与外形、`racket.py`、`shuttle.py` |
| `arena/` | `court.py` 地胶与球网、`architecture.py` 场馆、`crowd.py` 观众、`officials.py` 裁判与转播设施、`common.py` 公用函数 |
| `view/` | `camera.py` 第三人称与菜单镜头、`first_person.py` 第一人称、`effects.py` 特效、`shaders.py` GLSL、`hud_feed.py` 把游戏状态送到界面 |
| `ui/` | `theme.py` 配色文案、`textures.py`、`widgets.py`、`base.py`，以及 `menu.py` / `hud.py` / `minimap.py` / `tags.py` / `overlays.py` |
| `audio/` | `sound.py` 生成并播放音效，缓存到 `%APPDATA%\SmashCourt3D\sounds`（改了合成就把 `VERSION` 加 1）；`samples.py` 击球和挥拍的真实录音，由 `tools/make_samples.py` 生成，不要手改 |

依赖方向：`config` ← `sim` ← `actors` / `ai` ← `app`；`anim` 只依赖 `models`；`sim/rules.py`、`sim/shots.py`、`sim/physics.py` 不碰渲染。

### 动作系统要点
- 每帧分层：击球动作或站姿 → 惯性过渡（保留原有速度，不会突然跳变）→ 步法与躯干 → 起跳层 → 视线 → IK。
- `footwork.py`：脚踩地后世界坐标锁死，抬脚时按速度预测落点。不要再用正弦摆腿。跑动时脚收窄到髋下，髋转向移动方向；慢速横移为并步，快速为交叉步。
- 按下击球键后球拍立刻架起、人照常跑，`hitting.py` 算出球到拍面的时间，到点才全速挥拍（只有按住 K 蓄力会停在引拍姿势 `Clip.hold_at`），并用 `reach_for` 让拍头对准球。
- 起跳是独立动作：高度在 `Athlete.z`，腿部姿势由起跳层控制，任何高点球路都能在空中打。

## 测试
- `python -m unittest discover -s tests`：双打轮换、局点封顶、空中四种球路、脚不打滑。
- `python tools/simulate.py --diff 普通 --mode 双打 --view 第一人称`：脚本玩家打一场，看比分、回合数、拍球间距。改玩法后必跑。
- `python main.py --selftest <目录>`：真实窗口截图自检。

## 约定
- 坐标：x 横向、y 纵向（玩家在 y<0，电脑在 y>0，网在 y=0）、z 向上；人物本地朝 +Y，右手在 +X。
- Panda HPR：P>0 让下垂肢体向前摆、让直立躯干后仰；H>0 左转。
- 模拟时间 = 实际时间 × `TIME_SCALE`(0.8)；羽毛球固定步长 1/120 s，与求解器一致，所以预测完全确定。
- 不复刻任何真实品牌的产品外观或商标（球拍、球鞋、广告牌都是原创）。
- 界面文字为简体中文。

## 工作流
- 每完成一项改动：跑 `--selftest` 确认无报错 → `git add -A` → `git commit`（中文说明改了什么）→ `git push` 到**自己的分支**，不要直接推 main（见下方「多 Agent 协作」）。
- 无头测试（Linux 容器）：`loadPrcFileData('', 'load-display p3headlessgl\nwindow-type offscreen')` 可离屏渲染截图；`Game()` 可直接实例化，`app.start_match()` 后用 `app.taskMgr.step()` 逐帧推进。

## 多 Agent 协作（Claude + Gemini 同时开发）
本项目由 Claude 和 Gemini 并行开发。开工前先读完本节；本节与上文冲突时以本节为准。

### 模块归属（只改自己负责的文件）
| 负责方 | 文件 | 范围 |
|---|---|---|
| Claude | `app.py`、`config.py`、`controls.py`、`sim/`、`actors/`、`ai/`、`view/camera.py`、`view/first_person.py`、`view/hud_feed.py`、`tests/`、`tools/` | 玩法逻辑：击球、规则、起跳、镜头、飞行、电脑球员 |
| Gemini | `ui/`、`arena/`、`view/effects.py`、`audio/` | 表现层：界面、场馆、特效、音效 |
| 同一时间只能一方改（由用户指定） | `anim/`、`models/` | 动作、步法、人物建模、球拍和球的模型 |
| 只有用户点名才能改 | `main.py`、`view/shaders.py`、`build_exe.bat`、`*.spec`、`AGENTS.md` | 入口、着色器、打包、本说明 |

需要改别人负责的文件时：不要自己改，在 PR 描述里写清楚「需要对方配合：要改哪个函数、为什么」，由用户转给对方。

### 模块之间的接口（改动前必须保持兼容）
- → `ui/`：`show_menu / hide_menu / sync_setting / show_hud / hide_hud / set_team_names / set_score / set_stamina / flash_stamina / shot_tag / banner / set_rally / set_prompt / set_shot_hint / toggle_controls / set_controls_visible / set_minimap / set_step_guide / show_pause / hide_pause / show_end / hide_end / update`。内部实现和外观随意改，函数名和已有参数不能改；要加参数只能加带默认值的。
- → `ai/`：`AIController(difficulty, me)`、`reset()`、`on_point(ai_score, player_score, ai_won)`、`update(dt, w)`、`choose_target(shot, contact, w)`；`TeamBrain.update / target_pos / responsible`。
- → `anim/character.py`：`play / release / skip_to / reach_for / set_readiness / set_prep / split_step / set_crouch / set_air / look_target / update`、`measure_contact_offsets()`。改关键帧会改变拍面接触点，PR 里必须写明。
- → `arena/`、`view/effects.py`：`Arena.net_hit / net_flash / set_dim / update / crowd_bounce`，`Effects` 与 `Ribbon` 的现有公开方法保持不变。
- 改了任何接口，在同一个 PR 里更新本节。

### 分支与提交
- 分支名：`claude/<功能>`、`gemini/<功能>`，例如 `claude/ai-tuning`、`gemini/menu-polish`。每个分支只做一件事。
- 提交说明用中文，开头标注来源：`[Claude] 调整杀球判定窗口`、`[Gemini] 计分板加入局分动画`。
- 不直接推 main。做完推到自己的分支，在 GitHub 上开 Pull Request，由用户合并。
- 开 PR 前：先把最新的 main 合并进自己的分支，解决冲突，再跑一次 `--selftest`，确认 `SELFTEST OK`。
- 审查：Claude 的 PR 请 Gemini 审，Gemini 的 PR 请 Claude 审。审查方只提意见，不在对方的分支上提交。

### 临时接手（一方额度用完时）
用户说「按接手规则继续」时，按以下规则做，本节临时放宽上面的「模块归属」：
- 直接在对方的文件夹和**对方的分支**上继续（例如 Gemini 打开 `羽毛球-claude`，留在 `claude/<功能>` 分支上），不新建分支，不切到自己的分支。
- 开工前先了解现状：`git status`、`git diff`（对方没提交的改动）、`git log --oneline -15`，以及根目录的 `HANDOFF.md`（如果有）。不要丢弃、回滚或重写对方没提交的改动，除非用户同意。
- 只做用户交代的那个任务，范围限于对方负责的文件；不顺手改别的模块。
- 提交说明开头写 `[Gemini 接手]` 或 `[Claude 接手]`。每完成一小步就 commit + push，方便随时交还。
- 停下前（做完或自己也要停时）更新根目录的 `HANDOFF.md`：做到哪了、还剩什么、已知问题、`--selftest` 是否通过。提交并推送。
- 原负责方回来后：先读 `HANDOFF.md` 和 `git log` 里标着「接手」的提交，再继续；确认无误后可以清空 `HANDOFF.md`。

平时也要为交接做准备：一个任务拆成能单独完成的小步，每步做完就 commit + push；任务没做完就要停时（包括额度快用完），先把进度写进 `HANDOFF.md`。

### 代码风格（两边保持一致）
- 沿用现有写法：4 空格缩进，私有函数加下划线前缀，模块内常量全大写；注释可以中英混写，界面文字只用简体中文。
- 不引入新的第三方依赖（目前只有 panda3d、pyinstaller）。确实需要时先在 PR 里说明，由用户决定。
- 不新增外部素材文件，模型、贴图继续用代码生成。音效也优先用代码生成；确实需要真实录音时先问用户，只用 CC0（公有领域）授权的，注明来源，并像 `audio/samples.py` 那样写进 Python 文件，不放单独的音频文件。
