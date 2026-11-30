from flask import Blueprint, render_template, request, redirect, url_for, flash, Response

from app.logics.marco_notice import add_notice, get_notice_list, get_latest_notice

marco_notice_bp = Blueprint('marco_notice_bp', __name__)

# 공지 최대 글자 수. note 컬럼은 MEDIUMTEXT(약 16MB) 라 이모지(4바이트)로 꽉 채워도(80,000바이트) 저장 가능
NOTE_MAX_LEN = 20000


def _note_len(note: str) -> int:
    """
    화면(textarea maxlength)과 같은 기준의 글자 수: 줄바꿈은 1자
    브라우저는 줄바꿈을 1자로 세지만 전송할 때 \\r\\n(2자)로 보내므로, 그대로 len() 하면 줄바꿈마다 1자씩 더 세어짐
    (저장은 받은 그대로 → /marco_notice/latest 출력 형식 유지)
    """
    return len(note.replace('\r\n', '\n'))


@marco_notice_bp.route('/marco_notice', methods=['GET', 'POST'])
def marco_notice():
    """
    피클 공지 게시판 (marco_notice) - 입력 + 이력 조회만 (수정/삭제 없음)
    로그인 인증: app/__init__.py 전역 before_request(check_device_auth) 적용 (예외 목록 미등록)
    """
    if request.method == 'POST':
        note = (request.form.get('note') or '').strip()
        if not note:
            flash('공지 내용을 입력해 주세요.', 'error')
        elif _note_len(note) > NOTE_MAX_LEN:
            flash(f'공지는 {NOTE_MAX_LEN:,}자 이하로 입력해 주세요.', 'error')
        elif add_notice(note):
            flash('공지를 등록했습니다.', 'info')
        return redirect(url_for('marco_notice_bp.marco_notice'))

    rows, total = get_notice_list()
    return render_template('marco/marco_notice.html', rows=rows, total=total, note_max_len=NOTE_MAX_LEN)


@marco_notice_bp.route('/marco_notice/latest', methods=['GET'])
def marco_notice_latest():
    """
    가장 최근 공지(seq 최대) 1건의 내용을 일반 텍스트(text/plain)로 반환 (메뉴 미등록, 로그인 인증 제외)
    """
    # 공지 내용만 일반 텍스트로 그대로 출력 (줄바꿈·따옴표 원문 유지), 공지가 없으면 빈 응답
    return Response(get_latest_notice() or '', mimetype='text/plain')   # Flask 가 charset=utf-8 을 자동으로 붙임
