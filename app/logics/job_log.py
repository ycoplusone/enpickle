import hashlib
from contextlib import contextmanager
from datetime import datetime

from sqlalchemy import text

from app import db


def _sanitize(value: str) -> str:
    """
    job_nm 정규화 / 예전 url 저장 형태 계산용.
    SQL 주입 방어는 바인딩 파라미터가 담당하므로 보안 목적은 아니다.
    - job_nm : 기존과 같이 이 함수로 정리해서 저장
    - url    : 원래 값 그대로 저장 (구글폼 ID 의 '-', '_' 가 지워져 링크가 깨지던 문제)
               예전에 이 함수로 정리된 채 저장된 행도 찾을 수 있도록 조회 시에만 사용 (find_marco_row)
    """
    forbidden_chars = ["'", '"', "\\", ';', '%', '_', '`', '#', '-']
    for ch in forbidden_chars:
        value = value.replace(ch, '')
    return value


def normalize_ymd(value, name: str = 'due_dt'):
    """
    날짜 입력값(마감일자 due_dt / 발표일자 ann_dt) → 'YYYYMMDD' (숫자 8자리, 시간은 저장하지 않음)
      허용 예) 20261130 / 2026-11-30 / 2026.11.30
              시간이 붙어 오면(2026-11-30 18:00, 202611301800, 20261130180000) 날짜만 사용
    반환 : (값 또는 None, 오류메시지)  빈 값이면 (None, '')
    """
    raw = '' if value is None else str(value).strip()
    if not raw:
        return None, ''
    digits = ''.join(ch for ch in raw if ch.isdigit())
    if len(digits) not in (8, 12, 14):
        return None, f'{name} must be YYYYMMDD'
    digits = digits[:8]
    try:
        datetime.strptime(digits, '%Y%m%d')   # 2026-02-30 같은 없는 날짜 거르기
    except ValueError:
        return None, f'{name} is not a valid date'
    return digits, ''


def normalize_due_dt(value):
    """마감일자(due_dt) → 'YYYYMMDD'"""
    return normalize_ymd(value, 'due_dt')


@contextmanager
def marco_url_lock(url: str, timeout: int = 5):
    """
    marco_info.url 중복 방지용 잠금 (DB 유니크 인덱스 없이 프로그램에서 무결성 유지)
    - 같은 url 을 동시에 등록하려는 요청을 MySQL GET_LOCK 으로 한 줄로 세움
      → '조회 후 없으면 등록' 사이에 다른 요청이 끼어들어 같은 url 이 두 번 들어가는 것을 막음
    - 잠금은 별도 연결로 잡고, 안에서 commit 까지 끝낸 뒤 해제
    """
    # 원래 url 과 예전 정리 형태(_sanitize)가 같은 잠금을 쓰도록 정리 형태로 이름을 만듦
    name = 'marco_url:' + hashlib.md5(_sanitize(url or '').encode('utf-8')).hexdigest()   # 잠금 이름 최대 64자
    conn = db.engine.connect()
    try:
        conn.execute(text("SELECT GET_LOCK(:name, :timeout)"), {'name': name, 'timeout': timeout})
        yield
    finally:
        try:
            conn.execute(text("SELECT RELEASE_LOCK(:name)"), {'name': name})
        finally:
            conn.close()


def find_marco_row(url: str, exclude_url: str = None):
    """
    url 이 같은 marco_info 행 {seq, url} (예전 중복 행이 남아 있으면 가장 최근 것), 없으면 None
    - 원래 url 또는 예전 정리 형태(_sanitize, '-' '_' 등이 지워진 값)로 저장된 행을 모두 찾음
    - exclude_url : 이 url 로 저장된 행은 제외 (작업 수정 시 자기 자신 제외용)
    """
    sql = "SELECT seq, url FROM marco_info WHERE url IN (:url, :clean)"
    params = {'url': url, 'clean': _sanitize(url or '')}
    if exclude_url is not None:
        sql += " AND url <> :exclude_url"
        params['exclude_url'] = exclude_url
    row = db.session.execute(text(sql + " ORDER BY seq DESC LIMIT 1"), params).mappings().first()
    return dict(row) if row else None


def find_marco_seq(url: str, exclude_url: str = None):
    """find_marco_row 의 seq 만 반환, 없으면 None"""
    row = find_marco_row(url, exclude_url)
    return row['seq'] if row else None


