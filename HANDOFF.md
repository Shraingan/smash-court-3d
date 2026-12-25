# HANDOFF

## [Claude] 转到云端继续：击球修正（2026-12-25，分支 claude/wip-contact，未完成）
用户要求：「把击球修了」（球拍没碰到球就算打中）。脸和双打队友已经做完，在 `claude/手感建模计分板`，本分支已并入。

- **已写好**：`hitting.py` 挥拍与球约定同一帧相遇（`_meeting`），手臂带拍转向来球（`anim/character.py`），拍头离球 `HIT_GAP` 以内才算击中；鱼跃同样；`flight.py` 触网回弹的球不再追。
- **最后一笔提交是调到一半的**：`FULL_STRETCH`、统一 `MIN_SWING=0.085`、够不着就挥空。单元测试通过，平衡和触球距离还没有重新测。
- **目标**：拍头轨迹到球的距离 中位数 ≤0.12 m、p90 ≤0.25 m，除鱼跃外没有 >0.45 m；至少 6 个种子，单打 / 双打、普通 / 困难都要测；手臂和球拍不能闪跳；玩家与电脑的胜率不能比改之前明显变化。
- **改之前的数据**（中位数 / p90 / 最大，米）：种子 11 单 0.13/0.42/2.06；12 双 0.23/1.22/1.77；13 单 0.16/0.80/1.68；14 双 0.27/0.83/1.05。
- **工具**：`tools/contact.py`（每次挥拍的结果、拍头和手腕每帧移动量）、`tools/partner.py`（队友）、`tools/simulate.py`。
- **还剩**：重新测平衡与触球距离 → 给 `simulate.py` 加轨迹距离统计、给触球加单元测试 → 队友测试确认「LOST, PARTNER ONLY WATCHED」仍接近 0（合并前 12 场为 0）→ 更新 README 和本文件 → 合回 `claude/手感建模计分板`。
- Windows 的 exe 要在用户电脑上用 `build_exe.bat` 重新打包，云端做不了。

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
- 少数击球（约一成）出球时拍头离球仍超过 0.4 米，多见于电脑够得很勉强的低球。
- `AGENTS.md` 还没更新（只有用户点名才能改）：缺上面这些新文件和接口，「挥拍先停在引拍姿势」一条已过时。
- `dist` 里的打包版是旧的，需要重新运行 `build_exe.bat`；打包版的缓存没有实测。

## [Claude] claude/架构重构（2026-12-22）
用户要求：把整个游戏的架构更新一遍，包括 Gemini 负责的部分；动作更自然；重做第一人称；起跳独立。

**Gemini 开工前请注意：文件位置变了**
- `ui.py` → `ui/`，`arena*.py` → `arena/`，`effects.py` → `view/effects.py`，`sound.py` → `audio/sound.py`。外观代码原样搬移，没有重画。
- 新的归属表和接口见 `AGENTS.md`。请从最新 main 开新分支，不要在旧分支上继续。
- 朝向镜头的面片必须用 `primitives.sprite`；以前用 `quad`，击球光环和球的光晕一直侧对镜头，没显示出来。现在能看到了，亮度觉得不合适可以调。

还剩：无。
