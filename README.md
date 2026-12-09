# auction-analyzer

법원경매 매각결과를 모아 다음 기일 후보를 고르고, 대출·세금·수익화 전략(단기 매도 / 월세 / 전세 / 삼삼엠투)을 계산해 정적 사이트로 보여 줍니다.

- `auction-analyzer/` : 수집·분석 스크립트 (사용법은 `auction-analyzer/README.txt`)
- `auction-site/` : Vercel 에 올리는 정적 사이트 (사용법은 `auction-site/README.md`)

처음 받으면 `auction-analyzer/config.example.txt` 를 `config.txt` 로 복사하고 API 키를 넣으세요.
수집 데이터(`results/`, `cases/`)와 사이트 데이터(`rows.json`, `index.html`)는 저장소에 넣지 않고 `invest.py` 가 매번 새로 만듭니다.
