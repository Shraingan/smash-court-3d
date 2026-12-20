# HANDOFF

## [Claude 接手] gemini/第一个任务 — 双打模式的界面部分（2026-12-21）
用户说 Gemini 这次没有干活，让 Claude 按「临时接手」规则完成 PR #1 里请 Gemini 配合的 ui.py 部分。

已完成：
- `ui.py`：菜单新增「模式」按钮（单打 / 双打，写入 `settings['mode']`），其余按钮顺次下移；副标题改为「单打 / 双打 · 与电脑一决高下」。
- `ui.py`：新接口 `set_team_names(p_name, p_tag, a_name, a_tag, event_sub)`，计分板显示「你 / 队友」对「电脑队」、赛事行显示「男子双打」。
- `ui.py`：新接口 `sync_setting(key, value)`，菜单外改的设置（M 键切模式、V 键切视角）同步到菜单按钮，避免再点其他菜单项时被改回去。
- `ui.py`：操作说明加入 M 键。
- `game.py`（Claude 负责）：M / V 键调用 `ui.sync_setting`（用 getattr 调用，旧 ui 也不报错）。
- `README.md`：加入双打说明。

测试：`--selftest` 通过；无头测试确认菜单切到双打、再改难度不会把模式改回单打，开局后计分板队名正确。

还剩：无。Gemini 回来后读完本文件即可清空。
