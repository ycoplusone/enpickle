from flask import Blueprint, render_template, request

from app.logics.phone_stats import get_phone_stats, normalize_period, normalize_stat_flag, PHONE_STAT_FLAGS

phone_stats_bp = Blueprint('phone_stats_bp', __name__)

# 표 기본 컬럼 (get_phone_stats 쿼리의 고정 항목). 쿼리에 이 외 컬럼을 추가하면 표 오른쪽에 자동으로 표시됨
BASE_COLS = ('phone_number', 'tot_cnt', 'succ_cnt', 'fail_cnt')
# 추가 컬럼 화면 제목 (없으면 컬럼명 그대로 표시)
EXTRA_LABELS = {
    'name': '이름', 'sex_nm': '성별', 'birth_day': '생년월일', 'region': '지역', 'job_nm': '직업', 'email': '이메일',
    'insta_id': '인스타 ID', 'insta_conn_yn': '인스타 연동',
    'google_id': '구글 ID', 'google_conn_yn': '구글 연동',
    'utube_nm': '유튜브 채널명', 'utube_id': '유튜브 ID', 'utube_conn_yn': '유튜브 연동',
    'naver_id': '네이버 ID', 'naver_conn_yn': '네이버 연동', 'naver_blog': '네이버 블로그',
    'kaokao_id': '카카오 ID', 'kaokao_conn_yn': '카카오 연동',
    'group_id': '그룹', 'main_yn': '본회선', 'company': '통신사', 'custom_no': '사설번호', 'pass_flag': '패스', 'notes': '메모',
}


@phone_stats_bp.route('/phone_stats', methods=['GET'])
def phone_stats():
    """번호별 작업 통계 (예: /phone_stats?period=20261123&flag=endream), 로그인 필요"""
    period = normalize_period(request.args.get('period'))
    flag = normalize_stat_flag(request.args.get('flag'))
    rows, total = get_phone_stats(period, flag)
    # 쿼리에서 추가로 가져온 컬럼 (쿼리 SELECT 순서대로)
    #   (컬럼, 제목) — 칸 너비는 값 길이에 맞춰 자동, 화면보다 넓으면 좌우 스크롤
    extra_cols = [(c, EXTRA_LABELS.get(c, c)) for c in (rows[0].keys() if rows else []) if c not in BASE_COLS]
    return render_template('marco/phone_stats.html', period=period, flag=flag, flags=PHONE_STAT_FLAGS,
                           rows=rows, total=total, extra_cols=extra_cols)
