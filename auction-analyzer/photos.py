# -*- coding: utf-8 -*-
"""
물건 사진: 다음 기일 후보 중 사이트 위쪽에 보이는 물건부터 법원경매정보의 사진 한 장(전경)을 받아
작게 줄여서 ../auction-site/photos/ 에 넣습니다. 한 번 받은 사건은 다시 받지 않습니다.

    python photos.py          # 새로 400건까지
    python photos.py 1000     # 새로 1000건까지 (1건에 1~3초)

- 사진은 사건 단위입니다. 같은 사건의 물건 1, 2, 3 은 같은 사진을 씁니다.
- 법원 사이트에 사진이 아직 없는 사건은 results/사진정보.json 에 적어 두고 며칠 뒤에 다시 봅니다.
- 후보에서 빠진 사건의 사진은 지웁니다. 전체 장수는 KEEP 을 넘지 않습니다(저장소가 커지지 않게).
"""
import base64
import io
import json
import re
import subprocess
import sys
import time
from datetime import date, timedelta
from pathlib import Path

from PIL import Image, ImageOps

import auction
import comps
import invest

HERE = Path(__file__).resolve().parent
DIR = invest.SITE / "photos"
MISS = HERE / "results" / "사진정보.json"     # {사진 id: 사진이 없던 날짜}
LIMIT = 400          # 한 번 실행에 새로 받는 건수
KEEP = 2000          # 사이트에 두는 최대 장수 (1장 30KB 안팎 → 60MB 안쪽)
WIDTH, HEIGHT, QUALITY = 480, 400, 64
RETRY_DAYS = 3       # 사진이 없던 사건을 다시 보는 간격
MAX_BYTES = 12_000_000   # 사진이 수십 장인 사건은 앞부분만 받고 끊음
PIC = re.compile(rb'\{[^{}]*"picFile"[^{}]*\}')
FRONT, RELATED = "000241", "000245"     # 사진 구분 코드: 전경, 관련 사진


def rank(cand):
    """먼저 받을 순서대로 행 번호. node 가 있으면 화면과 같은 등급 계산을 쓰고, 없으면 싸게 나온 순."""
    tmp = HERE / "results" / "_rank_rows.json"
    try:
        tmp.write_text(json.dumps(cand, ensure_ascii=False), encoding="utf-8")
        out = subprocess.run(["node", str(HERE / "photo_rank.js"), str(tmp)], capture_output=True, timeout=300, cwd=HERE)
        if out.returncode == 0:
            return json.loads(out.stdout.decode("utf-8"))
        print("  등급 계산(node)이 실패해서 싸게 나온 순으로 고릅니다:", out.stderr.decode("utf-8", "replace")[:200])
    except (OSError, ValueError, subprocess.SubprocessError) as e:
        print("  node 를 쓸 수 없어 싸게 나온 순으로 고릅니다:", e)
    finally:
        tmp.unlink(missing_ok=True)
    ok = [i for i, r in enumerate(cand) if not r[20] and not r[23] and not r[19] and r[11] and r[12] / r[11] >= .25]
    return sorted(ok, key=lambda i: cand[i][13] / cand[i][11])


