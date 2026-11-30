import os
import uuid
from datetime import datetime

from flask import Blueprint, render_template, request, redirect, url_for, flash, send_from_directory, abort
from werkzeug.utils import secure_filename

from app.logics.marco_qna import get_qna_list, add_question, only_digits, get_receiver_list, add_bulk_qna, get_qna_files, update_answer, set_qna_file, is_file_used

marco_qna_bp = Blueprint('marco_qna_bp', __name__)

TEXT_MAX_LEN = 5000
URL_MAX_LEN = 1024
FILE_SLOTS = (1, 2, 3)
IGNORE_FILES = {'.ds_store', 'thumbs.db', 'desktop.ini'}

# 관리자 배포 첨부파일 폴더 : git 저장소 바깥 (CI/CD 재배포에도 유지)
# .env 의 MARCO_QNA_UPLOAD_FOLDER 로 절대경로 지정 시 우선 사용
PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))
QNA_UPLOAD_FOLDER = os.environ.get('MARCO_QNA_UPLOAD_FOLDER') or os.path.join(os.path.dirname(PROJECT_ROOT), 'marco_qna_files')
os.makedirs(QNA_UPLOAD_FOLDER, exist_ok=True)


# ------------------------------------------------------------------
# 피클 질문 화면: 전화번호 기준 조회 + 질문 등록 (전체보기·답변등록 없음)
# ------------------------------------------------------------------
@marco_qna_bp.route('/marco_qna', methods=['GET'])
def marco_qna():
    """
    예) /marco_qna?phone=01012345678   (전화번호를 입력해야 목록 표시)
    로그인 인증 제외 (app/__init__.py check_device_auth 예외 목록, 질문 등록 POST 포함) / 메뉴 미등록
    """
    phone = only_digits(request.args.get('phone'))
    rows, total, unanswered = get_qna_list(phone) if phone else ([], 0, 0)
    return render_template(
        'marco/marco_qna.html',
        phone=phone, rows=rows, total=total, unanswered=unanswered, searched=bool(phone),
        text_max_len=TEXT_MAX_LEN, url_max_len=URL_MAX_LEN,
    )


@marco_qna_bp.route('/marco_qna/question', methods=['POST'])
def marco_qna_question():
    """질문 등록 후 같은 전화번호로 목록 복귀"""
    phone = only_digits(request.form.get('phone'))
    url = (request.form.get('url') or '').strip()
    question = (request.form.get('question') or '').strip()

    if not phone:
        flash('전화번호를 입력해 주세요.', 'error')
    elif not question:
        flash('질문 내용을 입력해 주세요.', 'error')
    elif len(question) > TEXT_MAX_LEN:
        flash(f'질문은 {TEXT_MAX_LEN:,}자 이하로 입력해 주세요.', 'error')
    elif len(url) > URL_MAX_LEN:
        flash(f'url 은 {URL_MAX_LEN:,}자 이하로 입력해 주세요.', 'error')
    elif add_question(phone, question, url):
        flash('질문을 등록했습니다.', 'info')

    return redirect(url_for('marco_qna_bp.marco_qna', phone=phone or None))


# ------------------------------------------------------------------
# 관리자 화면: 전체 질문 보기 + 답변 등록
# ------------------------------------------------------------------
@marco_qna_bp.route('/marco_qna/admin', methods=['GET'])
def marco_qna_admin():
    """전체 질문 최신 순, 답변 없는 질문에 답변 입력칸 표시 (로그인 인증 필요)"""
    rows, total, unanswered = get_qna_list()
    return render_template(
        'marco/marco_qna_admin.html',
        rows=rows, total=total, unanswered=unanswered, text_max_len=TEXT_MAX_LEN,
        receiver_count=len(get_receiver_list()),
    )


@marco_qna_bp.route('/marco_qna/answer', methods=['POST'])
def marco_qna_answer():
    """답변 등록/수정 후 관리자 화면 해당 행으로 복귀 (답변을 비우면 답변 대기로 돌아감)"""
    seq = request.form.get('seq', '')
    seq = int(seq) if seq.isdigit() else 0
    answer = (request.form.get('answer') or '').strip()
    back = redirect(url_for('marco_qna_bp.marco_qna_admin') + (f'#qna-{seq}' if seq else ''))

    if len(answer) > TEXT_MAX_LEN:
        flash(f'답변은 {TEXT_MAX_LEN:,}자 이하로 입력해 주세요.', 'error')
    elif seq and update_answer(seq, answer):
        flash(f'{seq}번 질문의 답변을 저장했습니다.' + ('' if answer else ' (답변 없음 → 답변 대기)'), 'info')
    else:
        flash('없는 질문입니다.', 'error')
    return back


