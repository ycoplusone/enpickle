from flask import Blueprint, request, jsonify

from app.logics.job_log import macro_job_log, normalize_due_dt, normalize_ymd, check_marco_job
from app.logics.survey_join import MARCO_FLAGS

# /survey_marco 추가 텍스트 항목과 최대 길이 (marco_info 컬럼 길이)
SURVEY_MARCO_TEXT = {'prize_nm': 64, 'prize_cnt': 64, 'event_nm': 64, 'etc': 128}

job_log_bp = Blueprint('job_log_bp', __name__)


@job_log_bp.route('/job_log', methods=['POST'])
def job_log():
    job_nm = request.form.get('job_nm') or request.values.get('job_nm')
    flag = request.form.get('flag') or request.values.get('flag')
    url_path = request.form.get('url_path') or request.values.get('url_path')

    if not job_nm or not flag or not url_path:
        return jsonify({'error': 'job_nm, flag, url_path are required'}), 400

    macro_job_log(job_nm, url_path, flag)
    return jsonify({'status': 'ok'})


@job_log_bp.route('/survey_marco', methods=['POST'])
def survey_marco():
    """
    매크로 작업 기록 (marco_info.flag = marco_flag, 기본 'pickle'). /job_log 와 동일하게 동작
    입력 : job_nm, url (form / query / JSON 모두 가능), flag (선택: 'E' 종료, 'Z' 중복 url 이면 temp_marco_info 에 등록, 없으면 시작)
           sort (선택: 정수, 없으면 2) → 새 행을 등록할 때 marco_info.sort 에 저장
           due_dt (선택: 마감일자 YYYYMMDD / YYYY-MM-DD) → 새 행을 등록할 때 YYYYMMDD 로 저장 (시간은 버림)
           ann_dt (선택: 발표일자, due_dt 와 같은 형식)
           prize_nm (선택: 상품, 64자) / prize_cnt (선택: 갯수, 64자) / event_nm (선택: 이벤트 종류, 64자) / etc (선택: 특이사항, 128자)
           marco_flag (선택: marco_info.flag 구분값, 없으면 'pickle')
             - 허용값 : human / pickle / endream / none  (MARCO_FLAGS, /survey_join 과 동일 목록)
             - 대소문자·앞뒤 공백 무시 (' Endream ' → 'endream'), 안 보내거나 빈 값이면 'pickle'
             - 허용값이 아니면 400 {"error": "marco_flag must be one of human, pickle, endream, none"}
             - 처음 보는 url → 새 marco_info 행의 flag 로 저장, 응답 시점에 이미 commit 됨
             - 이미 있는 url → 무시 (기존 행의 flag 는 바뀌지 않고 횟수만 +1)
             - 이미 있는 url + flag 'Z' → temp_marco_info 에 새로 쌓는 행의 flag 로 저장
           phone_number (선택: 전화번호, 숫자만 저장, 최대 32자, 없으면 '' 공백) → marco_info / temp_marco_info 동일 저장
           ※ marco_flag, sort ~ phone_number 는 새 행을 만들 때만 저장 (같은 날 같은 url 재호출 시 기존 값 유지)
    응답 : {"status": "ok", "seq": marco_info.seq}  (새로 등록했으면 새 seq, 이미 있는 url 이면 기존 seq)
    예) curl -X POST http://localhost:5000/survey_marco -d "job_nm=설문A" -d "url=https://example.com/s?id=1" -d "phone_number=01012345678"
        curl -X POST http://localhost:5000/survey_marco -d "job_nm=설문B" -d "url=https://example.com/s?id=2" -d "marco_flag=endream"
        curl -X POST http://localhost:5000/survey_marco -H "Content-Type: application/json" \\
             -d '{"job_nm": "설문C", "url": "https://example.com/s?id=3", "marco_flag": "human"}'
    """
    data = request.get_json(silent=True) or {}
    job_nm = request.values.get('job_nm') or data.get('job_nm')
    url_path = request.values.get('url') or data.get('url')
    flag = request.values.get('flag') or data.get('flag') or 'z'
    sort_raw = request.values.get('sort')
    if sort_raw is None:
        sort_raw = data.get('sort')

    if not job_nm or not url_path:
        return jsonify({'error': 'job_nm, url are required'}), 400

    # marco_flag: 없거나 빈 값이면 'pickle', 있으면 허용된 구분값만 (/survey_join 과 동일 목록)
    marco_flag = request.values.get('marco_flag')
    if marco_flag is None:
        marco_flag = data.get('marco_flag')
    marco_flag = str(marco_flag or '').strip().lower() or 'pickle'
    if marco_flag not in MARCO_FLAGS:
        return jsonify({'error': f"marco_flag must be one of {', '.join(MARCO_FLAGS)}"}), 400

    # sort 가 없거나 빈 값이면 2, 있으면 정수만 허용
    if sort_raw is None or str(sort_raw).strip() == '':
        sort = 2
    else:
        try:
            sort = int(str(sort_raw).strip())
        except ValueError:
            return jsonify({'error': 'sort must be an integer'}), 400

    due_raw = request.values.get('due_dt')
    if due_raw is None:
        due_raw = data.get('due_dt')
    due_dt, err = normalize_due_dt(due_raw)
    if err:
        return jsonify({'error': err}), 400

    def _get(name):
        v = request.values.get(name)
        return data.get(name) if v is None else v

    ann_dt, err = normalize_ymd(_get('ann_dt'), 'ann_dt')
    if err:
        return jsonify({'error': err}), 400

    extra = {'ann_dt': ann_dt}
    for name, max_len in SURVEY_MARCO_TEXT.items():
        v = _get(name)
        v = '' if v is None else str(v).strip()
        if len(v) > max_len:
            return jsonify({'error': f'{name} must be {max_len} characters or less'}), 400
        extra[name] = v or None

    # 전화번호: 숫자만 남김 (010-1234-5678 → 01012345678), 없으면 '' (공백)
    phone_raw = _get('phone_number')
    phone_number = ''.join(ch for ch in str(phone_raw or '') if ch.isdigit())
    if len(phone_number) > 32:
        return jsonify({'error': 'phone_number must be 32 characters or less'}), 400
    extra['phone_number'] = phone_number

    seq = macro_job_log(job_nm, url_path, flag, marco_flag=marco_flag, sort=sort, due_dt=due_dt, extra=extra)
    return jsonify({'status': 'ok', 'seq': seq})


