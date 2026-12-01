"""대기 화면: 롤 클라이언트를 찾는 중이거나, 찾았지만 아직 방에 안 들어간 상태."""
from __future__ import annotations

from PyQt5.QtCore import Qt

from .common import COLORS, Led, Panel, hbox, label, vbox

PHASE_KO = {
    "None": "클라이언트 연결됨",
    "Lobby": "로비에 있음",
    "Matchmaking": "매칭 찾는 중",
    "ReadyCheck": "수락 기다리는 중",
    "GameStart": "게임 시작하는 중",
    "InProgress": "게임 불러오는 중",
    "Reconnect": "다시 접속 기다리는 중",
    "WaitingForStats": "게임 끝남",
    "PreEndOfGame": "게임 끝남",
    "EndOfGame": "게임 끝남",
}


class OfflinePanel(Panel):
    def __init__(self):
        super().__init__()
        self.headline = label("", "h2", align=Qt.AlignCenter)
        self.detail = label("", "muted", wrap=True, align=Qt.AlignCenter)

        self.led = Led(10)
        self.state = label("", "strong")
        status = hbox(6)
        status.addStretch(1)
        status.addWidget(self.led)
        status.addWidget(self.state)
        status.addStretch(1)

        self.note = label("", "faint", align=Qt.AlignCenter)
        self.note.hide()

        box = vbox(6, (24, 26, 24, 18))
        box.addWidget(self.headline)
        box.addWidget(self.detail)
        box.addSpacing(14)
        box.addLayout(status)
        box.addStretch(1)
        box.addWidget(self.note)
        self.setLayout(box)
        self.setMinimumHeight(158)   # 타이틀바까지 합쳐 360×200

    def populate(self, data):
        error = data.get("error")
        if error:
            self.headline.setText("자료를 읽다가 문제가 생김")
            self.detail.setText("잠시 뒤 자동으로 다시 시도함\n%s" % error)
            self.led.set_state(COLORS["yellow"])
            self.state.setText("다시 시도하는 중")
        elif data.get("client"):
            phase = data.get("phase")
            self.headline.setText("챔피언 선택을 기다리는 중")
            self.detail.setText("챔피언 선택에 들어가면 룬과 아이템 순서가 뜸")
            self.led.set_state(COLORS["green"])
            self.state.setText(PHASE_KO.get(phase, "클라이언트 연결됨"))
        else:
            self.headline.setText("롤 클라이언트를 찾는 중")
            self.detail.setText("롤을 켜면 자동으로 연결됨")
            self.led.set_state(COLORS["red"], pulse=True)
            self.state.setText("연결 대기")

    def set_note(self, text):
        """맨 아래 작은 안내(아이콘 받는 중 같은 것). 빈 글자면 숨긴다."""
        self.note.setText(text)
        self.note.setVisible(bool(text))