@marco_qna_bp.route('/marco_qna/file_upload', methods=['POST'])
def marco_qna_file_upload():
    """
    파일1~3 칸별 개별 처리
    action=upload : 파일 첨부 (기존 파일이 있으면 교체)
    action=delete : 첨부 해제
    교체·삭제로 빠진 기존 파일은 다른 질문이 안 쓰면 실제 파일도 정리
    """
    seq = request.form.get('seq', '')
    seq = int(seq) if seq.isdigit() else 0
    slot = request.form.get('slot', '')
    slot = int(slot) if slot.isdigit() else 0
    action = request.form.get('action', 'upload')
    back = redirect(url_for('marco_qna_bp.marco_qna_admin') + (f'#qna-{seq}' if seq else ''))

    files = get_qna_files(seq) if seq else None
    if files is None or slot not in FILE_SLOTS:
        flash('잘못된 요청입니다.', 'error')
        return back
    old_name = files[slot - 1]

    if action == 'delete':
        set_qna_file(seq, slot, None)
        msg = f'{seq}번 파일{slot}을 삭제했습니다.'
    else:
        f = request.files.get('file')
        if not f or not f.filename:
            flash('업로드할 파일을 선택해 주세요.', 'error')
            return back
        batch = datetime.now().strftime('%Y%m%d%H%M%S') + '_' + uuid.uuid4().hex[:6]
        name = _save_file(f, batch, seq, slot)
        try:
            set_qna_file(seq, slot, name)
        except Exception as e:
            _remove_file(name)
            flash(f'{seq}번 파일{slot} 업로드 실패 : {e}', 'error')
            return back
        msg = f'{seq}번 파일{slot}을 {"교체" if old_name else "업로드"}했습니다.'

    if old_name and not is_file_used(old_name):
        _remove_file(old_name)
    flash(msg, 'info')
    return back


def _remove_file(name: str):
    try:
        os.remove(os.path.join(QNA_UPLOAD_FOLDER, secure_filename(name)))
    except OSError:
        pass


# ------------------------------------------------------------------
# 관리자 질문 일괄 배포 : received_phone_list.receiver 전체에 질문 + 답변 + 파일1~3
# ------------------------------------------------------------------
def _folder_files(slot: int) -> list:
    """폴더 선택 input(file{slot}) 의 파일 목록 (화면에서 파일명 순 정렬해 전송, 숨김·시스템 파일 제외)"""
    files = []
    for f in request.files.getlist(f'file{slot}'):
        base = os.path.basename((f.filename or '').replace('\\', '/'))
        if not base or base.startswith('.') or base.lower() in IGNORE_FILES:
            continue
        files.append(f)
    return files


def _save_file(f, batch: str, idx: int, slot: int) -> str:
    """저장 파일명 : {배포ID}_{순번}_{슬롯}.{확장자} (원본명은 한글 등이 있어 쓰지 않음)"""
    ext = os.path.splitext(f.filename or '')[1].lower()
    ext = '.' + secure_filename(ext.lstrip('.')) if secure_filename(ext.lstrip('.')) else ''
    name = f'{batch}_{idx:04d}_{slot}{ext}'
    f.save(os.path.join(QNA_UPLOAD_FOLDER, name))
    return name


@marco_qna_bp.route('/marco_qna/bulk', methods=['POST'])
def marco_qna_bulk():
    """
    수신 번호 리스트 순서대로 질문/답변 등록
    - 파일1~3 은 각 폴더의 파일을 번호 순서에 1:1 지정
    - 파일이 번호보다 많으면 번호 수만큼만, 적으면 남은 번호는 첨부 없이 저장
    """
    question = (request.form.get('question') or '').strip()
    answer = (request.form.get('answer') or '').strip()
    back = redirect(url_for('marco_qna_bp.marco_qna_admin'))

    if not question or not answer:
        flash('질문과 답변을 모두 입력해 주세요.', 'error')
        return back
    if len(question) > TEXT_MAX_LEN or len(answer) > TEXT_MAX_LEN:
        flash(f'질문/답변은 {TEXT_MAX_LEN:,}자 이하로 입력해 주세요.', 'error')
        return back

    phones = get_receiver_list()
    if not phones:
        flash('배포할 수신 번호(received_phone_list)가 없습니다.', 'error')
        return back

    batch = datetime.now().strftime('%Y%m%d%H%M%S') + '_' + uuid.uuid4().hex[:6]
    saved = []                                   # 실패 시 정리용
    names = [[None, None, None] for _ in phones]
    counts = {}
    try:
        for slot in FILE_SLOTS:
            files = _folder_files(slot)[:len(phones)]
            counts[slot] = len(files)
            for idx, f in enumerate(files):
                name = _save_file(f, batch, idx + 1, slot)
                saved.append(name)
                names[idx][slot - 1] = name
        count = add_bulk_qna(phones, question, answer, names)
    except Exception as e:
        for name in saved:
            _remove_file(name)
        flash(f'일괄 배포 실패 : {e}', 'error')
        return back

    flash(f'{count:,}개 번호에 질문/답변을 배포했습니다. '
          f'(파일1 {counts[1]:,}건 · 파일2 {counts[2]:,}건 · 파일3 {counts[3]:,}건 첨부)', 'info')
    return back


@marco_qna_bp.route('/marco_qna/file/<filename>')
def marco_qna_file(filename):
    """배포 첨부파일 다운로드 (피클 질문 화면에서도 쓰므로 로그인 인증 제외)"""
    safe_name = secure_filename(filename)
    if not safe_name:
        abort(404)
    return send_from_directory(QNA_UPLOAD_FOLDER, safe_name)
