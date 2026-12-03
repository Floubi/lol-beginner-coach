# 롤 초보용 실시간 오버레이 v1

게임 중에 "지금 뭐 해야 하는지"를 화면 위에 띄워 줌. 끝난 다음 분석은 안 함.

- 챔피언 선택: 내가 고른 챔피언의 룬, 아이템 순서, 상대 픽마다 위험한 점 한 줄
- 게임 중: 다음에 살 아이템 + 지금 돈, 상대 챔피언 주의할 점, 드래곤·바론 나오는 시간

자료는 전부 라이엇 공식 로컬 API(Live Client Data API, LCU)랑 Data Dragon에서 가져옴. 외부 사이트 긁지 않음.

## 윈도우에서 설치

1. 파이썬 3.10 이상 설치 (python.org, 설치할 때 "Add to PATH" 체크)
2. 이 폴더를 윈도우로 복사
3. 폴더에서 명령 프롬프트 열고:

```
pip install -r requirements.txt
```

## 실행

```
python main.py
```

롤을 켜 두면 알아서 상태를 잡음. 롤이 안 켜져 있으면 "롤 클라이언트를 찾을 수 없음"만 뜸.

- 처음엔 클릭이 통과되게 떠 있음(게임 조작을 막지 않음)
- `F8`: 클릭 켜기/끄기. 켜면 창을 끌어서 옮길 수 있고, 위치는 `config.json`에 저장됨
- 1초에 한 번씩 갱신

롤 설치 위치가 기본 경로가 아니면 lockfile 경로를 환경 변수로 지정:

```
set LCU_LOCKFILE=D:\Riot Games\League of Legends\lockfile
python main.py
```

## 창 없이 글자만 보기

```
python main.py --mock --dump
```

`fixtures/`의 샘플 JSON으로 패널 세 가지(챔피언 선택 / 게임 중 / 클라이언트 없음)를 터미널에 찍음.
롤이 없는 컴퓨터에서도 돌아감. 실제 롤에 붙은 상태를 글자로만 보고 싶으면 `--dump`만 쓰면 됨.

## 챔피언 빌드 추가하는 법

`builds/` 안의 파일 하나를 복사해서 이름만 바꾸면 끝. 파일 이름은 Data Dragon 챔피언 ID.

- 가렌 → `Garen.json`, 마스터 이 → `MasterYi.json`, 리 신 → `LeeSin.json`
- ID는 `cache/champion-<버전>.json` 의 `data` 키 이름이랑 같음

```json
{
  "champion_id": "Garen",
  "champion_name": "가렌",
  "role": "탑",
  "runes": {
    "primary_tree": 8000,
    "keystone": 8010,
    "primary_picks": [9111, 9105, 8299],
    "secondary_tree": 8400,
    "secondary_picks": [8473, 8451],
    "shards": ["공격 속도", "적응형 능력치", "체력 성장"]
  },
  "items": [
    {"id": 1054, "note": "시작 아이템"}
  ],
  "enemy_tips": {
    "Darius": "이 매치업에서만 보여 줄 한 줄"
  }
}
```

- 룬 번호는 `cache/runesReforged-<버전>.json`, 아이템 번호는 `cache/item-<버전>.json`에서 찾으면 됨
- `items`는 살 순서대로. 이미 가진 아이템은 자동으로 넘어감
- 완성 아이템을 가지고 있으면 그 부품은 산 것으로 봄
- 소모품(물약, 와드)은 넣지 말 것. 쓰면 사라져서 계속 다시 뜸
- `items_by_position`(키: 탑·정글·미드·바텀(원딜)·서폿)이 있으면 배정된 자리 것을 먼저 씀. `skill_order_by_position`도 같음
- `skill_order`: `{"enough": true, "max": {"keys": ["Q","W","E"]}, "first3": {"keys": ["Q","E","W"]}}`. 게임 중 레벨이 올라 찍을 점수가 남으면 "레벨업: Q 찍기"를 띄움(R은 6·11·16레벨). 제이스·엘리스·니달리·카르마·우디르·아펠리오스는 안 띄움
- `builds/*.json` 아이템·스킬은 `~/lol-builds-20261128/merge_overlay.py`가 채움(룬·스펠은 안 건드림)
- `enemy_tips`에 적은 줄은 `champion_threats.json`의 기본 줄보다 먼저 쓰임
- 파일이 없는 챔피언은 `builds/_default.json`의 기본 조언이 뜸. 안 죽음

상대 챔피언 설명만 늘리려면 `champion_threats.json`에 한 줄 추가. 없는 챔피언은 `_default` 줄이 뜸.

## 오브젝트 시간 계산 방법

`events`의 `DragonKill` / `BaronKill` 마지막 시각 + 재생성 시간으로 계산함.

- 드래곤: 첫 등장 5:00, 죽은 뒤 5:00
- 바론: 첫 등장 20:00, 죽은 뒤 6:00
- 아직 안 죽었고 등장 시간이 지났으면 "지금 나와 있음"
- API가 `events`를 안 주면 숫자를 꾸미지 않고 "미확인"으로 표시

## 아직 안 된 것

- 리눅스·맥에서는 창이 안 뜸. `--mock --dump`만 됨 (PyQt5 설치 불가 환경에서 확인)
- `F8` 단축키는 윈도우 전용(GetAsyncKeyState 사용). 다른 OS에서는 단축키 없음
- 장로 드래곤, 전령, 아타칸, 식물 시간은 안 봄
- 아이템 순서는 173명 중 152명만 실제 경기 자료(패치 16.23 한국 에메랄드·다이아 솔로 랭크)로 채움. 나머지 21명은 표본이 적어 시작 아이템만(통계로 다듬은 6명은 원래 빌드)
- 상황에 따라 빌드를 바꿔 주지 않음. 파일에 적힌 순서 그대로 보여 줌
- 스킬 찍는 순서는 안 알려 줌
- 실제 롤에 붙여서 돌려 본 적 없음. 리눅스 서버에서 샘플 JSON으로만 확인함
