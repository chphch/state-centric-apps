# 이 실험이 읽는 입력

> 이 실험(`../README.md`)이 자기 출력 밖에서 읽는 것은 이 폴더와, 측정 릴리스를 더할 때 코드를 읽는 앱의 git 이력(`~/work/<앱>-history`, 없으면 `../scripts/code_ops.py` 가 받는다)이 전부다. 이 폴더의 파일은 모두 앞서 한 버전 비교 실험이 만든 것이거나, 그 실험의 코드로 만든 것(더한 측정 릴리스의 API 설명과 minimal library)을 복사해 왔고, 이 실험은 그 실험의 폴더를 읽지 않는다 (@user 2026-11-18). 파일마다 복사해 온 경로와 커밋은 `<앱>/origin.json`(앱 목록은 `origin.json`)에 있다. 출력 파일에 적히는 커밋(`api_support.json` 의 `releases[].commit`, `columns.json` 의 `commit`·`source`)은 이 기록에서 온다.

| 파일 | 담는 것 | 읽는 단계 |
|---|---|---|
| `apps.json` | 여덟 앱: 이름(`name`), 쓰임새(`about`), 범주, 저장소(`repo`), 릴리스로 셀 태그의 패턴(`tag_pattern`, `keep_pre`) | 모든 단계 |
| `<앱>/versions.json` | 측정 릴리스(`versions`: `tag`, `commit`, `date`), 오래된 것부터 | 기능 목록의 범위, 궤적, API 판정 |
| `<앱>/releases/<태그>/api/operations.jsonl`, `interfaces.json` | 그 릴리스의 API 설명: 바깥 프로그램에 연 interface 와, interface 의 동작마다 이름·인자·반환값·닿는 표와 column·접근하는 row 의 범위 | 처음 들어온 릴리스(`api_features.py`), API 판정(`api_support.py`) |
| `<앱>/releases/<태그>/exoapp/library/*.py` | 앱의 객체를 바깥 코드에 넘기는 interface 가 있는 릴리스의 minimal library | API 판정 |
| `<앱>/releases/<태그>/api/calls.jsonl` | 더한 측정 릴리스에만 있다: 그 릴리스의 API 설명과 minimal library 를 만든 호출. 세션마다 한 줄, 근거 판정은 호출마다 한 줄(`step`, `models`, `effort`, `usage`, `cost_usd`, `commit`, `claude_version`) | 어느 단계도 읽지 않는다 (`../results.md` 가 센다) |
| `<앱>/releases/<태그>/exoapp/state_schema/<태그>.md` | 첫 측정 릴리스와 마지막 측정 릴리스를 ExoApp 으로 옮긴 state schema | 열(`matrix.py columns`, 마지막), ExoApp 의 시작 state 판정(`api_support.py --way exoapp-first`, 첫) |

## 어떻게 만들어졌나

- **측정 릴리스**: 앱마다 `tag_pattern` 에 맞는 태그 가운데 첫 릴리스, 최신 릴리스, 그 사이를 같은 간격으로 나눈 날짜마다 가장 가까운 릴리스, 모두 다섯 개다 (Tasks.org 는 바깥에 연 interface 가 바뀐 릴리스를 더해 일곱 개). 미리보기 릴리스(alpha·beta·rc·pre·dev·nightly·snapshot·test)는 `keep_pre` 가 없으면 세지 않는다. 측정 릴리스에 더한 릴리스(`../apps/<앱>/api_set/added.json`, 고르는 법은 `../README.md` §지원되는 story 의 궤적 의 측정 릴리스 더하기)는 `versions.json` 에 넣지 않는다: 기능·story·표는 `versions.json` 의 측정 릴리스로 만들고, 더한 릴리스는 API 판정과 궤적만 읽는다.
- **API 설명**: 파일 도구만 쓰는 `claude -p` 세션(claude-opus-5-5, high)이 그 릴리스의 코드만 풀어 둔 폴더에서, 그 릴리스가 바깥 프로그램에 연 interface 와 그 동작을 코드가 실제로 하는 대로 적었다. 연 것은 다른 앱이나 바깥 코드가 얻을 수 있는 권한으로 앱의 화면을 거치지 않고 코드로 부를 수 있는 것이다: REST·GraphQL·RPC API, MCP 서버, AppFunctions, content provider, 다른 앱이 부르는 intent·자동화 플러그인, 스크립트·플러그인·명령줄 API, 로컬 HTTP API, 그리고 앱이 바깥 코드에 앱의 객체나 DB 를 넘기는 경로. 앱 자신의 화면, 앱이 바깥 서버와 하는 동기화, 사용자가 화면에서 마무리해야 하는 intent, 백업과 계정 전체 내보내기는 넣지 않았다. 저장소 문서가 있는지, 맞는지는 따지지 않았다. 적지 않은 별도 호출이 동작마다 정말 열려 있는지와 설명이 코드와 맞는지 대조해 고쳤고, 모든 릴리스를 읽은 뒤 다른 릴리스에서 찾은 interface 가 이 릴리스에도 열려 있는지 물어 더했다. 앱이 스스로 부르는 객체를 바깥 코드에 넘기는 interface(`interfaces.json` 의 `hands_app_objects`)가 있으면, 같은 릴리스의 minimal library 함수도 그 interface 로 부를 수 있는 도구로 센다. 더한 릴리스의 설명은 다른 릴리스의 설명을 복사해 온 커밋(149ba466)의 같은 코드를, 그 릴리스를 그 커밋의 측정 릴리스 목록에 더해 돌려 만들었다(2026-11-19). 교차 확인은 더한 릴리스에만 했다. 앱의 객체를 넘기는 interface 가 더한 릴리스에도 있으면(Grocy, wger, Joplin, Zotero) 같은 커밋의 `exoapp_port.py` 로 minimal library 도 만들었다(아래 state schema 와 같은 절차). 두 일의 호출 기록은 `<앱>/releases/<태그>/api/calls.jsonl` 에 있다.
- **state schema**: 같은 종류의 세션이 그 릴리스의 코드에서 state 를 두는 곳과 쓰기 경로의 목록을 만든 뒤, 작성 안내 문서(`../../shared/state_schema/README.md`)대로 state schema 와 minimal library 를 썼다. 쓰지 않은 근거 판정 호출이 문장마다 근거 코드와 대조했고, 틀린 문장은 코드에 맞게 고쳤다. 옮기는 절차는 git tag `exoapp-v1` 의 `experiments/conversion/README.md` §옮기기 절차 (how) 의 앞 세 단계다. 코드만으로 정해지지 않는 질문에는 아무도 답하지 않았다.
