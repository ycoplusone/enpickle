from flask import Blueprint, render_template, request, jsonify

from app.logics.marco_live import (
    get_live_list, save_live_status, normalize_phone,
    YN_COLUMNS, CNT_COLUMNS, TOKEN_COLUMN, TOKEN_MAX_LEN,
)

marco_live_bp = Blueprint('marco_live_bp', __name__)


@marco_live_bp.route('/marco_live_info', methods=['GET'])
def marco_live_list():
    """전화번호별 상태 (marco_live_info 조회 전용, 로그인 필요)"""
    phone = (request.args.get('phone') or '').strip()
    rows, total = get_live_list(phone)
    return render_template('marco/marco_live_info.html',
                           rows=rows, total=total, phone=phone, yn_columns=YN_COLUMNS,
                           cnt_columns=CNT_COLUMNS)


@marco_live_bp.route('/marco_live_info/save', methods=['GET', 'POST'])
def marco_live_save():
    """
    전화번호별 상태 등록 API (로그인 인증 제외)
    입력 : phone_number (필수, 숫자만 저장) + 아래 중 넘어온 값만 갱신 (form / query / JSON 모두 가능)
           instra_yn, google_yn, naver_yn, kakao_yn, utube_yn : Y 또는 N
           Unused_token (또는 unused_token)         : 잔여사용량, 32자 이하
    동작 : 번호가 없으면 새로 등록, 있으면 넘어온 값만 수정 (updated_at 은 항상 현재 시각)
    응답 : {"result": "ok", "phone_number": "...", "updated": [...]} / 오류 시 {"error": "..."}, 400
    예) curl -X POST http://localhost:5000/marco_live_info/save -d phone_number=01012345678 -d google_yn=Y -d Unused_token=120
    """
    data = request.get_json(silent=True) or {}

    def get(key):
        v = request.values.get(key)
        return v if v is not None else data.get(key)

    phone = normalize_phone(get('phone_number') or get('phone'))
    if not phone:
        return jsonify({'error': 'phone_number is required'}), 400
    if len(phone) > 32:
        return jsonify({'error': 'phone_number is too long (max 32)'}), 400

    values = {}
    for col in YN_COLUMNS:
        v = get(col)
        if v is None or str(v).strip() == '':
            continue
        v = str(v).strip().upper()
        if v not in ('Y', 'N'):
            return jsonify({'error': f'{col} must be Y or N'}), 400
        values[col] = v

    token = get(TOKEN_COLUMN)
    if token is None:
        token = get(TOKEN_COLUMN.lower())
    if token is not None and str(token).strip() != '':
        token = str(token).strip()
        if len(token) > TOKEN_MAX_LEN:
            return jsonify({'error': f'{TOKEN_COLUMN} is too long (max {TOKEN_MAX_LEN})'}), 400
        values[TOKEN_COLUMN] = token

    save_live_status(phone, values)
    return jsonify({'result': 'ok', 'phone_number': phone, 'updated': list(values)})
