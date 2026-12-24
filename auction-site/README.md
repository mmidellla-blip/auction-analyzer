# 1인 회사 투자 판단 사이트

법원경매 다음 기일 후보를 등급별로 보여 주는 정적 사이트입니다. 빌드 과정이 없고, 파일 3개와 사진 폴더만 있으면 됩니다.

| 파일 | 내용 |
|---|---|
| `index.html` | 화면 + 대출·세금 계산 엔진 (분석기의 `invest_template.html` + `invest_engine.js`) |
| `rows.json` | 후보 물건 데이터. 분석기의 `invest.py`가 만듭니다 |
| `photos/` | 물건 사진(사건마다 한 장). 분석기의 `photos.py`가 법원경매정보에서 받아 줄여 넣습니다 |
| `vercel.json` | 검색엔진 노출 막기(noindex), `rows.json` 캐시 끄기 |

이 폴더의 파일은 직접 고치지 마세요. `invest.py`를 돌릴 때마다 `index.html`과 `rows.json`을 새로 씁니다.
화면이나 규칙을 바꾸려면 분석기 폴더의 `invest_template.html`, `invest_engine.js`를 고치세요.

## 로컬에서 확인하기

`start.bat`을 더블클릭하면 서버가 뜨고 브라우저에서 http://localhost:3000 이 열립니다. 터미널에서 띄우려면 아래 둘 중 하나를 실행하세요.

```
npm start
node server.js
```

설치할 패키지는 없고 Node.js만 있으면 됩니다. 끄려면 창에서 Ctrl+C를 누르세요.
포트를 바꾸려면 `set PORT=4000 && node server.js`를 실행하세요.
`server.js`, `package.json`, `start.bat`은 확인용이라 `.vercelignore`로 배포에서 빠집니다.

## 데이터 갱신 (매주)

1. 분석기 폴더에서 `3_collect.bat`을 실행합니다. 매각결과를 수집하고, 대시보드와 이 폴더를 함께 갱신합니다.
2. 아래 방법 중 하나로 다시 배포합니다.

## Vercel 배포

### 방법 A: CLI (가장 간단)

Node.js가 설치되어 있어야 합니다. 이 폴더에서 실행하세요.

```
npx vercel login        # 처음 한 번
npx vercel --prod       # 처음엔 프로젝트 이름 등을 물어봅니다. Framework 는 "Other", 빌드 설정은 모두 비워 두세요
```

다음부터는 `npx vercel --prod`만 실행하면 됩니다.

### 방법 B: GitHub 연동

1. 이 폴더를 GitHub 저장소로 올립니다.
2. Vercel 대시보드 → Add New → Project → 저장소 선택
3. Framework Preset: **Other**, Build Command·Output Directory는 **비워 두기**
4. 이후 `rows.json`을 커밋해 푸시할 때마다 자동으로 배포됩니다.

## 공개 범위 주의

Vercel 배포 주소는 기본적으로 **누구나 열 수 있습니다**. 검색엔진 노출은 `noindex`로 막아 두었지만, 주소를 아는 사람은 볼 수 있습니다.
혼자 보려면 Vercel 프로젝트 → Settings → Deployment Protection에서 보호를 켜세요(Vercel Authentication은 Hobby 요금제에서도 됩니다).

데이터는 법원경매정보에 공개된 매각결과입니다. 비고란의 임차인·소유자 이름은 `invest.py`가 ○○○로 가립니다.
