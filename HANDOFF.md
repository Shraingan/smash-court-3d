# HANDOFF

## [Claude] 击球修正（2026-12-26，分支 main-2ho8kc，已完成，未合并）
用户要求：「把击球修了」（球拍没碰到球就算打中）。本分支包含 `claude/手感建模计分板` 和 `claude/wip-contact` 的全部内容。

- **做法**：`hitting.py` 挥拍与球约定同一帧相遇（`_meeting`），手臂带拍转向来球（`anim/character.py` 的 `_meet`），拍头离球 `HIT_GAP` 以内才算击中，否则挥空；鱼跃同样。触网回弹的球不再追。
- **云端补的**：放弃够球时手臂一帧跳 0.7 米的问题；双打重杀加成只给对手，不给队友；队友对来不及挥拍的界内重杀会鱼跃去扑（`_no_time`）。
- **接口**：`reach_for(offset, eta=None)`、`skip_to(t, blend_in=0.05)` 多了带默认值的参数；关键帧没改，接触点不变。
- **触球距离**（拍头轨迹到球，单打 6 个种子、双打 14 个种子，普通 + 困难）：中位数约 0，每场 p90 ≤0.05 米，最大 0.24 米；改之前最大 2.5 米。
- **胜率**（脚本玩家方，改之前 → 现在）：单打普通 68% → 64%，单打困难 36% → 39%，双打普通 53% → 58%，双打困难 33% → 40%。每格只有 38–181 分，差距在随机波动内，但双打可能略微变简单。单打数据测于队友改动之前，那些改动只影响双打。
- **队友**（`tools/partner.py` 12 场）：没出手的丢分 3 次；两次是来不及的重杀，一次是玩家一直在追的吊球。
- **检查**：单元测试 32 项通过；云端离屏小窗口 `SELFTEST OK`，没有在 Windows 真实窗口测。
- **还剩**：由用户决定合并；Windows 的 exe 要在用户电脑上用 `build_exe.bat` 重新打包。

## [Claude] claude/手感建模计分板（2026-12-25）
用户要求：建模更精美、准备姿势像真运动员、按键跟手且能随时换动作、计分板做成国际大赛转播风、启动不黑屏并加开屏动画。Gemini 负责的部分也由 Claude 做（用户同意）。

- **按键**：`Athlete.intent` 保存还没开始挥的那一拍；`Hitting.action / step_input` 取代 `queued / step_queue`。参数在 `config.py`：`SWING_WINDOW`、`CHARGE_WINDOW`、`FOLLOW_CANCEL`、`RUN_CANCEL`。
- **姿势**：`set_readiness(r, receive=False)`，新增接发球站姿；击球点没有变。
- **人物**：软蒙皮，骨骼由 cull 回调每帧刷新一次；印花画在每人一张贴图上。
- **灯光**：主光用相机位 2，场馆和观众不参与投影（以前屋顶把整个球场遮住了）。
- **观众**：动作在着色器里逐人计算，不要对 `arena.hall` / `crowd_root` 做 flatten。
- **界面**：新文件 `ui/scorebug.py`、`ui/lower.py`、`ui/splash.py`；`ui._banner` 已去掉。
- **启动**：`game/boot.py` 是模型磁盘缓存。`models / arena / anim / sim / view` 里的代码一改就自动失效；新的耗时建模请包一层 `boot.cached(名字, 参数, 生成函数)`，自带着色器的节点要在取出后再设。只有 `Game(splash=True)` 用开屏和缓存，测试和工具用 `Game()`。

检查：单元测试 24 项通过，`SELFTEST OK`，单打 / 双打 / 第一人称模拟对局正常。

已知问题：
- `AGENTS.md` 还没更新（只有用户点名才能改）：缺上面这些新文件和接口，「挥拍先停在引拍姿势」一条已过时。
- `dist` 里的打包版是旧的，需要重新运行 `build_exe.bat`；打包版的缓存没有实测。

## [Claude] claude/架构重构（2026-12-22）
用户要求：把整个游戏的架构更新一遍，包括 Gemini 负责的部分；动作更自然；重做第一人称；起跳独立。

**Gemini 开工前请注意：文件位置变了**
- `ui.py` → `ui/`，`arena*.py` → `arena/`，`effects.py` → `view/effects.py`，`sound.py` → `audio/sound.py`。外观代码原样搬移，没有重画。
- 新的归属表和接口见 `AGENTS.md`。请从最新 main 开新分支，不要在旧分支上继续。
- 朝向镜头的面片必须用 `primitives.sprite`；以前用 `quad`，击球光环和球的光晕一直侧对镜头，没显示出来。现在能看到了，亮度觉得不合适可以调。

还剩：无。
