"""
카카오 토큰 상태 암호화 보관 (공개 저장소용).

문제: GitHub Actions 는 매 실행마다 깨끗한 환경이라, 카카오가 refresh token 을 회전(만료 1개월 전)해도
새 토큰이 저장되지 않는다 → 정적 Secret(KAKAO_REFRESH_TOKEN)이 무효화되며 발송이 영구 실패(KOE322).

해결: 실행 끝에 state/kakao_token.json 을 KAKAO_STATE_KEY(Fernet)로 암호화해 `kakao-state` 브랜치에 보관,
다음 실행 시작 때 복호화해 이어 쓴다. 평문 토큰은 저장소·캐시·아티팩트 어디에도 남지 않는다.

Secret 을 수동으로 재발급하면(지문 불일치) 보관본을 버리고 새 Secret 으로 시작한다.

사용:
  python scripts/token_vault.py decrypt   # state/kakao_token.enc → state/kakao_token.json
  python scripts/token_vault.py encrypt   # state/kakao_token.json → state/kakao_token.enc
  python scripts/token_vault.py genkey    # 새 KAKAO_STATE_KEY 생성(최초 1회)
"""
from __future__ import annotations

import hashlib
import json
import os
import sys
from pathlib import Path

STATE = Path(__file__).resolve().parent.parent / "state"
PLAIN = STATE / "kakao_token.json"
ENC = STATE / "kakao_token.enc"


def _seed_fp() -> str:
    """현재 Secret(KAKAO_REFRESH_TOKEN)의 지문 — 수동 재발급 감지용(토큰 자체는 저장 안 함)."""
    seed = os.environ.get("KAKAO_REFRESH_TOKEN", "").strip()
    return hashlib.sha256(seed.encode()).hexdigest()[:16] if seed else ""


def _fernet():
    from cryptography.fernet import Fernet

    key = os.environ.get("KAKAO_STATE_KEY", "").strip()
    if not key:
        print("[vault] KAKAO_STATE_KEY 없음 — 토큰 보관을 건너뜁니다(정적 Secret 만 사용).")
        sys.exit(0)
    return Fernet(key.encode())


def decrypt() -> int:
    if not ENC.exists():
        print("[vault] 보관된 토큰 없음 — Secret 으로 시작합니다.")
        return 0
    from cryptography.fernet import InvalidToken

    try:
        data = json.loads(_fernet().decrypt(ENC.read_bytes()))
    except (InvalidToken, ValueError):
        print("[vault] 복호화 실패(키 변경?) — Secret 으로 폴백합니다.")
        return 0
    if data.get("seed_fp") and data["seed_fp"] != _seed_fp():
        print("[vault] Secret 이 새로 발급됨 — 보관본을 버리고 새 Secret 으로 시작합니다.")
        return 0
    data.pop("seed_fp", None)
    STATE.mkdir(parents=True, exist_ok=True)
    PLAIN.write_text(json.dumps(data), encoding="utf-8")
    print("[vault] 토큰 복원 완료.")
    return 0


def encrypt() -> int:
    if not PLAIN.exists():
        print("[vault] 저장할 토큰 없음.")
        return 0
    data = json.loads(PLAIN.read_text(encoding="utf-8"))
    data["seed_fp"] = _seed_fp()
    ENC.write_bytes(_fernet().encrypt(json.dumps(data).encode()))
    print("[vault] 토큰 암호화 완료.")
    return 0


def genkey() -> int:
    from cryptography.fernet import Fernet

    print(Fernet.generate_key().decode())
    return 0


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    fn = {"decrypt": decrypt, "encrypt": encrypt, "genkey": genkey}.get(cmd)
    if not fn:
        print(__doc__)
        sys.exit(2)
    sys.exit(fn())