def macro_job_log(job_nm: str, url_path: str, flag: str, marco_flag: str = 'human', sort: int = 2, due_dt: str = None,
                  extra: dict = None):
    """
    매크로 작업 시작/종료 기록 (marco_info)
    ※ url 중복 금지 (url 1개 = 1행) : 프로그램에서 보장 (marco_url_lock)
       - 같은 url 이 이미 있으면 날짜·flag 와 관계없이 그 행의 횟수만 올림 (새 행 만들지 않음)
       - 없으면 새 행 등록
    flag       : 'E' 종료 기록 (job_ed_dt 갱신, job_ed_cnt +1)
                 'Z' 같은 url 이 이미 있으면 marco_info 는 그대로 두고 temp_marco_info 에 1행 등록
                     (url 이 없으면 일반 시작 기록과 같이 marco_info 에 새 행 등록)
                 그 외 시작 기록 (job_st_cnt +1)
    marco_flag : 새 행을 만들 때 저장할 marco_info.flag ('human' 기본 / 'pickle' 은 /survey_marco API)
    sort       : marco_info.sort 값 (새 행을 만들 때만 저장, 기본 2)
    due_dt     : marco_info.due_dt 마감일자 'YYYYMMDD' (새 행을 만들 때만 저장, 없으면 NULL)
    extra      : 새 행을 만들 때만 저장하는 추가 항목 {ann_dt, prize_nm, prize_cnt, event_nm, etc, phone_number} (없으면 NULL)
                 phone_number : /survey_marco 는 값이 없으면 '' (공백) 으로 넘김 → marco_info / temp_marco_info 동일 저장
    반환       : marco_info.seq (새로 등록했으면 새 seq, 이미 있는 url 이면 기존 seq)
    """
    job_nm = _sanitize(job_nm)
    url_path = (url_path or '').strip()   # url 은 원래 값 그대로 저장 (조회는 예전 정리 형태도 함께)
    extra = extra or {}
    extra_params = {k: extra.get(k) for k in ('ann_dt', 'prize_nm', 'prize_cnt', 'event_nm', 'etc', 'phone_number')}

    with marco_url_lock(url_path):
        row = find_marco_row(url_path)
        seq = row['seq'] if row else None
        if row and row['url'] != url_path:
            # 예전 정리 형태로 저장된 행이면 원래 url 로 바로잡음 (깨진 링크 복구)
            db.session.execute(text("UPDATE marco_info SET url = :url WHERE seq = :seq"),
                               {'url': url_path, 'seq': seq})
        if seq and (flag or '').upper() == 'Z':
            # 중복 url + flag Z → temp_marco_info 에 보관 (marco_info 는 변경 없음)
            db.session.execute(text("""
                INSERT INTO temp_marco_info (job_nm, url, flag, sort, due_dt, ann_dt, prize_nm, prize_cnt, event_nm, etc,
                                             phone_number)
                VALUES (:job_nm, :url_path, :marco_flag, :sort, :due_dt, :ann_dt, :prize_nm, :prize_cnt, :event_nm, :etc,
                        :phone_number)
            """), {'job_nm': job_nm, 'url_path': url_path, 'marco_flag': marco_flag,
                   'sort': sort, 'due_dt': due_dt, **extra_params})
        elif seq:
            if flag == 'E':
                sql = "UPDATE marco_info SET job_ed_dt = NOW(), job_ed_cnt = job_ed_cnt + 1 WHERE seq = :seq"
            else:
                sql = "UPDATE marco_info SET job_st_cnt = job_st_cnt + 1 WHERE seq = :seq"
            db.session.execute(text(sql), {'seq': seq})
        else:
            res = db.session.execute(text("""
                INSERT INTO marco_info (job_nm, url, job_st_dt, job_ed_dt, job_st_cnt, job_ed_cnt, flag, sort, due_dt,
                                        ann_dt, prize_nm, prize_cnt, event_nm, etc, phone_number)
                VALUES (:job_nm, :url_path, NOW(), NOW(), 1, 0, :marco_flag, :sort, :due_dt,
                        :ann_dt, :prize_nm, :prize_cnt, :event_nm, :etc, :phone_number)
            """), {'job_nm': job_nm, 'url_path': url_path, 'marco_flag': marco_flag,
                   'sort': sort, 'due_dt': due_dt, **extra_params})
            seq = res.lastrowid
        db.session.commit()
    return seq


# /survey_marco/check 응답 항목 (marco_info 컬럼, /survey_marco 파라미터 이름과 동일)
CHECK_COLS = ('job_nm', 'url', 'flag', 'due_dt', 'ann_dt', 'prize_nm', 'prize_cnt')


def check_marco_job(job_nm: str = None, url: str = None, limit: int = 100):
    """
    url 등록 전 확인 (marco_info). 반환 (status, rows)
      1) url 이 같은 행이 있으면            → 'same_data',    그 1행
         (원래 url / 예전 정리 형태 모두 비교 = /survey_marco 가 같은 작업으로 보는 기준과 동일)
      2) 없으면 제목 LIKE '%제목%' 인 행     → 'similar_data', n행 (최근 등록 순, 최대 limit 건)
         (제목은 /survey_marco 저장 때와 같이 _sanitize 한 값으로 비교)
      3) 둘 다 없으면                        → 'no_data',      []
    job_nm, url 중 하나만 와도 됨
    """
    url = (url or '').strip()
    job_nm = (job_nm or '').strip()
    cols = ', '.join(CHECK_COLS)

    if url:
        row = find_marco_row(url)
        if row:
            data = db.session.execute(text(f"SELECT {cols} FROM marco_info WHERE seq = :seq"),
                                      {'seq': row['seq']}).mappings().first()
            return 'same_data', [dict(data)]

    term = _sanitize(job_nm)   # 저장된 제목과 같은 형태 + LIKE 특수문자(%, _) 제거
    if term:
        rows = db.session.execute(text(f"""
            SELECT {cols}
            FROM marco_info
            WHERE job_nm LIKE :term
            ORDER BY seq DESC
            LIMIT :limit
        """), {'term': f'%{term}%', 'limit': limit}).mappings().all()
        if rows:
            return 'similar_data', [dict(r) for r in rows]

    return 'no_data', []
