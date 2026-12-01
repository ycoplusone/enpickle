from datetime import datetime

from sqlalchemy import text

from app import db

PHONE_STAT_FLAGS = ('pickle', 'endream')   # 구분 조건 (기본 pickle)


def normalize_period(value: str) -> str:
    """기간: 숫자만 남김 (YYYYMM / YYYYMMDD, 2026-11-23 → 20261123), 없으면 당년당월(YYYYMM)"""
    digits = ''.join(ch for ch in (value or '') if ch.isdigit())[:8]
    return digits or datetime.now().strftime('%Y%m')


def normalize_stat_flag(value: str) -> str:
    """구분: pickle / endream 만 허용, 그 외(없음 포함)는 pickle"""
    value = (value or '').strip().lower()
    return value if value in PHONE_STAT_FLAGS else 'pickle'


def get_phone_stats(period: str, flag: str):
    """
    번호별 작업 통계 (marco_detail 처리 기록을 전화번호별로 집계)
    조건 : 작업 등록일(marco_info.created_at) 이 기간(YYYYMM / YYYYMMDD) 으로 시작 + marco_info.flag = flag
    반환 : (rows, total)
           rows  = [{phone_number, tot_cnt 작업 수, succ_cnt 성공(y), fail_cnt 이상(n)}, ...] 작업 수 많은 순
           total = {phone_cnt 번호 수, tot_cnt, succ_cnt, fail_cnt} 합계
    """
    rows = db.session.execute(text("""
        SELECT a.phone_number
             , COUNT(DISTINCT b.seq) AS tot_cnt
             , SUM(CASE WHEN a.status = 'y' THEN 1 ELSE 0 END) AS succ_cnt
             , SUM(CASE WHEN a.status = 'n' THEN 1 ELSE 0 END) AS fail_cnt
        FROM marco_detail a
        JOIN marco_info b ON (a.mi_seq = b.seq)
        WHERE DATE_FORMAT(a.created_at, '%Y%m%d') LIKE :period
          AND b.flag = :flag
        GROUP BY a.phone_number
        ORDER BY tot_cnt DESC, a.phone_number
    """), {'period': f'{period}%', 'flag': flag}).mappings().all()

    rows = [{k: (int(v) if k != 'phone_number' else v) for k, v in r.items()} for r in rows]
    total = {
        'phone_cnt': len(rows),
        'tot_cnt': sum(r['tot_cnt'] for r in rows),
        'succ_cnt': sum(r['succ_cnt'] for r in rows),
        'fail_cnt': sum(r['fail_cnt'] for r in rows),
    }
    return rows, total