def fetch_cover(pid, seq):
    """법원 물건 상세에서 사진 목록을 앞에서부터 읽다가 쓸 만한 전경 사진이 나오면 끊습니다. → JPEG 바이트 또는 None"""
    code, csno = pid.split("_")
    body = {"dma_srchGdsDtlSrch": {"csNo": csno, "cortOfcCd": code, "dspslGdsSeq": int(seq), "pgmId": "PGJ15AF01",
                                   "srchInfo": {"menuNm": "경매사건검색", "sideDvsCd": "2"}}}
    buf, pos, pics = bytearray(), 0, []
    size = lambda p: len(p.get("picFile") or "")
    # 감정평가서(/kp/)의 첫 사진이 건물 겉모습입니다. 현황조사(/kj/) 사진은 현관문·우편함이 많아 뒤로 미룹니다.
    good = lambda p: p.get("cortAuctnPicDvsCd") in (FRONT, RELATED) and "/kp/" in (p.get("picFileUrl") or "") and size(p) >= 40_000
    with auction._court.post(f"{auction.COURT_URL}/pgj/pgj15B/selectAuctnCsSrchRslt.on", json=body, timeout=60, stream=True) as resp:
        for chunk in resp.iter_content(1 << 16):
            buf += chunk
            for m in PIC.finditer(buf, pos):
                pos = m.end()
                try:
                    pics.append(json.loads(m.group(0)))
                except ValueError:
                    pass
            if (pics and good(pics[-1])) or len(pics) >= 30 or len(buf) > MAX_BYTES:
                break
    front = [p for p in pics if p.get("cortAuctnPicDvsCd") == FRONT]
    best = next((p for p in pics if good(p)), None) or next(iter(front or pics), None)
    if not best or size(best) < 15_000:
        return None
    return base64.b64decode(best["picFile"])


def shrink(raw):
    im = ImageOps.exif_transpose(Image.open(io.BytesIO(raw))).convert("RGB")
    if im.width > WIDTH:
        im = im.resize((WIDTH, round(im.height * WIDTH / im.width)), Image.LANCZOS)
    if im.height > HEIGHT:                       # 세로로 긴 사진은 가운데만
        top = (im.height - HEIGHT) // 2
        im = im.crop((0, top, im.width, top + HEIGHT))
    out = io.BytesIO()
    im.save(out, "JPEG", quality=QUALITY, optimize=True, progressive=True)
    return out.getvalue()


def main():
    limit = int(sys.argv[1]) if len(sys.argv) > 1 and sys.argv[1].isdigit() else LIMIT
    cand = invest.candidates(comps.load())
    DIR.mkdir(parents=True, exist_ok=True)
    alive = {r[31] for r in cand}
    removed = 0
    for f in DIR.glob("*.jpg"):                  # 후보에서 빠진 사건의 사진은 지움
        if f.stem not in alive:
            f.unlink()
            removed += 1
    have = {f.stem for f in DIR.glob("*.jpg")}
    try:
        miss = {k: v for k, v in json.loads(MISS.read_text(encoding="utf-8")).items() if k in alive}
    except (OSError, ValueError):
        miss = {}
    again = (date.today() - timedelta(days=RETRY_DAYS)).strftime("%Y%m%d")
    todo, seen = [], set()
    for i in rank(cand):
        pid = cand[i][31]
        if pid in seen:
            continue
        seen.add(pid)
        if len(seen) > KEEP:                     # 순위가 KEEP 밖인 사건은 받지 않음
            break
        if pid not in have and miss.get(pid, "") <= again:
            todo.append((pid, cand[i][4]))
    todo = todo[:max(0, min(limit, KEEP - len(have)))]
    print(f"사진: 있는 것 {len(have)}장(지움 {removed}), 새로 받을 것 {len(todo)}건")
    today, got = date.today().strftime("%Y%m%d"), 0
    for n, (pid, seq) in enumerate(todo, 1):
        try:
            raw = fetch_cover(pid, seq)
            if raw:
                (DIR / f"{pid}.jpg").write_bytes(shrink(raw))
                miss.pop(pid, None)
                got += 1
            else:
                miss[pid] = today
        except Exception:
            pass                                 # 이번엔 건너뛰고 다음 실행 때 다시
        if n % 25 == 0:
            MISS.write_text(json.dumps(miss, ensure_ascii=False), encoding="utf-8")
            print(f"  {n}/{len(todo)} (받음 {got})", flush=True)
        time.sleep(1.0)                          # 법원 사이트에 부담 주지 않게
    MISS.write_text(json.dumps(miss, ensure_ascii=False), encoding="utf-8")
    total = sum(f.stat().st_size for f in DIR.glob("*.jpg"))
    print(f"저장: {DIR} ({len(have) + got}장, {total / 1e6:.0f}MB)")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
    except Exception as e:
        print(f"\n오류: {e}")
        sys.exit(1)
