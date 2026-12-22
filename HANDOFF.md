# HANDOFF

## [Claude] claude/架构重构（2026-12-22）
用户要求：把整个游戏的架构更新一遍，包括 Gemini 负责的部分；动作更自然；重做第一人称；起跳独立。

**Gemini 开工前请注意：文件位置变了**
- `ui.py` → `ui/`，`arena*.py` → `arena/`，`effects.py` → `view/effects.py`，`sound.py` → `audio/sound.py`。外观代码原样搬移，没有重画。
- 新的归属表和接口见 `AGENTS.md`。请从最新 main 开新分支，不要在旧分支上继续。
- 朝向镜头的面片必须用 `primitives.sprite`；以前用 `quad`，击球光环和球的光晕一直侧对镜头，没显示出来。现在能看到了，亮度觉得不合适可以调。

还剩：无。
