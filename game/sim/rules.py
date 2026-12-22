"""Badminton scoring, service order and line calls.  Pure logic: no rendering, no input."""
from . import physics as PH

OTHER = {"P": "A", "A": "P"}
SIDE = {"P": -1, "A": 1}            # half of the court: P plays at y<0


class Match:
    """Rally-point scoring for singles and doubles.

    Teams are "P" (player) and "A" (opponents); doubles members are P,T and A,B."""

    def __init__(self, doubles=False, target=21, games_needed=1):
        self.doubles = doubles
        self.target = target
        self.games_needed = games_needed
        self.score = {"P": 0, "A": 0}
        self.games = {"P": 0, "A": 0}
        self.history = []            # finished games: (P points, A points)
        self.game_no = 1
        self.server = "P"            # serving team
        self.court = {}
        self._reset_courts()

    def _reset_courts(self):
        """Doubles: which service court ('R'/'L') each player currently stands in."""
        self.court = {"P": "R", "T": "L", "A": "R", "B": "L"} if self.doubles else {}

    @property
    def serve_right(self):
        """Serves go from the right court on an even score of the serving side."""
        return self.score[self.server] % 2 == 0

    def serving_pair(self):
        """(server key, receiver key)."""
        rec = OTHER[self.server]
        if not self.doubles:
            return self.server, rec
        want = "R" if self.serve_right else "L"
        members = {"P": ("P", "T"), "A": ("A", "B")}
        srv = next(k for k in members[self.server] if self.court[k] == want)
        rcv = next(k for k in members[rec] if self.court[k] == want)
        return srv, rcv

    @staticmethod
    def court_x_sign(side, court):
        """World x sign of the right / left service court for a player on `side`."""
        return (1 if side < 0 else -1) * (1 if court == "R" else -1)

    # ---------------------------------------------------------------- line calls
    def serve_in(self, x, y, receiving_side):
        box = PH.in_service_box_doubles if self.doubles else PH.in_service_box
        return box(x, y, receiving_side, self.serve_right)

    def rally_in(self, x, y, receiving_side):
        return (PH.in_doubles if self.doubles else PH.in_singles)(x, y, receiving_side)

    def judge(self, x, y, hitter, serve, touched_net):
        """The shuttle landed at (x, y) after team `hitter` played it: (winning team, reason)."""
        side = SIDE[hitter]
        if y * side > 0:
            ok, reason = False, "下网" if touched_net or abs(y) < 2.5 else "未过网"
        elif serve:
            ok = self.serve_in(x, y, -side)
            reason = "发球得分" if ok else "发球失误"
        else:
            ok = self.rally_in(x, y, -side)
            reason = "界内" if ok else "出界"
        return (hitter if ok else OTHER[hitter]), reason, ok

    # ---------------------------------------------------------------- scoring
    def point(self, team):
        self.score[team] += 1
        if self.doubles and team == self.server:
            # the serving side won: the server changes court with the partner and serves again;
            # when the receiving side wins nobody moves, the new server follows from the score
            a, b = ("P", "T") if team == "P" else ("A", "B")
            self.court[a], self.court[b] = self.court[b], self.court[a]
        self.server = team

    def game_won(self):
        w = self.server              # whoever won the last rally
        s_w, s_l = self.score[w], self.score[OTHER[w]]
        cap = 30 if self.target == 21 else 15
        return (s_w >= self.target and s_w - s_l >= 2) or s_w >= cap

    def close_game(self):
        """Book the finished game; returns True when it also decides the match."""
        w = self.server
        self.games[w] += 1
        self.history.append((self.score["P"], self.score["A"]))
        return self.games[w] >= self.games_needed

    def next_game(self):
        self.game_no += 1
        self.score = {"P": 0, "A": 0}
        self._reset_courts()
