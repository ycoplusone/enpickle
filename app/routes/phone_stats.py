from flask import Blueprint, render_template, request

from app.logics.phone_stats import get_phone_stats, normalize_period, normalize_stat_flag, PHONE_STAT_FLAGS

phone_stats_bp = Blueprint('phone_stats_bp', __name__)


@phone_stats_bp.route('/phone_stats', methods=['GET'])
def phone_stats():
    """번호별 작업 통계 (예: /phone_stats?period=20261123&flag=endream), 로그인 필요"""
    period = normalize_period(request.args.get('period'))
    flag = normalize_stat_flag(request.args.get('flag'))
    rows, total = get_phone_stats(period, flag)
    return render_template('marco/phone_stats.html', period=period, flag=flag, flags=PHONE_STAT_FLAGS,
                           rows=rows, total=total)
