# AGENTS.md — 给接手开发的 AI Agent / 开发者

极速羽球 3D（Smash Court）：Python 3.12 + Panda3D 1.10 的单机 3D 羽毛球游戏，所有模型、贴图、音效都由代码程序化生成，没有外部素材文件。

## 运行与打包（Windows）
- 环境：`.venv`（`py -3.12 -m venv .venv`，`pip install panda3d pyinstaller`）
- 运行：`.venv\Scripts\python.exe main.py`（或双击 `run_game.bat`）
- 打包：`build_exe.bat` → `dist\极速羽球3D\极速羽球3D.exe`
- 自检：`python main.py --selftest <输出目录>`：自动开局、截 3 张图（菜单 / 发球 / 发球后）并退出，控制台打印 `SELFTEST OK fps=...`。每次改动后至少跑一次。

## 代码结构（game/）
| 文件 | 内容 |
|---|---|
| `game.py` | 主循环与状态机（menu/serve/rally/point/end）、输入、击球判定（`_hittable` 以动作的真实拍面接触点为准）、规则与计分、蓄力杀球、鱼跃救球、镜头 |
| `ai.py` | 电脑对手：轨迹预测 → 拦截点规划 → 选球路；压力失误模型；自适应难度 |
| `physics.py` | 羽毛球飞行（重力 + 二次空气阻力，终端速度 7 m/s）、各球路求解器（`solve_shot`，杀球用 `solve_smash`：给定球速取不下网的最陡角度）、场地尺寸与界内判定 |
| `character.py` | 人物：节点骨架 + 双骨 IK（手臂/腿），关键帧动作 `CLIPS`（clear/smash/jump_smash/drop/bh_high/lift/net/bh_lift/drive/bh_drive/serve_high/serve_short/cheer/sad/dive…），`measure_contact_offsets()` 给出每个动作拍面接触点 |
| `meshes.py` | 程序化网格工具（loft/ellipsoid/capsule/tube…）、原创藏青金球拍 `make_racket`、羽毛球 `make_shuttle` |
| `arena.py` | 球场贴图、可波动的球网、广告牌、看台观众、裁判椅 |
| `effects.py` | 拖尾、击球光环、落点圈、蓄力环、落点准星 |
| `ui.py` | 亮色运动海报风 UI：菜单、计分板、耐力条、人物旁标签、横幅、暂停、结算 |
| `sound.py` | 标准库程序化生成音效，缓存到 `%APPDATA%\SmashCourt3D\sounds` |
| `shaders.py` | 自写 GLSL：太阳光 + PCF 阴影 + 半球环境光 + 高光（不要用 setShaderAuto/Cg） |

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
| Claude | `game.py`、`physics.py`、`ai.py` | 玩法逻辑：击球判定、规则计分、鱼跃、镜头、球的飞行、电脑对手 |
| Gemini | `ui.py`、`arena.py`、`effects.py`、`sound.py` | 表现层：界面、场馆、特效、音效 |
| 同一时间只能一方改（由用户指定） | `character.py`、`meshes.py` | 人物建模、动作 `CLIPS`、球拍和球的模型 |
| 只有用户点名才能改 | `main.py`、`shaders.py`、`build_exe.bat`、`*.spec`、`AGENTS.md` | 入口、着色器、打包、本说明 |

需要改别人负责的文件时：不要自己改，在 PR 描述里写清楚「需要对方配合：要改哪个函数、为什么」，由用户转给对方。

### 模块之间的接口（改动前必须保持兼容）
- `game.py` → `ui.py`：`show_menu / hide_menu / show_hud / hide_hud / set_score / set_stamina / flash_stamina / shot_tag / banner / set_rally / set_prompt / set_shot_hint / toggle_controls / show_pause / hide_pause / show_end / hide_end / update`。Gemini 可以随意改它们的内部实现和外观，但不能改函数名和已有参数；要加参数只能加带默认值的。
- `game.py` → `ai.py`：`AIController(difficulty)`、`reset()`、`on_point(ai_score, player_score, ai_won)`、`update(dt, w)`、`choose_target(shot, contact, w)`、`stamina`。
- `game.py` → `character.py`：`Character`、`CLIPS`、`measure_contact_offsets()`。改动作关键帧会改变拍面接触点和击球时机，PR 里必须写明改了哪些动作。
- `game.py` → `arena.py` / `effects.py`：`Arena`、`Effects`、`Ribbon` 的现有构造参数和公开方法保持不变。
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
- 不新增外部素材文件，模型、贴图、音效继续用代码生成。
