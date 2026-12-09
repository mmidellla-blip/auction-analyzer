# auction-analyzer

법원경매 매각결과를 모아 다음 기일 후보를 고르고, 대출·세금·수익화 전략(단기 매도 / 월세 / 전세 / 삼삼엠투)을 계산해 정적 사이트로 보여 줍니다.

- `auction-analyzer/` : 수집·분석 스크립트 (사용법은 `auction-analyzer/README.txt`)
- `auction-site/` : Vercel 에 올리는 정적 사이트 (사용법은 `auction-site/README.md`)

처음 받으면 `auction-analyzer/config.example.txt` 를 `config.txt` 로 복사하고 API 키를 넣으세요.
수집 데이터(`results/`, `cases/`)는 저장소에 넣지 않습니다. 사이트 데이터(`auction-site/index.html`, `rows.json`)는 `auto_update.bat` 이 매일 0시에 새로 만들어 이 저장소에 올리고, Vercel 이 그걸 받아 자동 배포합니다(루트 `vercel.json` 이 `auction-site` 폴더를 사이트로 씁니다).
