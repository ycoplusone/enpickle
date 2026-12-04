from sqlalchemy import text

from app import db


# 상태 컬럼 : API 입력 키 → (DB 컬럼, 화면 이름)
YN_COLUMNS = {
    'instra_yn': '인스타',
    'google_yn': '구글',
    'naver_yn': '네이버',
    'kakao_yn': '카카오',
    'utube_yn': '유튜브',
}
# 당일 집계 컬럼 (조회 전용) : 쿼리 별칭 → 화면 이름
CNT_COLUMNS = [
    ('y_cnt', '당일성공'),
    ('n_cnt', '당일실패'),
    ('left_cnt', '당일잔여'),
    ('due_tomorrow_cnt', '내일마감'),
]
TOKEN_COLUMN = 'Unused_token'   # 잔여사용량 (varchar 32)
TOKEN_MAX_LEN = 32


def normalize_phone(value) -> str:
    """전화번호는 숫자만 저장 (010-1234-5678 → 01012345678)"""
    return ''.join(ch for ch in str(value or '') if ch.isdigit())


def get_live_list(phone: str = '', limit: int = 1000):
    """
    전화번호별 상태 (marco_live_info) 조회
    - phone 이 있으면 숫자 부분 검색
    반환 : (rows, total) 갱신일시 최신 순, 최대 limit 건
    """
    cond, params = '', {'limit': limit}
    phone = normalize_phone(phone)
    if phone:
        cond = 'WHERE b.receiver LIKE :phone'
        params['phone'] = f'%{phone}%'

    total = db.session.execute(text(f"SELECT COUNT(*) FROM received_phone_list b {cond}"), params).scalar() or 0
    rows = db.session.execute(text(f"""
        SELECT b.custom_no 
        	, b.receiver phone_number        	
             , a.instra_yn
             , a.google_yn
             , a.naver_yn
             , a.kakao_yn
             , a.utube_yn
             , a.Unused_token AS unused_token
             , a.updated_at
                , COALESCE(c.y_cnt,0) y_cnt
                , COALESCE(c.n_cnt,0) n_cnt
                , (d.d_cnt - COALESCE(c.t_cnt,0)) left_cnt
                , d.t_cnt due_tomorrow_cnt
            FROM received_phone_list b        
            left outer join marco_live_info a on (b.receiver = a.phone_number)
            left outer join (
                select 
                md.phone_number 
                , sum(case when md.status = 'y' then 1 else 0 end ) y_cnt
                , sum(case when md.status != 'y' then 1 else 0 end ) n_cnt
                , count(1) t_cnt
                from marco_detail md 
                where DATE_FORMAT(md.created_at, '%Y%m%d') = DATE_FORMAT(CURDATE(), '%Y%m%d')  
                and md.mi_seq in ( select  seq from marco_info  where due_dt in ( DATE_FORMAT(CURDATE(), '%Y%m%d')  ) and flag='pickle' )
                group by md.phone_number
            ) c on (b.receiver = c.phone_number)
            ,  (
                select 
                sum(case when a.due_dt = DATE_FORMAT(CURDATE(), '%Y%m%d') then 1 end ) d_cnt
                , sum(case when a.due_dt = DATE_FORMAT( CURDATE() + INTERVAL 1 DAY , '%Y%m%d') then 1 end ) t_cnt
                from marco_info a
                where a.due_dt in ( DATE_FORMAT(CURDATE(), '%Y%m%d') , DATE_FORMAT( CURDATE() + INTERVAL 1 DAY , '%Y%m%d') )
                and a.flag='pickle'
            ) d 
        {cond}
        ORDER BY a.updated_at DESC, b.receiver
        LIMIT :limit
    """), params).mappings().all()
    return rows, total


def save_live_status(phone: str, values: dict) -> None:
    """
    상태 등록 (없으면 INSERT, 있으면 넘어온 컬럼만 UPDATE) + updated_at = NOW()
    - values 의 키는 YN_COLUMNS / TOKEN_COLUMN 중 하나 (호출 전에 검증된 값만 전달)
    """
    cols = [c for c in values if c in YN_COLUMNS or c == TOKEN_COLUMN]
    params = {'phone': phone, **{c: values[c] for c in cols}}

    insert_cols = ', '.join(['phone_number', *cols, 'updated_at'])
    insert_vals = ', '.join([':phone', *[f':{c}' for c in cols], 'NOW()'])
    updates = ', '.join([*[f'{c} = VALUES({c})' for c in cols], 'updated_at = NOW()'])

    db.session.execute(text(f"""
        INSERT INTO marco_live_info ({insert_cols})
        VALUES ({insert_vals})
        ON DUPLICATE KEY UPDATE {updates}
    """), params)
    db.session.commit()
