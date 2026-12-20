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
- 每完成一项改动：跑 `--selftest` 确认无报错 → `git add -A` → `git commit`（中文说明改了什么）→ 有远程仓库时 `git push`。
- 无头测试（Linux 容器）：`loadPrcFileData('', 'load-display p3headlessgl\nwindow-type offscreen')` 可离屏渲染截图；`Game()` 可直接实例化，`app.start_match()` 后用 `app.taskMgr.step()` 逐帧推进。