@job_log_bp.route('/survey_marco/check', methods=['GET', 'POST'])
def survey_marco_check():
    """
    url 등록 전 확인 (marco_info 조회만, 저장하지 않음)
    입력 : job_nm (제목), url  — 둘 중 하나만 와도 됨 (form / query / JSON 모두 가능)
    응답 : {"status": "same_data" | "similar_data" | "no_data", "count": n,
            "data": [{"job_nm", "url", "flag", "due_dt", "ann_dt", "prize_nm", "prize_cnt"}, ...]}
      - same_data    : url 이 같은 작업 1건
      - similar_data : url 은 없고 제목이 비슷한(LIKE) 작업 n건 (최근 등록 순, 최대 100건)
      - no_data      : 해당 없음 (data = [])
    예) curl -X POST http://localhost:5000/survey_marco/check --data-urlencode "job_nm=설문" --data-urlencode "url=https://..."
    """
    data = request.get_json(silent=True) or {}
    job_nm = request.values.get('job_nm') or data.get('job_nm') or ''
    url = request.values.get('url') or data.get('url') or ''
    if not str(job_nm).strip() and not str(url).strip():
        return jsonify({'error': 'job_nm or url is required'}), 400

    status, rows = check_marco_job(str(job_nm), str(url))
    return jsonify({'status': status, 'count': len(rows), 'data': rows})
