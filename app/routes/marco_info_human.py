from datetime import datetime

from flask import Blueprint, render_template, request, redirect, url_for, flash

from app.logics.marco_phone import get_marco_by_phone, set_marco_done

marco_info_human_bp = Blueprint('marco_info_human_bp', __name__)

MARCO_FLAG = 'human'   # 이 화면은 marco_info.flag = 'human' 작업만 (/marco_phone 의 human 전용판)
DEFAULT_PHONE = '01055555555'   # 고정 전화번호: 화면 입력·phone 파라미터와 관계없이 항상 이 번호로 조회/처리


@marco_info_human_bp.route('/marco_info_human', methods=['GET'])
def marco_info_human():
    """
    전화번호 기준 human 매크로 작업(marco_info.flag='human') 중 아직 안 한 작업 조회
    /marco_phone 과 같은 화면·조건 (템플릿 marco/marco_phone.html 공용), 구분만 human
    로그인 필요, 상단 메뉴 표시 (layout = base.html)
    전화번호는 DEFAULT_PHONE 으로 고정 (입력 칸 읽기 전용, ?phone= 으로 넘겨도 무시)
    예) /marco_info_human
    """
    phone = DEFAULT_PHONE   # 고정 (request 의 phone 은 무시)
    rows, total = get_marco_by_phone(phone, flag=MARCO_FLAG)

    return render_template(
        'marco/marco_phone.html', layout='base.html',
        phone=phone, phone_fixed=True, rows=rows, total=total, searched=True,
        page_title='🙋 전화번호별 작업 조회 (human)', marco_flag=MARCO_FLAG,
        list_endpoint='marco_info_human_bp.marco_info_human',
        url_copy=True,   # URL 칸 끝에 복사 버튼 표시 (human 화면만)
        done_endpoint='marco_info_human_bp.marco_info_human_done',
        today=datetime.now().strftime('%Y%m%d'),   # 마감일 지남/오늘 표시용
    )


@marco_info_human_bp.route('/marco_info_human/done', methods=['POST'])
def marco_info_human_done():
    """처리완료 버튼: marco_detail 에 (상태 y/n, 비고) 기록 후 같은 전화번호로 목록 복귀 (human 작업만)"""
    phone = DEFAULT_PHONE   # 고정 (폼의 phone 은 무시)
    seq = request.form.get('seq', '')
    seq = int(seq) if seq.isdigit() else 0
    status = (request.form.get('status') or 'y').strip().lower()   # y: 완료, n: 미완료(이상건)
    etc = (request.form.get('etc') or '').strip()

    if status not in ('y', 'n'):
        flash('완료/미완료 중 하나를 선택해 주세요.', 'error')
    elif len(etc) > 256:
        flash('비고는 256자 이하로 입력해 주세요.', 'error')
    elif set_marco_done(seq, phone, status, etc or None, flag=MARCO_FLAG):
        flash(f'{seq}번 작업을 {"완료" if status == "y" else "미완료"}로 처리했습니다.', 'info')
    else:
        flash('이미 처리완료됐거나 처리할 수 없는 작업입니다.', 'error')

    return redirect(url_for('marco_info_human_bp.marco_info_human'))
